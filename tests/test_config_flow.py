"""Tests for the single-entry config and options flows."""

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events.const import DOMAIN


async def test_config_flow_success(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Annual Events"
    assert result["data"] == {}


async def test_duplicate_prevention(hass):
    MockConfigEntry(domain=DOMAIN, data={}).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options_flow(hass):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "leap_day_policy": "mar_1",
            "upcoming_days": 60,
            "show_panel": False,
            "advance_notice_days": "30, 5, 1",
            "trigger_time": "08:30:00",
            "emit_day_of": False,
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["leap_day_policy"] == "mar_1"
    assert entry.options["advance_notice_days"] == [30, 5, 1]


async def test_real_options_http_round_trip(hass, hass_client):
    """Serializing the actual form catches unsupported voluptuous field validators."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await async_setup_component(hass, "config", {})
    client = await hass_client()
    path = "/api/config/config_entries/options/flow"
    res = await client.post(path, json={"handler": entry.entry_id})
    assert res.status == 200
    form = await res.json()
    values = {
        "leap_day_policy": "mar_1",
        "upcoming_days": 60,
        "show_panel": False,
        "advance_notice_days": "30, 5, 1",
        "trigger_time": "08:30:00",
        "emit_day_of": False,
        "expired_reminders": "skip",
    }
    assert {field["name"] for field in form["data_schema"]} == values.keys()
    step = f"{path}/{form['flow_id']}"
    retry = await (await client.post(step, json={**values, "advance_notice_days": "999"})).json()
    assert retry["errors"]["advance_notice_days"] == "invalid_advance_notice_days"
    fields = {item["name"]: item for item in retry["data_schema"]}
    assert fields["upcoming_days"]["default"] == 60
    assert fields["show_panel"]["default"] is False
    saved = await client.post(step, json=values)
    assert saved.status == 200
    assert (await saved.json())["type"] == "create_entry"
    await hass.async_block_till_done()
    assert dict(entry.options) == {**values, "advance_notice_days": [30, 5, 1]}


@pytest.mark.parametrize("days", [True, False, 7.9, 0, 3661])
async def test_options_whole_days(hass, days):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    form = await flow.async_init(entry.entry_id)
    if days is True:
        res = await flow.async_configure(form["flow_id"], {"upcoming_days": days})
        assert res["type"] == FlowResultType.FORM
        assert res["errors"]["upcoming_days"] == "invalid_upcoming_days"
    else:
        with pytest.raises(InvalidData):
            await flow.async_configure(form["flow_id"], {"upcoming_days": days})
    assert entry.options == {}


@pytest.mark.parametrize("invalid", ["7,,2", "7,", ",", "1_2", "1.5", "+2", "0", "367"])
async def test_offsets_round_trip_after_validation(hass, invalid):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    flow = hass.config_entries.options
    form = await flow.async_init(entry.entry_id)
    again = await flow.async_configure(form["flow_id"], {"advance_notice_days": invalid})
    assert again["errors"]["advance_notice_days"] == "invalid_advance_notice_days"
    saved = await flow.async_configure(form["flow_id"], {"advance_notice_days": ""})
    assert saved["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["advance_notice_days"] == []
