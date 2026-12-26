"""Restart-safe proactive occurrence event delivery."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Protocol, cast

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_utc_time_change,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .calculations import iter_occurrences
from .const import (
    COLLECTION_KEY,
    CONF_EMIT_DAY_OF,
    CONF_EXPIRED_REMINDERS,
    CONF_TRIGGER_TIME,
    DEFAULT_EMIT_DAY_OF,
    DEFAULT_EXPIRED_REMINDERS,
    DEFAULT_TRIGGER_TIME,
    DELIVERY_RETENTION_DAYS,
    DELIVERY_STORAGE_KEY,
    DELIVERY_STORAGE_VERSION,
    DOMAIN,
    EVENT_CATCH_UP,
    EVENT_OCCURRENCE,
    MAX_ADVANCE_NOTICE_DAYS,
    MAX_DELIVERY_LEDGER_ENTRIES,
    MAX_PROACTIVE_CATCHUP_DAYS,
    PROACTIVE_MODE_CUSTOM,
    PROACTIVE_MODE_OFF,
    SIGNAL_STATUS,
    SIGNAL_UPDATED,
)
from .helpers import get_advance_notice_days, get_policy
from .manager import AnnualEventsManager
from .models import AnnualEvent, EventNotFoundError, EventOccurrence
from .storage import async_load_checked, async_save_verified, private_store

_LOGGER = logging.getLogger(__name__)


@dataclass(slots=True)
class DeliveryState:
    """Persisted proactive delivery state."""

    deliveries: dict[str, str]
    last_reconciled_date: date | None = None
    pending: dict[str, dict[str, Any]] = field(default_factory=dict)


class DeliveryStorageProtocol(Protocol):
    """Small persistence interface used by the coordinator and tests."""

    async def async_load(self) -> DeliveryState: ...

    async def async_save(self, state: DeliveryState) -> None: ...


class DeliveryStorage:
    """Persist logical delivery IDs separately from event records."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._hass = hass
        self._collection = private_store(hass, COLLECTION_KEY)
        self._store = private_store(
            hass, f"{DELIVERY_STORAGE_KEY}.{entry_id}", DELIVERY_STORAGE_VERSION
        )

    @staticmethod
    def _validate_pending_row(key: Any, row: Any) -> tuple[str, dict[str, Any]]:
        """Validate one persisted pending delivery before it can be replayed."""
        if not isinstance(key, str) or not isinstance(row, dict):
            raise ValueError("Annual Events delivery storage contains an invalid pending row")
        delivered_on = row.get("delivered_on")
        payload = row.get("payload")
        if not isinstance(delivered_on, str) or not isinstance(payload, dict):
            raise ValueError("Annual Events delivery storage contains an invalid pending row")
        try:
            date.fromisoformat(delivered_on)
        except ValueError as err:
            raise ValueError(
                "Annual Events delivery storage contains an invalid pending date"
            ) from err

        required_strings = ("event_id", "name", "occurrence_date", "trigger")
        if any(not isinstance(payload.get(field_name), str) for field_name in required_strings):
            raise ValueError("Annual Events delivery storage contains an invalid pending payload")
        try:
            date.fromisoformat(payload["occurrence_date"])
        except ValueError as err:
            raise ValueError(
                "Annual Events delivery storage contains an invalid pending occurrence date"
            ) from err
        if payload["trigger"] not in {"advance", "today"}:
            raise ValueError("Annual Events delivery storage contains an invalid pending trigger")
        if payload.get("category") is not None and not isinstance(payload.get("category"), str):
            raise ValueError("Annual Events delivery storage contains an invalid pending category")
        occurrence_number = payload.get("occurrence_number")
        if occurrence_number is not None and (
            isinstance(occurrence_number, bool) or not isinstance(occurrence_number, int)
        ):
            raise ValueError(
                "Annual Events delivery storage contains an invalid pending occurrence number"
            )
        if not isinstance(payload.get("important"), bool):
            raise ValueError(
                "Annual Events delivery storage contains an invalid pending importance"
            )
        days_until = payload.get("days_until")
        if isinstance(days_until, bool) or not isinstance(days_until, int):
            raise ValueError("Annual Events delivery storage contains invalid pending days_until")
        advance_days = payload.get("advance_days")
        if advance_days is not None and (
            isinstance(advance_days, bool) or not isinstance(advance_days, int)
        ):
            raise ValueError("Annual Events delivery storage contains invalid pending advance_days")
        return key, {"delivered_on": delivered_on, "payload": dict(payload)}

    async def async_load(self) -> DeliveryState:
        """Keep valid delivery markers even if another row is malformed."""
        data = await async_load_checked(self._hass, self._store)
        identity = await async_load_checked(self._hass, self._collection)
        if data is None:
            if identity and identity.get("history_ready"):
                raise ValueError("The established reminder history is missing")
            data = {"deliveries": {}, "pending": {}}
            await async_save_verified(self._hass, self._store, data)
        if not isinstance(data, dict) or not isinstance(data.get("deliveries"), dict):
            raise ValueError("Annual Events delivery storage is invalid")
        if identity and not identity.get("history_ready"):
            await async_save_verified(
                self._hass, self._collection, {**identity, "history_ready": True}
            )

        invalid = 0
        deliveries: dict[str, str] = {}
        for key, delivered_on in data["deliveries"].items():
            try:
                if not isinstance(key, str):
                    raise ValueError
                deliveries[key] = date.fromisoformat(delivered_on).isoformat()
            except (TypeError, ValueError):
                invalid += 1
        raw_pending = data.get("pending", {})
        if not isinstance(raw_pending, dict):
            raise ValueError("Annual Events delivery storage contains an invalid pending outbox")
        pending: dict[str, dict[str, Any]] = {}
        for key, row in raw_pending.items():
            try:
                _, pending[key] = self._validate_pending_row(key, row)
            except ValueError:
                invalid += 1
        checkpoint = data.get("last_reconciled_date")
        try:
            last_date = date.fromisoformat(checkpoint) if checkpoint is not None else None
        except (TypeError, ValueError):
            last_date = None
            invalid += 1
        if invalid:
            _LOGGER.warning("Ignored %d invalid Annual Events reminder history rows", invalid)
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                "invalid_history",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="invalid_history",
            )
        return DeliveryState(deliveries, last_date, pending)

    async def async_save(self, state: DeliveryState) -> None:
        """Persist a detached ledger, outbox and checkpoint together."""
        payload: dict[str, Any] = {"deliveries": state.deliveries, "pending": state.pending}
        if state.last_reconciled_date is not None:
            payload["last_reconciled_date"] = state.last_reconciled_date.isoformat()
        await async_save_verified(self._hass, self._store, payload)


class ProactiveEventCoordinator:
    """Deliver only persisted work, after automation listeners are active."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry[AnnualEventsManager],
        manager: AnnualEventsManager,
        storage: DeliveryStorageProtocol | None = None,
        *,
        owner: str | None = None,
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._manager = manager
        self._advance_days = frozenset(get_advance_notice_days(entry))
        self._storage = storage or DeliveryStorage(hass, owner or entry.entry_id)
        self._state = DeliveryState({})
        self._lock = asyncio.Lock()
        self._unsubscribers: list[Callable[[], None]] = []
        self._tasks: set[asyncio.Task[Any]] = set()
        self._retry: Callable[[], None] | None = None
        self._requested: datetime | None = None
        self._loaded = False
        self._started = False
        self._ready = False
        self._stopped = False
        self._dirty = False
        self._truncated = False
        self._failed = False

    @property
    def status(self) -> dict[str, Any]:
        """Safe for diagnostics, without IDs, names or dates of individual events."""
        checkpoint = self._state.last_reconciled_date
        return {
            "last_reconciled_date": checkpoint.isoformat() if checkpoint else None,
            "pending_count": len(self._state.pending),
            "retry_pending": self._failed,
            "catch_up_truncated": self._truncated,
        }

    @property
    def trigger_time(self) -> time:
        """Return the configured local daily trigger time."""
        value = self._entry.options.get(CONF_TRIGGER_TIME, DEFAULT_TRIGGER_TIME)
        if isinstance(value, time):
            return value
        return time.fromisoformat(cast(str, value))

    async def _async_load(self) -> None:
        if not self._loaded:
            self._state = await self._storage.async_load()
            self._loaded = True

    async def async_start(self) -> None:
        """Validate history during setup. Neither replay nor catch-up can run early."""
        if self._started:
            return
        self._started = True
        self._stopped = False
        try:
            try:
                await self._async_load()
            except (HomeAssistantError, OSError, ValueError, KeyError, TypeError) as err:
                self._failed_check(err)
            trigger = self.trigger_time
            self._unsubscribers.extend(
                (
                    async_track_time_change(
                        self._hass,
                        self._time_changed,
                        hour=trigger.hour,
                        minute=trigger.minute,
                        second=trigger.second,
                    ),
                    # A local wall time can be skipped entirely at the DST boundary.
                    async_track_utc_time_change(self._hass, self._check_clock, second=0),
                    async_dispatcher_connect(self._hass, SIGNAL_UPDATED, self._events_updated),
                )
            )
            if self._hass.state is CoreState.running:
                self._ready = True
                if self._loaded:
                    await self._async_check(dt_util.now())
            else:
                self._unsubscribers.append(async_at_started(self._hass, self._at_started))
        except BaseException:
            self.async_stop()
            raise

    @callback
    def _at_started(self, _hass: HomeAssistant) -> None:
        self._ready = True
        self._schedule(dt_util.now())

    @callback
    def async_stop(self) -> None:
        """Detach listeners and cancel coordinator-owned work."""
        self._started = self._ready = False
        self._stopped = True
        self._requested = None
        if self._retry:
            self._retry()
            self._retry = None
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers.clear()
        for task in tuple(self._tasks):
            task.cancel()

    async def async_clear_history(self) -> None:
        """Explicit admin erase only. The collection has already been cleared."""
        async with self._lock:
            empty = DeliveryState({})
            try:
                await self._storage.async_save(empty)
            except Exception as err:
                self._failed_check(err)
                raise
            self._state = empty
            self._loaded = True
            self._failed = self._truncated = self._dirty = False
            if self._retry:
                self._retry()
                self._retry = None
            ir.async_delete_issue(self._hass, DOMAIN, "invalid_history")
            ir.async_delete_issue(self._hass, DOMAIN, "reminder_storage")
            async_dispatcher_send(self._hass, SIGNAL_STATUS)

    async def async_shutdown(self) -> None:
        """Join outstanding I/O before a replacement ledger reader can start."""
        tasks = tuple(self._tasks)
        self.async_stop()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    @callback
    def _failed_check(self, err: Exception) -> None:
        """Keep the last checkpoint and retry without requiring another restart."""
        if self._stopped:
            return
        if not self._failed:
            _LOGGER.error(
                "Annual Events could not finish checking reminders (%s). Retrying in 60s",
                type(err).__name__,
            )
            self._failed = True
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                "reminder_storage",
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="reminder_storage",
            )
            async_dispatcher_send(self._hass, SIGNAL_STATUS)
        if not self._retry:
            self._retry = async_call_later(self._hass, 60, self._retry_check)

    @callback
    def _retry_check(self, _when: datetime) -> None:
        self._retry = None
        self._schedule(dt_util.now())

    @callback
    def _schedule(self, now: datetime) -> None:
        if not self._ready or self._stopped:
            return
        self._requested = now
        if any(not task.done() for task in self._tasks):
            return
        task = self._hass.async_create_task(
            self._async_work(), "annual_events_reconcile_deliveries"
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _async_work(self) -> None:
        """Coalesce bursts of edits but always rescan for edits during a write."""
        while self._requested is not None and not self._stopped:
            now, self._requested = self._requested, None
            try:
                await self._async_check(now)
            except Exception as err:
                self._failed_check(err)
                return

    @callback
    def _events_updated(self) -> None:
        now = dt_util.now()
        if now.time() >= self.trigger_time:
            self._schedule(now)

    @callback
    def _time_changed(self, now: datetime) -> None:
        self._schedule(dt_util.as_local(now))

    @callback
    def _check_clock(self, now: datetime) -> None:
        local = dt_util.as_local(now)
        if (
            not self._failed
            and local.time() >= self.trigger_time
            and self._state.last_reconciled_date != local.date()
        ):
            self._schedule(local)

    async def _async_check(self, now: datetime) -> None:
        before = self.status
        try:
            async with self._lock:
                if self._stopped:
                    return
                await self._async_load()
                if self._dirty:
                    await self._async_save_state()
                await self._async_flush_pending()
                await self._async_prune(now.date())
                await self._async_due_dates(now)
        except (HomeAssistantError, OSError, ValueError, KeyError, TypeError) as err:
            self._failed_check(err)
            return
        if self._retry:
            self._retry()
            self._retry = None
        self._failed = False
        ir.async_delete_issue(self._hass, DOMAIN, "reminder_storage")
        if before != self.status:
            async_dispatcher_send(self._hass, SIGNAL_STATUS)

    async def _async_due_dates(self, now: datetime) -> None:
        """Process contiguous days on startup, daily wake, retry and edit."""
        today = now.date()
        after_trigger = now.time() >= self.trigger_time
        due_through = today if after_trigger else today - timedelta(days=1)
        if self._state.last_reconciled_date is None:
            await self._async_mark_reconciled(today - timedelta(days=1))
        checkpoint = self._state.last_reconciled_date
        assert checkpoint is not None
        first = min(checkpoint, due_through) + timedelta(days=1)
        earliest = due_through - timedelta(days=MAX_PROACTIVE_CATCHUP_DAYS - 1)
        if first < earliest:
            self._truncated = True
            _LOGGER.warning("Annual Events catch-up cannot replay dates before %s", earliest)
            first = earliest
        # A same-day restart or edit can introduce a new due event. A stable key
        # suppresses repeats even if the local clock turned back an hour.
        if after_trigger and first > today:
            first = today
        while first <= due_through and not self._stopped:
            await self._async_reconcile_date(first)
            first += timedelta(days=1)

    async def _async_save_state(self) -> None:
        """The storage worker must never observe subsequent in-memory changes."""
        state = self._state
        await self._storage.async_save(
            DeliveryState(dict(state.deliveries), state.last_reconciled_date, dict(state.pending))
        )
        self._dirty = False
        if self._stopped:
            raise asyncio.CancelledError

    @staticmethod
    def _delivery_key(
        occurrence: EventOccurrence, trigger: str, advance_days: int | None = None
    ) -> str:
        suffix = str(advance_days) if advance_days is not None else "-"
        return f"{occurrence.event_id}|{occurrence.occurrence_date.isoformat()}|{trigger}|{suffix}"

    async def _async_prune(self, today: date) -> None:
        """Always keep every key that a bounded catch-up could replay."""
        cutoff = (today - timedelta(days=DELIVERY_RETENTION_DAYS)).isoformat()
        protected = (today - timedelta(days=MAX_PROACTIVE_CATCHUP_DAYS)).isoformat()
        keep: dict[str, str] = {}
        older: list[tuple[str, str]] = []
        for key, day in self._state.deliveries.items():
            if day >= protected:
                keep[key] = day
            elif day >= cutoff:
                older.append((key, day))
        capacity = max(0, MAX_DELIVERY_LEDGER_ENTRIES - len(keep))
        keep.update(sorted(older, key=lambda row: row[1], reverse=True)[:capacity])
        if len(keep) < len(self._state.deliveries):
            self._state.deliveries = keep
            self._dirty = True
            await self._async_save_state()

    def _matches(self, event: AnnualEvent, days: int) -> bool:
        if not event.enabled or event.proactive_mode == PROACTIVE_MODE_OFF:
            return False
        if event.proactive_mode == PROACTIVE_MODE_CUSTOM:
            return days in event.proactive_advance_days if days else event.proactive_day_of
        if days:
            return days in self._advance_days
        return bool(self._entry.options.get(CONF_EMIT_DAY_OF, DEFAULT_EMIT_DAY_OF))

    def _current_payload(
        self, key: str, scheduled: date, occurrence_day: date, event_id: str
    ) -> dict[str, Any] | None:
        """Revalidate persisted work after every await, including restart."""
        if key in self._state.deliveries:
            return None
        try:
            event = self._manager.async_get_event(event_id)
        except EventNotFoundError:
            return None
        offset = (occurrence_day - scheduled).days
        if not self._matches(event, offset):
            return None
        occurrence = next(
            iter_occurrences((event,), occurrence_day, occurrence_day, get_policy(self._hass)), None
        )
        trigger = "advance" if offset else "today"
        if not occurrence or self._delivery_key(occurrence, trigger, offset or None) != key:
            return None
        payload = occurrence.to_dict(relative_to=scheduled)
        payload["trigger"] = trigger
        if offset:
            payload["advance_days"] = offset
        return payload

    async def _async_flush_pending(self) -> None:
        """No yield between re-reading the event and dispatching it.

        Keep dispatched keys in memory if their final acknowledgement fails.
        A crash in this window can still cause at-least-once delivery.
        """
        state = self._state
        if not state.pending:
            return
        actual = dt_util.now().date()
        mode = self._entry.options.get(CONF_EXPIRED_REMINDERS, DEFAULT_EXPIRED_REMINDERS)
        summaries: dict[str, list[str]] = {}
        for key, row in tuple(state.pending.items()):
            scheduled = date.fromisoformat(row["delivered_on"])
            day = date.fromisoformat(row["payload"]["occurrence_date"])
            payload = self._current_payload(key, scheduled, day, row["payload"]["event_id"])
            if payload is None:
                del state.pending[key]
                continue
            remaining = (day - actual).days
            expired = remaining < 0 or (remaining == 0 and payload["trigger"] == "advance")
            if expired and mode == "summary":
                summaries.setdefault(scheduled.isoformat(), []).append(key)
                continue
            if not expired or mode != "skip":
                self._hass.bus.async_fire(
                    EVENT_OCCURRENCE,
                    {
                        **payload,
                        "delivery_id": key,
                        "scheduled_for": scheduled.isoformat(),
                        "days_remaining": remaining,
                        "is_catch_up": scheduled < actual,
                    },
                )
            del state.pending[key]
            state.deliveries[key] = scheduled.isoformat()
        for day_string, keys in summaries.items():
            self._hass.bus.async_fire(
                EVENT_CATCH_UP,
                {
                    "scheduled_for": day_string,
                    "expired_count": len(keys),
                    "delivery_id": f"summary|{day_string}",
                },
            )
            for key in keys:
                del state.pending[key]
                state.deliveries[key] = day_string
        self._dirty = True
        await self._async_save_state()

    async def _async_mark_reconciled(self, day: date) -> None:
        previous = self._state.last_reconciled_date
        if previous is not None and day <= previous:
            return
        self._state.last_reconciled_date = day
        try:
            await self._async_save_state()
        except BaseException:
            self._state.last_reconciled_date = previous
            raise

    async def _async_reconcile_date(self, scheduled: date) -> None:
        """One pass over eligible occurrences, independent of the number of offsets."""
        until = scheduled + timedelta(days=MAX_ADVANCE_NOTICE_DAYS)
        events = self._manager.async_list_events()
        candidates: list[tuple[int, EventOccurrence]] = []
        for occurrence in iter_occurrences(events, scheduled, until, get_policy(self._hass)):
            offset = (occurrence.occurrence_date - scheduled).days
            if self._matches(self._manager.async_get_event(occurrence.event_id), offset):
                candidates.append((offset, occurrence))
        # Events are already ordered by normalized name and ID. Stable sort
        # keeps this order within each notice period. Queue a day atomically.
        pending: dict[str, dict[str, Any]] = {}
        for offset, occurrence in sorted(candidates, key=lambda item: -item[0]):
            trigger = "advance" if offset else "today"
            key = self._delivery_key(occurrence, trigger, offset or None)
            if key in self._state.deliveries:
                continue
            payload = occurrence.to_dict(relative_to=scheduled)
            payload["trigger"] = trigger
            if offset:
                payload["advance_days"] = offset
            pending[key] = {"delivered_on": scheduled.isoformat(), "payload": payload}
        if pending:
            # A late edit can be due on a day already checkpointed. If saving
            # the outbox fails just before midnight, a rescan of the next day
            # cannot reconstruct that work. Retry the save before any dispatch.
            self._state.pending.update(pending)
            self._dirty = True
            await self._async_save_state()
            await self._async_flush_pending()
        await self._async_mark_reconciled(scheduled)

    async def async_reconcile(self, today: date | None = None) -> None:
        """Manually reconcile a single due date, serialized with scheduled checks."""
        async with self._lock:
            if self._stopped or (self._started and not self._ready):
                return
            await self._async_load()
            if self._dirty:
                await self._async_save_state()
            await self._async_flush_pending()
            await self._async_reconcile_date(today or dt_util.now().date())
