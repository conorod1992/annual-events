"""Tests for contributed read-only LLM tools."""

import pytest
import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.helpers.llm import LLMContext, ToolInput
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events.const import DOMAIN
from custom_components.annual_events.manager import AnnualEventsManager

from .conftest import MemoryStorage, event_data

pytest.importorskip("homeassistant.components.llm")
from custom_components.annual_events.llm import async_get_tools


async def test_llm_read_tools(hass, freezer):
    freezer.move_to("2026-08-01 12:00:00+00:00")
    manager = AnnualEventsManager(MemoryStorage(), lambda: None)
    await manager.async_load()
    await manager.async_create_event(
        event_data(year=2000, important=True, share_with_assist=True, notes="admin-only")
    )
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.runtime_data = manager
    entry.add_to_hass(hass)
    context = LLMContext(
        platform="conversation",
        context=None,
        language="en",
        assistant="conversation",
        device_id=None,
    )
    await manager.async_create_event(event_data(name="Unshared"))
    await manager.async_create_event(
        event_data(name="Disabled", enabled=False, share_with_assist=True)
    )
    assert async_get_tools(hass, context, "homeassistant") is None
    contribution = async_get_tools(hass, context, "assist")
    tools = {tool.name: tool for tool in contribution.tools}
    assert set(tools) == {
        "annual_events__search_annual_events",
        "annual_events__get_upcoming_annual_events",
        "annual_events__get_annual_events_between",
    }
    assert "read-only" in contribution.prompt

    searched = await tools["annual_events__search_annual_events"].async_call(
        hass,
        ToolInput("annual_events__search_annual_events", {"query": "mam", "limit": 10}),
        context,
    )
    searched = getattr(searched, "data", searched)
    assert not (
        {"notes", "year", "aliases", "created_at", "updated_at"} & searched["events"][0].keys()
    )
    assert searched["count"] == 1
    assert searched["events"][0]["occurrence_number"] == 26

    upcoming = await tools["annual_events__get_upcoming_annual_events"].async_call(
        hass,
        ToolInput(
            "annual_events__get_upcoming_annual_events",
            {"days": 10, "important_only": True, "limit": 10},
        ),
        context,
    )
    upcoming = getattr(upcoming, "data", upcoming)
    assert upcoming["count"] == 1
    assert upcoming["occurrences"][0]["days_until"] == 6

    between = await tools["annual_events__get_annual_events_between"].async_call(
        hass,
        ToolInput(
            "annual_events__get_annual_events_between",
            {"start": "2026-08-01", "end": "2026-08-08", "important_only": False, "limit": 10},
        ),
        context,
    )
    between = getattr(between, "data", between)
    assert between["count"] == 1

    with pytest.raises(vol.Invalid):
        tools["annual_events__get_upcoming_annual_events"].parameters(
            {"days": 7.9, "important_only": False, "limit": 10}
        )

    with pytest.raises(HomeAssistantError):
        await tools["annual_events__get_annual_events_between"].async_call(
            hass,
            ToolInput(
                "annual_events__get_annual_events_between",
                {"start": "2027-01-01", "end": "2026-01-01", "important_only": False, "limit": 10},
            ),
            context,
        )


@pytest.mark.parametrize(
    ("name", "fields", "invalid"),
    [
        (
            "annual_events__search_annual_events",
            {"query": "Example"},
            [{}, {"query": 12}, {"query": "Test", "limit": 0}],
        ),
        (
            "annual_events__get_upcoming_annual_events",
            {},
            [
                {"days": True},
                {"days": 7.9},
                {"days": -1},
                {"important_only": "yes"},
                {"limit": 101},
            ],
        ),
        (
            "annual_events__get_annual_events_between",
            {"start": "2026-08-01", "end": "2026-08-31"},
            [{"start": "oops", "end": "2026-08-31"}, {"start": "2000-01-01", "end": "2050-01-01"}],
        ),
    ],
)
async def test_assist_defaults(hass, freezer, name, fields, invalid, caplog):
    freezer.move_to("2026-08-01 18:00:00+00:00")
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await entry.runtime_data.async_create_event(
        {"name": "Example", "month": 8, "day": 10, "share_with_assist": True, "notes": "Hidden"}
    )
    await entry.runtime_data.async_create_event({"name": "Example unshared", "month": 8, "day": 10})
    assert await async_setup_component(hass, "llm", {})
    ctx = llm.LLMContext(
        platform="conversation",
        context=None,
        language="en",
        assistant="conversation",
        device_id=None,
    )
    api = await llm.async_get_api(hass, "assist", ctx)
    tool = next(t for t in api.tools if t.name == name)
    assert tool.integration == DOMAIN
    if hasattr(llm, "ToolAnnotations"):
        assert tool.annotations.read_only and tool.annotations.idempotent
        assert not tool.annotations.open_world and not tool.annotations.destructive
    # Use the serializer paired with Core's own custom_serializer sentinel.
    # Core 2026.9 imports to_openapi directly. Later versions import the module.
    if hasattr(llm, "probatio"):
        convert = llm.probatio.to_openapi
    elif hasattr(llm, "to_openapi"):
        convert = llm.to_openapi
    else:
        from voluptuous_openapi import convert

    schema = convert(tool.parameters, custom_serializer=api.custom_serializer)
    assert schema["properties"]["limit"]["type"] == "integer"
    response = await api.async_call_tool(llm.ToolInput(name, tool.parameters(fields)))
    minimal = await api.async_call_tool(llm.ToolInput(name, fields))
    data = getattr(minimal, "data", minimal)
    assert data == getattr(response, "data", response)
    assert data["count"] == 1 and not data["has_more"]
    assert "Hidden" not in repr(data)
    for args in invalid:
        with pytest.raises(HomeAssistantError):
            await api.async_call_tool(llm.ToolInput(name, args))
    assert not any(
        "annual_events" in r.message
        and ("deprecated" in r.message or "will stop working" in r.message)
        for r in caplog.records
    )
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert async_get_tools(hass, ctx, "assist") is None
