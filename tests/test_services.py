"""Tests for response-data actions."""

import pytest
import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events.const import DOMAIN
from custom_components.annual_events.manager import AnnualEventsManager
from custom_components.annual_events.services import async_register_services

from .conftest import MemoryStorage


async def setup_actions(hass):
    manager = AnnualEventsManager(MemoryStorage(), lambda: None)
    await manager.async_load()
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.runtime_data = manager
    entry.add_to_hass(hass)
    await async_register_services(hass)
    return manager


async def test_create_search_update_delete_actions(hass):
    await setup_actions(hass)
    created = await hass.services.async_call(
        DOMAIN,
        "create_event",
        {"name": "Oscar's birthday", "month": 4, "day": 6, "aliases": ["Dog"]},
        blocking=True,
        return_response=True,
    )
    event_id = created["event"]["id"]
    searched = await hass.services.async_call(
        DOMAIN, "search", {"query": "dog"}, blocking=True, return_response=True
    )
    assert searched["count"] == 1
    assert searched["events"][0]["id"] == event_id
    updated = await hass.services.async_call(
        DOMAIN,
        "update_event",
        {"event_id": event_id, "day": 7},
        blocking=True,
        return_response=True,
    )
    assert updated["event"]["day"] == 7
    deleted = await hass.services.async_call(
        DOMAIN, "delete_event", {"event_id": event_id}, blocking=True, return_response=True
    )
    assert deleted == {"deleted": True, "event_id": event_id}


async def test_action_validation_and_unknown_id(hass):
    await setup_actions(hass)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "create_event",
            {"name": "Bad", "month": 2, "day": 30},
            blocking=True,
            return_response=True,
        )
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            "delete_event",
            {"event_id": "00000000-0000-0000-0000-000000000000"},
            blocking=True,
            return_response=True,
        )
    with pytest.raises(vol.Invalid, match="expected integer"):
        await hass.services.async_call(
            DOMAIN,
            "get_upcoming",
            {"days": 7.9},
            blocking=True,
            return_response=True,
        )


async def test_mutation_actions_require_admin_user_context(
    hass, hass_ws_client, hass_read_only_access_token
):
    manager = await setup_actions(hass)
    existing = await manager.async_create_event({"name": "Protected event", "month": 8, "day": 7})
    read_only = await hass_ws_client(hass, hass_read_only_access_token)

    for service, service_data in (
        ("create_event", {"name": "Denied create", "month": 1, "day": 1}),
        ("update_event", {"event_id": existing.id, "name": "Denied update"}),
        ("delete_event", {"event_id": existing.id}),
    ):
        await read_only.send_json_auto_id(
            {
                "type": "call_service",
                "domain": DOMAIN,
                "service": service,
                "service_data": service_data,
                "return_response": True,
            }
        )
        denied = await read_only.receive_json()
        assert denied["success"] is False

    assert [event.name for event in manager.async_list_events()] == ["Protected event"]

    await read_only.send_json_auto_id(
        {
            "type": "call_service",
            "domain": DOMAIN,
            "service": "search",
            "service_data": {"query": "protected"},
            "return_response": True,
        }
    )
    allowed = await read_only.receive_json()
    assert allowed["success"] is True
    assert allowed["result"]["response"]["count"] == 1


async def test_get_next_and_get_for_date_filters(hass, freezer):
    freezer.move_to("2026-08-01 12:00:00+00:00")
    manager = await setup_actions(hass)
    await manager.async_create_event(
        {
            "name": "Ignored disabled",
            "month": 8,
            "day": 2,
            "category": "birthday",
            "important": True,
            "enabled": False,
        }
    )
    selected = await manager.async_create_event(
        {
            "name": "Selected",
            "month": 8,
            "day": 3,
            "year": 2000,
            "category": "birthday",
            "important": True,
        }
    )
    await manager.async_create_event({"name": "Other", "month": 8, "day": 3, "category": "holiday"})

    next_result = await hass.services.async_call(
        DOMAIN,
        "get_next",
        {"category": "birthday", "important_only": True},
        blocking=True,
        return_response=True,
    )
    assert next_result == {
        "event": {
            "event_id": selected.id,
            "name": "Selected",
            "category": "birthday",
            "occurrence_date": "2026-08-03",
            "occurrence_number": 26,
            "important": True,
            "days_until": 2,
        }
    }
    for_date = await hass.services.async_call(
        DOMAIN,
        "get_for_date",
        {"date": "2026-08-03", "category": "birthday", "important_only": True},
        blocking=True,
        return_response=True,
    )
    assert for_date["count"] == 1
    assert for_date["occurrences"][0]["event_id"] == selected.id

    empty = await hass.services.async_call(
        DOMAIN,
        "get_next",
        {"category": "missing"},
        blocking=True,
        return_response=True,
    )
    assert empty == {"event": None}


async def test_action_ranges_truncation_and_revision_guards(hass, freezer):
    """The Developer Tools actions should match the panel date and update contracts."""
    freezer.move_to("2026-08-01 18:00:00+00:00")
    manager = await setup_actions(hass)

    async def call(action, **data):
        return await hass.services.async_call(
            DOMAIN, action, data, blocking=True, return_response=True
        )

    for name in ("One", "Two"):
        created = (
            await call(
                "create_event",
                name=name,
                month=" 08 ",
                day="7",
                notes="Admin only",
                proactive_advance_days=["7", "30"],
                category="School Club",
            )
        )["event"]
        assert created["proactive_advance_days"] == [30, 7]
    summary = await call("search", query="Admin only")
    assert summary == {"events": [], "count": 0, "has_more": False}
    selected = await call(
        "get_between", start="2026-08-07", end="2026-08-07", category="school_club", limit=1
    )
    assert selected["count"] == 1 and selected["has_more"]
    assert selected["occurrences"][0]["name"] == "One"
    assert selected["occurrences"][0]["days_until"] == 6
    assert (await call("get_upcoming", days=5))["count"] == 0
    assert (await call("get_upcoming", days=6))["count"] == 2
    for start, end in (
        ("20260801", "2026-08-07"),
        ("2026-08-08", "2026-08-07"),
        ("1990-01-01", "2026-08-07"),
    ):
        with pytest.raises(HomeAssistantError):
            await call("get_between", start=start, end=end)
    stale = {"event_id": created["id"], "expected_updated_at": created["updated_at"]}
    fresh = (await call("update_event", **stale, important=True))["event"]
    assert fresh["updated_at"] != created["updated_at"]
    for action, changes in (("update_event", {"important": False}), ("delete_event", {})):
        with pytest.raises(HomeAssistantError, match="changed"):
            await call(action, **stale, **changes)
    assert manager.async_get_event(created["id"]).important
    deleted = await call(
        "delete_event", event_id=created["id"], expected_updated_at=fresh["updated_at"]
    )
    assert deleted["deleted"]


async def test_read_only_action_search_cannot_match_hidden_fields(
    hass, hass_ws_client, hass_read_only_access_token
):
    manager = await setup_actions(hass)
    await manager.async_create_event(
        {"name": "Visible", "month": 1, "day": 3, "aliases": ["Alias"], "notes": "Details"}
    )
    await manager.async_create_event({"name": "Dormant", "month": 1, "day": 3, "enabled": False})
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    for fields in (
        {"query": "Alias"},
        {"query": "Details"},
        {"query": "Dormant"},
        {"query": "", "enabled": False},
    ):
        await reader.send_json_auto_id(
            {
                "type": "call_service",
                "domain": DOMAIN,
                "service": "search",
                "service_data": fields,
                "return_response": True,
            }
        )
        data = await reader.receive_json()
        assert data["success"] and data["result"]["response"]["count"] == 0


@pytest.mark.parametrize(
    "value", [False, True, 2.0, 7.9, "1_2", "+2", "7.0", "7,,2", "2e1", {}, None]
)
def test_action_integer_validation(value):
    from custom_components.annual_events.schema import coerce_integer

    with pytest.raises(vol.Invalid, match="expected integer"):
        coerce_integer(value)
