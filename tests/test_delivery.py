"""Edits during delivery, clock changes, retries and bounded catch-up."""

from copy import deepcopy
from datetime import date, datetime, timedelta

import pytest
from homeassistant.core import callback
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.annual_events.calculations import LeapDayPolicy
from custom_components.annual_events.const import DOMAIN, EVENT_CATCH_UP, EVENT_OCCURRENCE
from custom_components.annual_events.manager import AnnualEventsManager
from custom_components.annual_events.models import AnnualEvent
from custom_components.annual_events.proactive import DeliveryState, ProactiveEventCoordinator
from custom_components.annual_events.storage import StorageWriteError

from .conftest import MemoryStorage


def event(name="Test", month=8, day=10, **extra):
    return AnnualEvent.create(dict(name=name, month=month, day=day, **extra))


async def prepare(hass, events, **options):
    manager = AnnualEventsManager(MemoryStorage([e.to_dict() for e in events]), lambda: None)
    await manager.async_load()
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options)
    entry.runtime_data = manager
    entry.add_to_hass(hass)
    return entry, manager


class Delivery:
    def __init__(self, state):
        self.state = state
        self.saves = 0
        self.on_first_save = None

    async def async_load(self):
        return deepcopy(self.state)

    async def async_save(self, state):
        self.saves += 1
        self.state = deepcopy(state)
        if self.on_first_save and self.saves == 1:
            await self.on_first_save()


def observe(hass):
    seen = []

    @callback
    def watch(ev):
        seen.append(dict(ev.data))

    hass.bus.async_listen(EVENT_OCCURRENCE, watch)
    return seen


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"enabled": False}, []),
        ({"day": 11}, []),
        ({"proactive_mode": "off"}, []),
        ({"proactive_mode": "custom", "proactive_day_of": False}, []),
        ({"name": "Edited"}, ["Edited"]),
        (None, []),
    ],
)
async def test_revalidate_during_outbox_write(hass, changes, expected):
    a, b, c = event("Alpha"), event("Bravo"), event("Charlie")
    entry, manager = await prepare(hass, [a, b, c])
    storage = Delivery(DeliveryState({}, date(2026, 8, 9)))

    async def edit():
        if changes:
            await manager.async_update_event(b.id, changes)
        else:
            await manager.async_delete_event(b.id)

    storage.on_first_save = edit
    coordinator = ProactiveEventCoordinator(hass, entry, manager, storage)
    seen = observe(hass)
    await coordinator.async_reconcile(date(2026, 8, 10))
    await hass.async_block_till_done()
    assert [r["name"] for r in seen] == ["Alpha", *expected, "Charlie"]
    assert storage.state.last_reconciled_date == date(2026, 8, 10)
    assert not storage.state.pending


async def test_pending_removed_for_deleted_record(hass, freezer):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    row = event("Deleted event", day=1)
    entry, manager = await prepare(hass, [])
    key = f"{row.id}|2026-08-01|today|-"
    occurrence = manager.next_for_event(row, date(2026, 8, 1), LeapDayPolicy.FEB_28)
    payload = {**occurrence.to_dict(relative_to=date(2026, 8, 1)), "trigger": "today"}
    state = DeliveryState(
        {}, date(2026, 8, 1), {key: {"delivered_on": "2026-08-01", "payload": payload}}
    )
    storage = Delivery(state)
    c = ProactiveEventCoordinator(hass, entry, manager, storage)
    seen = observe(hass)
    await c.async_start()
    await hass.async_block_till_done()
    c.async_stop()
    assert not seen and not storage.state.pending


@pytest.mark.parametrize(
    ("zone", "before", "wake", "trigger"),
    [
        ("Europe/Dublin", "2027-03-28T00:59:49+00:00", "2027-03-28T01:00:05+00:00", "01:30:00"),
        ("America/New_York", "2027-03-14T06:59:49+00:00", "2027-03-14T07:00:05+00:00", "02:30:00"),
        (
            "Australia/Lord_Howe",
            "2027-10-02T15:29:49+00:00",
            "2027-10-02T15:30:05+00:00",
            "02:15:00",
        ),
    ],
)
async def test_skipped_local_trigger_fires_at_first_valid_minute(
    hass, freezer, zone, before, wake, trigger
):
    await hass.config.async_set_time_zone(zone)
    freezer.move_to(before)
    local_day = dt_util.now().date()
    entry, manager = await prepare(
        hass, [event(month=local_day.month, day=local_day.day)], trigger_time=trigger
    )
    storage = Delivery(DeliveryState({}, local_day - timedelta(days=1)))
    seen = observe(hass)
    c = ProactiveEventCoordinator(hass, entry, manager, storage)
    await c.async_start()
    try:
        assert not seen
        freezer.move_to(wake)
        async_fire_time_changed(hass, datetime.fromisoformat(wake))
        await hass.async_block_till_done()
        assert len(seen) == 1 and seen[0]["days_remaining"] == 0
        assert storage.state.last_reconciled_date == local_day
    finally:
        c.async_stop()


@pytest.mark.parametrize(
    ("zone", "first", "second"),
    [
        ("Europe/Dublin", "2027-10-31T00:30:05+00:00", "2027-10-31T01:30:05+00:00"),
        ("America/New_York", "2027-11-07T05:30:05+00:00", "2027-11-07T06:30:05+00:00"),
    ],
)
async def test_repeated_hour_never_duplicates(hass, freezer, zone, first, second):
    await hass.config.async_set_time_zone(zone)
    freezer.move_to(datetime.fromisoformat(first) - timedelta(minutes=3))
    day = dt_util.now().date()
    entry, manager = await prepare(
        hass, [event(month=day.month, day=day.day)], trigger_time="01:30:00"
    )
    storage = Delivery(DeliveryState({}, day - timedelta(days=1)))
    seen = observe(hass)
    c = ProactiveEventCoordinator(hass, entry, manager, storage)
    await c.async_start()
    try:
        for clock in (first, second):
            freezer.move_to(clock)
            async_fire_time_changed(hass, datetime.fromisoformat(clock))
            await hass.async_block_till_done()
            assert len(seen) == 1
    finally:
        c.async_stop()


@pytest.mark.parametrize("mode", ["replay", "skip", "summary"])
async def test_expired_policy_and_scheduled_values(hass, freezer, mode):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    entry, manager = await prepare(
        hass, [event("Past", day=9), event("Today"), event("Soon", day=15)], expired_reminders=mode
    )
    storage = Delivery(DeliveryState({}, date(2026, 8, 2)))
    seen = observe(hass)
    summaries = []

    @callback
    def observe_summary(ev):
        summaries.append(ev.data)

    hass.bus.async_listen(EVENT_CATCH_UP, observe_summary)
    c = ProactiveEventCoordinator(hass, entry, manager, storage)
    await c.async_start()
    await hass.async_block_till_done()
    c.async_stop()
    counts = [(r["name"], r["days_until"], r["days_remaining"]) for r in seen]
    if mode == "replay":
        assert counts == [("Today", 7, 0), ("Soon", 7, 5), ("Past", 0, -1), ("Today", 0, 0)]
    else:
        assert counts == [("Soon", 7, 5), ("Today", 0, 0)]
    assert [s["scheduled_for"] for s in summaries] == (
        ["2026-08-03", "2026-08-09"] if mode == "summary" else []
    )
    assert len(storage.state.deliveries) == 4


@pytest.mark.parametrize("failed_step", [1, 2, 3])
async def test_retry_after_outbox_ack_or_checkpoint_failure(hass, freezer, failed_step):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    entry, manager = await prepare(hass, [event(), event("Next", day=11)])

    class Interrupted(Delivery):
        async def async_save(self, state):
            if self.saves + 1 == failed_step:
                self.saves += 1
                raise StorageWriteError("Transient failure")
            await super().async_save(state)

    storage = Interrupted(DeliveryState({}, date(2026, 8, 9)))
    seen = observe(hass)
    c = ProactiveEventCoordinator(hass, entry, manager, storage)
    await c.async_start()
    try:
        await hass.async_block_till_done()
        assert len(seen) == (0 if failed_step == 1 else 1)
        assert storage.state.last_reconciled_date == date(2026, 8, 9)
        assert c.status["retry_pending"]
        freezer.move_to("2026-08-11 18:00:00+00:00")
        c._time_changed(dt_util.now())
        await hass.async_block_till_done()
        assert [r["name"] for r in seen] == ["Test", "Next"]
        assert storage.state.last_reconciled_date == date(2026, 8, 11)
        assert not c.status["retry_pending"]
    finally:
        c.async_stop()


async def test_retry_late_edit_after_midnight_when_day_already_completed(hass, freezer):
    """The retry must not lose new work just because the date already has a checkpoint."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to("2026-08-10 23:59:30+00:00")
    entry, manager = await prepare(hass, [event("Late addition")])

    class FirstWriteFails(Delivery):
        async def async_save(self, state):
            if self.saves == 0:
                self.saves += 1
                raise StorageWriteError("Temporary storage problem")
            await super().async_save(state)

    storage = FirstWriteFails(DeliveryState({}, date(2026, 8, 10)))
    received = observe(hass)
    coordinator = ProactiveEventCoordinator(hass, entry, manager, storage)
    await coordinator.async_start()
    try:
        assert not received and not storage.state.pending
        assert coordinator.status["retry_pending"]
        pending = coordinator.status["pending_count"]
        retry = datetime.fromisoformat("2026-08-11T00:00:35+00:00")
        freezer.move_to(retry)
        async_fire_time_changed(hass, retry)
        await hass.async_block_till_done()
        assert [row["scheduled_for"] for row in received] == ["2026-08-10"]
        assert received[0]["days_remaining"] == -1 and received[0]["is_catch_up"]
        assert pending == 1 and not coordinator.status["pending_count"]
        assert not coordinator.status["retry_pending"]
        assert len(storage.state.deliveries) == 1 and not storage.state.pending
    finally:
        coordinator.async_stop()
