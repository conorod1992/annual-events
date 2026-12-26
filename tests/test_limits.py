"""Internal date expansion, search and display boundaries must not inherit API limits."""

from datetime import UTC, date, datetime, timedelta

import pytest
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events.calculations import LeapDayPolicy, occurrences_between
from custom_components.annual_events.calendar import AnnualEventsCalendar
from custom_components.annual_events.const import DOMAIN, EVENT_OCCURRENCE
from custom_components.annual_events.manager import AnnualEventsManager
from custom_components.annual_events.models import AnnualEvent, EventValidationError
from custom_components.annual_events.proactive import ProactiveEventCoordinator
from custom_components.annual_events.sensor import (
    NextAnnualEventNameSensor,
    UpcomingAnnualEventsSensor,
)
from custom_components.annual_events.services import async_register_services

from .conftest import MemoryStorage, event_data
from .test_proactive import MemoryDeliveryStorage


async def attach_collection(hass, records, **options):
    manager = AnnualEventsManager(MemoryStorage(records), lambda: None)
    await manager.async_load()
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options)
    entry.runtime_data = manager
    entry.add_to_hass(hass)
    return entry, manager


@pytest.mark.parametrize("size", [4999, 5000, 5001])
async def test_busy_day_preserves_every_internal_result(hass, freezer, size):
    freezer.move_to("2026-08-07 18:00:00+00:00")
    entries = [AnnualEvent.create(event_data(name=f"Item {i:04d}")).to_dict() for i in range(size)]
    entry, manager = await attach_collection(hass, entries)
    assert UpcomingAnnualEventsSensor(hass, entry, manager).native_value == size
    calendar = AnnualEventsCalendar(hass, manager)
    results = await calendar.async_get_events(
        hass, datetime(2026, 8, 7, tzinfo=UTC), datetime(2026, 8, 8, tzinfo=UTC)
    )
    assert len(results) == size
    await async_register_services(hass)
    response = await hass.services.async_call(
        DOMAIN, "get_for_date", {"date": "2026-08-07"}, blocking=True, return_response=True
    )
    assert response["count"] == min(size, 5000)
    assert response["has_more"] is (size > 5000)
    storage = MemoryDeliveryStorage(last_reconciled_date=date(2026, 8, 6))
    dispatched = []

    @callback
    def track(ev):
        dispatched.append(ev.data["delivery_id"])

    hass.bus.async_listen(EVENT_OCCURRENCE, track)
    # Share the real coordinator and outbox logic across two starts.
    for _ in range(2):
        coordinator = ProactiveEventCoordinator(hass, entry, manager, storage)
        await coordinator.async_start()
        await hass.async_block_till_done()
        coordinator.async_stop()
        assert len(storage.deliveries) == len(dispatched) == len(set(dispatched)) == size
    assert storage.save_count == 3


async def test_exact_multi_year_horizon_and_invalidation(hass, freezer):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    rows = [
        AnnualEvent.create(event_data(name=f"Item {i}", month=1 + i % 12, day=1 + i % 27))
        for i in range(510)
    ]
    rows.append(AnnualEvent.create(event_data(name="Leap", month=2, day=29)))
    entry, manager = await attach_collection(
        hass, [r.to_dict() for r in rows], upcoming_days=3660, leap_day_policy="leap_only"
    )
    today = date(2026, 8, 10)
    expected = len(
        occurrences_between(rows, today, today + timedelta(days=3660), LeapDayPolicy.LEAP_ONLY)
    )
    sensor = UpcomingAnnualEventsSensor(hass, entry, manager)
    assert expected > 5000 and sensor.native_value == expected
    await manager.async_update_event(rows[-1].id, {"enabled": False})
    assert sensor.native_value == expected - 3


async def test_shared_category_keys_and_tie_break(hass):
    _, manager = await attach_collection(hass, [])
    for name in ("_Adam", "Bob", "Anne-Marie", "Éamonn", "Éamonn"):
        await manager.async_create_event(event_data(name=name, category="Name Day"))
    for query in ("name day", "Name_Day", "name-day"):
        assert len(manager.async_search_events(query, category="NAME DAY")) == 5
    assert len(manager.async_search_events("éamonn")) == 2
    assert manager.async_search_events("anne marie")[0].name == "Anne-Marie"
    today = date(2026, 8, 1)
    upcoming = manager.async_get_upcoming(
        today, days=31, policy=LeapDayPolicy.FEB_28, category="Name day"
    )
    assert len(upcoming) == 5 and upcoming[0].name == "_Adam"
    assert upcoming[0] == manager.async_get_next(
        today, policy=LeapDayPolicy.FEB_28, category="name_day"
    )
    assert all(e.category == "name_day" for e in upcoming)
    item = await manager.async_create_event(event_data(category="School Club"))
    assert manager.async_search_events("", category="school_CLUB") == [item]
    assert item.category == "School Club"


async def test_legacy_long_names_and_last_date_are_readable(hass, freezer):
    freezer.move_to("2026-08-01 18:00:00+00:00")
    old = AnnualEvent.create(event_data()).to_dict()
    old.update(name="x" * 256, month=12, day=31, year=9999)
    _, manager = await attach_collection(hass, [old])
    assert not manager.incomplete
    backup = manager.export()
    assert backup["events"][0]["name"] == old["name"] and backup["review_before_import"] == [1]
    assert AnnualEventsCalendar(hass, manager).event is None
    assert len(NextAnnualEventNameSensor(hass, manager, important_only=False).native_value) <= 255
    edited = await manager.async_update_event(old["id"], {"important": True})
    assert len(edited.name) == 256
    assert (
        await manager.async_update_event(old["id"], {"name": "Repaired", "year": 70})
    ).name == "Repaired"
    assert manager.export()["review_before_import"] == []


@pytest.mark.parametrize("year", [1, 70, 99, 100, 9999, None])
def test_supported_years_and_names(year):
    assert AnnualEvent.create(event_data(name="x" * 120, year=year)).year == year
    for length in (121, 255, 256):
        with pytest.raises(EventValidationError, match="120"):
            AnnualEvent.create(event_data(name="x" * length))


async def test_action_and_model_reject_unrepresentable_values(hass):
    await attach_collection(hass, [])
    await async_register_services(hass)
    for fields in (
        {"name": "y" * 121},
        {"month": 12, "day": 31, "year": 9999},
        {"month": 2, "day": 29, "year": 1900},
    ):
        with pytest.raises(HomeAssistantError):
            await hass.services.async_call(
                DOMAIN, "create_event", event_data(**fields), blocking=True, return_response=True
            )


async def test_cached_previews_match_uncapped_calendar_for_each_policy(manager):
    leap = await manager.async_create_event(event_data(name="Leap", day=29, month=2))
    await manager.async_create_event(event_data(name="Year end", day=31, month=12))
    today = date(2027, 2, 28)
    for policy in LeapDayPolicy:
        for days in (0, 1, 365, 366, 3660):
            expected = occurrences_between(
                manager.async_list_events(), today, today + timedelta(days=days), policy
            )
            present, future = manager.overview(today, days, policy)
            assert (
                present.total + future.total
                == manager.count_upcoming(today, days, policy)
                == len(expected)
            )
            assert (
                list(present.occurrences) == [e for e in expected if e.occurrence_date == today][:8]
            )
            assert (
                list(future.occurrences) == [e for e in expected if e.occurrence_date > today][:8]
            )
            assert manager.overview(today, days, policy)[0] is present
    before = manager.async_list_events()
    before.clear()
    assert len(manager.async_list_events()) == 2
    await manager.async_delete_event(leap.id)
    assert not manager.overview(today, 1, LeapDayPolicy.FEB_28)[0].total


def test_serialized_arrays_are_independent_and_large_invalid_days_are_rejected():
    event = AnnualEvent.create(event_data(proactive_advance_days=[7]))
    data = event.to_dict()
    data["aliases"].clear()
    data["proactive_advance_days"].append(9)
    assert event.aliases == ("Mam",) and event.proactive_advance_days == (7,)
    with pytest.raises(EventValidationError):
        AnnualEvent.create(event_data(day=10**100))


async def test_empty_and_reversed_calendar_ranges(hass):
    _, manager = await attach_collection(hass, [AnnualEvent.create(event_data()).to_dict()])
    calendar = AnnualEventsCalendar(hass, manager)
    noon = datetime(2026, 8, 7, 12, tzinfo=UTC)
    for start, end in (
        (noon, noon),
        (noon, noon - timedelta(hours=1)),
        (noon, datetime.min.replace(tzinfo=UTC)),
    ):
        assert await calendar.async_get_events(hass, start, end) == []
    assert len(await calendar.async_get_events(hass, noon, noon + timedelta(hours=1))) == 1
