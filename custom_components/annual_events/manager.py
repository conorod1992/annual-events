"""Concurrency-safe in-memory annual event manager."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from heapq import nsmallest
from typing import TYPE_CHECKING, Any, Protocol
from uuid import uuid4

from homeassistant.exceptions import HomeAssistantError

from .calculations import (
    LeapDayPolicy,
    iter_occurrences,
    next_occurrence,
    normalize_text,
    occurrence_sort_key,
    occurrences_between,
    search_events,
)
from .const import BUILT_IN_CATEGORIES
from .models import (
    AnnualEvent,
    DuplicateEventIdError,
    EventNotFoundError,
    EventOccurrence,
    EventValidationError,
    category_key,
)
from .storage import StorageWriteError
from .transfer import export_events, prepare_import

if TYPE_CHECKING:
    from .proactive import ProactiveEventCoordinator

_LOGGER = logging.getLogger(__name__)

_STORAGE_INTEGRITY_MESSAGE = (
    "Annual Events storage contains malformed records. Changes are disabled to prevent data "
    "loss; repair or restore the stored data, then reload the integration."
)


class StorageIntegrityError(HomeAssistantError):
    """Raised when stored records make collection mutations unsafe."""


class RevisionConflictError(HomeAssistantError):
    """The editor or batch was prepared against an older snapshot."""


class StorageProtocol(Protocol):
    """Storage interface used by the manager and tests."""

    async def async_load(self) -> list[dict[str, Any]]: ...
    async def async_save(self, records: list[dict[str, Any]]) -> None: ...


@dataclass(frozen=True, slots=True)
class OccurrencePreview:
    """An exact count plus a bounded, ordered preview for the panel."""

    total: int
    occurrences: tuple[EventOccurrence, ...]


class AnnualEventsManager:
    """Own the collection and make mutations atomic."""

    def __init__(self, storage: StorageProtocol, notify: Callable[[], None]) -> None:
        self._storage = storage
        self._notify = notify
        self._events: dict[str, AnnualEvent] = {}
        self._invalid_storage_record_count = 0
        self._unverified = False
        self._lock = asyncio.Lock()
        self._closing = False
        self.revision = uuid4().hex
        self.coordinator: ProactiveEventCoordinator | None = None
        self._cache_date: tuple[date, LeapDayPolicy] | None = None
        self._next_by_id: dict[str, EventOccurrence] = {}
        self._next_by_importance: dict[bool, EventOccurrence | None] = {}
        self._counts: dict[int, int] = {}
        self._name_order: tuple[AnnualEvent, ...] | None = None
        self._date_order: tuple[AnnualEvent, ...] | None = None
        self._visible: dict[bool, tuple[int, tuple[str, ...]]] = {}
        self._overview: dict[int, tuple[OccurrencePreview, OccurrencePreview]] = {}

    async def async_load(self) -> None:
        """Load valid stored events while protecting malformed records from overwrite."""
        raw_records = await self._storage.async_load()
        loaded: dict[str, AnnualEvent] = {}
        invalid = 0
        for record in raw_records:
            try:
                event = AnnualEvent.from_dict(record)
                if event.id in loaded:
                    raise DuplicateEventIdError("duplicate stored event id")
                loaded[event.id] = event
            except (EventValidationError, TypeError, AttributeError):
                invalid += 1
        if invalid:
            _LOGGER.error(
                "Annual Events storage contains %d malformed record(s); valid records remain "
                "available but changes are disabled to protect stored data",
                invalid,
            )
        self._publish(loaded)
        self._invalid_storage_record_count = invalid

    @property
    def available(self) -> bool:
        """A closing entry no longer accepts requests."""
        return not self._closing

    @property
    def incomplete(self) -> bool:
        """A read-only subset is unsafe for pruning or reminder checkpoints."""
        return self._unverified or self._invalid_storage_record_count != 0

    async def async_drain(self) -> None:
        """Reject new requests and wait for an in-flight write before unloading."""
        self._closing = True
        async with self._lock:
            pass

    def resume(self) -> None:
        """An unsuccessful unload leaves this manager responsible for mutations."""
        self._closing = False

    def _ensure_storage_writable(self, revision: str | None = None) -> None:
        if self._closing:
            raise HomeAssistantError("Annual Events is reloading. Retry after it is ready.")
        if self._unverified:
            raise StorageIntegrityError(
                "The last save could not be verified. Reload and check your events before retrying."
            )
        if self.incomplete:
            raise StorageIntegrityError(_STORAGE_INTEGRITY_MESSAGE)
        if revision is not None and revision != self.revision:
            raise RevisionConflictError("The collection changed. Refresh and review your changes.")

    def _publish(self, snapshot: dict[str, AnnualEvent]) -> None:
        self._events = snapshot
        self.revision = uuid4().hex
        self._name_order = None
        self._visible.clear()
        self._cache_date = None
        self._reset_dates()

    def _reset_dates(self) -> None:
        self._date_order = None
        self._next_by_id.clear()
        self._next_by_importance.clear()
        self._counts.clear()
        self._overview.clear()

    async def _commit(self, snapshot: dict[str, AnnualEvent]) -> None:
        """Readers continue to see the last committed snapshot throughout I/O."""
        try:
            await self._storage.async_save([event.to_dict() for event in snapshot.values()])
        except StorageWriteError:
            # Losing the read-back is different from a failed replacement.
            # A later write from stale memory could erase a successful save.
            if not await self._previous_snapshot_intact():
                self._unverified = True
                self.revision = uuid4().hex
                if self.coordinator:
                    self.coordinator.async_stop()
                self._notify()
            raise
        self._publish(snapshot)
        try:
            self._notify()
        except Exception:
            # The save already succeeded. Retrying a successful create duplicates it.
            _LOGGER.exception("Saved Annual Events but could not refresh listeners")

    async def _previous_snapshot_intact(self) -> bool:
        try:
            rows = await self._storage.async_load()
            return (
                len(rows) == len(self._events)
                and {event.id: event for event in map(AnnualEvent.from_dict, rows)} == self._events
            )
        except Exception:
            return False

    async def async_create_event(self, data: dict[str, Any]) -> AnnualEvent:
        event = AnnualEvent.create(data)
        async with self._lock:
            self._ensure_storage_writable()
            if event.id in self._events:
                raise DuplicateEventIdError(f"event id already exists: {event.id}")
            await self._commit({**self._events, event.id: event})
        return event

    def _current(self, event_id: str, expected_updated_at: str | None) -> AnnualEvent:
        event = self.async_get_event(event_id)
        if expected_updated_at is not None and expected_updated_at != event.updated_at:
            raise RevisionConflictError("This event changed elsewhere. Review the latest version.")
        return event

    async def async_update_event(
        self, event_id: str, changes: dict[str, Any], *, expected_updated_at: str | None = None
    ) -> AnnualEvent:
        """Apply explicit fields and an optional optimistic concurrency check."""
        async with self._lock:
            self._ensure_storage_writable()
            old = self._current(event_id, expected_updated_at)
            new = old.updated(changes)
            await self._commit({**self._events, event_id: new})
        return new

    async def async_delete_event(
        self, event_id: str, *, expected_updated_at: str | None = None
    ) -> AnnualEvent:
        async with self._lock:
            self._ensure_storage_writable()
            old = self._current(event_id, expected_updated_at)
            candidate = self._events.copy()
            del candidate[event_id]
            await self._commit(candidate)
        return old

    def export(self) -> dict[str, Any]:
        """Do not present a partial collection as a complete backup."""
        self._ensure_storage_writable()
        return export_events(self.async_list_events())

    async def async_import(
        self, data: dict[str, Any], *, replace: bool, preview: bool, revision: str | None
    ) -> dict[str, Any]:
        """Validate one snapshot, then commit all changes or none."""
        async with self._lock:
            self._ensure_storage_writable(revision)
            if not preview and revision is None:
                raise EventValidationError("Preview the import before applying it.")
            candidate, result = prepare_import(data, self._events, replace=replace)
            if not preview and (result["added"] or result["updated"]):
                await self._commit(candidate)
            return {**result, "revision": self.revision, "preview": preview}

    async def async_bulk_update(
        self, event_ids: list[str], changes: dict[str, bool], revision: str
    ) -> int:
        """One verified write and one invalidation for the selected records."""
        async with self._lock:
            self._ensure_storage_writable(revision)
            if (
                not changes
                or not event_ids
                or set(changes) - {"enabled", "important", "share_with_assist", "expose_entity"}
            ):
                raise EventValidationError("Choose events and a supported change.")
            candidate = self._events.copy()
            changed = 0
            for event_id in set(event_ids):
                current = self.async_get_event(event_id)
                if any(getattr(current, key) is not value for key, value in changes.items()):
                    candidate[event_id] = current.updated(changes)
                    changed += 1
            if changed:
                await self._commit(candidate)
            return changed

    async def async_erase(self, revision: str) -> bool:
        """Clear records before history so a partial failure cannot replay them."""
        async with self._lock:
            self._ensure_storage_writable(revision)
            await self._commit({})
            if self.coordinator:
                try:
                    await self.coordinator.async_clear_history()
                except Exception:
                    # The verified collection change cannot be rolled back.
                    _LOGGER.error("Annual Events records were erased but history was not cleared")
                    return False
            return True

    def async_get_event(self, event_id: str) -> AnnualEvent:
        """Return one immutable event."""
        event = self._events.get(event_id)
        if event is None:
            raise EventNotFoundError(event_id)
        return event

    def async_list_events(self) -> list[AnnualEvent]:
        """Return a deterministic immutable-record snapshot."""
        if self._name_order is None:
            self._name_order = tuple(
                sorted(self._events.values(), key=lambda item: (normalize_text(item.name), item.id))
            )
        return list(self._name_order)

    def visible_metadata(self, *, admin: bool) -> tuple[int, tuple[str, ...]]:
        """Compute category labels once per permission level and revision."""
        if admin not in self._visible:
            categories = {category_key(label): label for label in BUILT_IN_CATEGORIES}
            count = 0
            for event in self.async_list_events():
                if admin or event.enabled:
                    count += 1
                    if event.category:
                        categories.setdefault(category_key(event.category), event.category)
            self._visible[admin] = count, tuple(categories.values())
        return self._visible[admin]

    def _ordered(self, next_first: tuple[date, LeapDayPolicy] | None) -> list[AnnualEvent]:
        if next_first is None:
            return self.async_list_events()
        today, policy = next_first
        self._select_cache(today, policy)
        if self._date_order is None:
            # Stable sort keeps normalized name and ID as the tie-breakers.
            events = self.async_list_events()
            events.sort(key=lambda e: self.next_for_event(e, today, policy).occurrence_date)
            self._date_order = tuple(events)
        return list(self._date_order)

    def async_search_events(
        self,
        query: str,
        *,
        limit: int | None = 50,
        category: str | None = None,
        enabled: bool | None = None,
        important: bool | None = None,
        expose_entity: bool | None = None,
        include_notes: bool = True,
        include_aliases: bool = True,
        assist_only: bool = False,
        next_first: tuple[date, LeapDayPolicy] | None = None,
    ) -> list[AnnualEvent]:
        """Filter cached order, or rank search matches when a query is supplied."""
        key = category_key(category)
        records = self._ordered(next_first)
        if (
            not query
            and not assist_only
            and all(value is None for value in (category, enabled, important, expose_entity))
        ):
            return records if limit is None else records[:limit]
        events = [
            event
            for event in records
            if (category is None or category_key(event.category) == key)
            and (not assist_only or (event.enabled and event.share_with_assist))
            and (enabled is None or event.enabled is enabled)
            and (important is None or event.important is important)
            and (expose_entity is None or event.expose_entity is expose_entity)
        ]
        if query:
            events = search_events(
                events,
                query,
                len(events),
                include_notes=include_notes,
                include_aliases=include_aliases,
                rank=next_first is None,
            )
        return events if limit is None else events[:limit]

    def async_get_upcoming(
        self,
        today: date,
        *,
        days: int,
        policy: LeapDayPolicy,
        limit: int | None = 100,
        assist_only: bool = False,
        category: str | None = None,
        important_only: bool = False,
        enabled_only: bool = True,
    ) -> list[EventOccurrence]:
        """Return sorted occurrences within a day horizon."""
        return self.async_get_occurrences_between(
            today,
            today + timedelta(days=days),
            policy=policy,
            limit=limit,
            category=category,
            important_only=important_only,
            enabled_only=enabled_only,
            assist_only=assist_only,
        )

    def async_get_next(
        self,
        today: date,
        *,
        policy: LeapDayPolicy,
        category: str | None = None,
        important_only: bool = False,
    ) -> EventOccurrence | None:
        """Return the next enabled occurrence matching collection filters."""
        self._select_cache(today, policy)
        if category is None and important_only in self._next_by_importance:
            return self._next_by_importance[important_only]
        key = category_key(category)
        candidates = (
            self.next_for_event(event, today, policy)
            for event in self._events.values()
            if event.enabled
            and (category is None or category_key(event.category) == key)
            and (not important_only or event.important)
        )
        result = min(candidates, key=occurrence_sort_key, default=None)
        if category is None:
            self._next_by_importance[important_only] = result
        return result

    def _select_cache(self, today: date, policy: LeapDayPolicy) -> None:
        if self._cache_date != (today, policy):
            self._cache_date = today, policy
            self._reset_dates()

    def _preview(self, start: date, end: date, policy: LeapDayPolicy) -> OccurrencePreview:
        total = 0

        def counted() -> Iterator[EventOccurrence]:
            nonlocal total
            for occurrence in iter_occurrences(self._events.values(), start, end, policy):
                total += 1
                yield occurrence

        preview = nsmallest(8, counted(), key=occurrence_sort_key)
        return OccurrencePreview(total, tuple(preview))

    def overview(
        self, today: date, days: int, policy: LeapDayPolicy
    ) -> tuple[OccurrencePreview, OccurrencePreview]:
        """Reuse the two independent previews while users type or change pages."""
        self._select_cache(today, policy)
        if days not in self._overview:
            present = self._preview(today, today, policy)
            future = (
                self._preview(today + timedelta(days=1), today + timedelta(days=days), policy)
                if days
                else OccurrencePreview(0, ())
            )
            self._overview[days] = present, future
            self._counts[days] = present.total + future.total
        return self._overview[days]

    def count_upcoming(self, today: date, days: int, policy: LeapDayPolicy) -> int:
        """Count every occurrence, even above public response limits."""
        self._select_cache(today, policy)
        if days not in self._counts:
            self._counts[days] = sum(
                1
                for _ in iter_occurrences(
                    self._events.values(), today, today + timedelta(days=days), policy
                )
            )
        return self._counts[days]

    def async_get_occurrences_between(
        self,
        start: date,
        end: date,
        *,
        policy: LeapDayPolicy,
        limit: int | None = None,
        assist_only: bool = False,
        category: str | None = None,
        important_only: bool = False,
        enabled_only: bool = True,
    ) -> list[EventOccurrence]:
        """Expand filtered annual records into concrete occurrences."""
        key = category_key(category)
        selected = [
            event
            for event in self._events.values()
            if (category is None or category_key(event.category) == key)
            and (not important_only or event.important)
            and (not enabled_only or event.enabled)
            and (not assist_only or (event.enabled and event.share_with_assist))
        ]
        results = occurrences_between(selected, start, end, policy, enabled_only=enabled_only)
        return results if limit is None else results[:limit]

    def next_for_event(
        self, event: AnnualEvent, today: date, policy: LeapDayPolicy
    ) -> EventOccurrence:
        """Return the next occurrence for an event."""
        if self._events.get(event.id) is not event:
            return next_occurrence(event, today, policy)
        self._select_cache(today, policy)
        if event.id not in self._next_by_id:
            self._next_by_id[event.id] = next_occurrence(event, today, policy)
        return self._next_by_id[event.id]

    def diagnostics_counts(self) -> dict[str, Any]:
        """Return aggregate-only, privacy-safe counts."""
        events = list(self._events.values())
        categories = Counter(
            event.category
            if event.category in BUILT_IN_CATEGORIES
            else "other"
            if event.category
            else "uncategorized"
            for event in events
        )
        return {
            "event_count": len(events),
            "enabled_count": sum(event.enabled for event in events),
            "important_count": sum(event.important for event in events),
            "exposed_entity_count": sum(event.expose_entity for event in events),
            "invalid_storage_record_count": self._invalid_storage_record_count,
            "storage_mutations_blocked": self.incomplete,
            "category_counts": dict(sorted(categories.items())),
        }
