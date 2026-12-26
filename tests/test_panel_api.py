"""Panel API contract across administrators, readers, edits, transfers and reload."""

from copy import deepcopy
from datetime import UTC, datetime

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.annual_events.const import (
    DELIVERY_STORAGE_KEY,
    DOMAIN,
    SIGNAL_UPDATED,
    STORAGE_KEY,
)
from custom_components.annual_events.diagnostics import async_get_config_entry_diagnostics
from custom_components.annual_events.models import AnnualEvent

from .conftest import event_data
from .test_websocket import setup_websocket


async def request(client, command, *, error=None, **params):
    await client.send_json_auto_id({"type": f"annual_events/{command}", **params})
    reply = await client.receive_json()
    if error:
        assert reply["success"] is False and reply["error"]["code"] == error, reply
        return reply["error"]
    assert reply["success"], reply
    return reply["result"]


async def test_two_editors_changes_and_stale_delete(hass, hass_ws_client, freezer):
    first, manager = await setup_websocket(hass, hass_ws_client)
    second = await hass_ws_client(hass)
    created = await request(
        first,
        "create",
        **event_data(notes="Line one\nLine two", aliases=["Dublin, IE", "Úna Murphy"]),
    )
    event_id = created["id"]
    stale = await request(second, "get", event_id=event_id)
    changed = await request(
        first,
        "update",
        event_id=event_id,
        important=True,
        expected_updated_at=created["updated_at"],
    )
    assert changed["updated_at"] != stale["updated_at"]
    assert changed["aliases"] == created["aliases"] and changed["notes"] == "Line one\nLine two"
    for command, fields in (("update", {"name": "Other"}), ("delete", {})):
        await request(
            second,
            command,
            event_id=event_id,
            expected_updated_at=stale["updated_at"],
            error="conflict",
            **fields,
        )
    fresh = await request(second, "get", event_id=event_id)
    merged = await request(
        second, "update", event_id=event_id, expected_updated_at=fresh["updated_at"], name="Other"
    )
    assert merged["important"] and merged["notes"] == created["notes"]
    assert manager.async_get_event(event_id).name == "Other"


async def test_summary_privacy_and_action_search(hass, hass_ws_client, hass_read_only_access_token):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    admin = await hass_ws_client(hass)
    reader = await hass_ws_client(hass, hass_read_only_access_token)
    manager = entry.runtime_data
    visible = await manager.async_create_event(
        event_data(
            name="Sample",
            year=1981,
            category="Family group",
            notes="Distinctive notes",
            aliases=["Museum"],
            expose_entity=True,
        )
    )
    disabled = await manager.async_create_event(
        event_data(name="Archived", enabled=False, category="Archived category")
    )
    await hass.async_block_till_done()
    for command, params in (
        ("list", {}),
        ("get", {"event_id": visible.id}),
        ("search", {"query": "sample"}),
    ):
        result = await request(reader, command, **params)
        event = result if command == "get" else result["events"][0]
        assert event["name"] == "Sample" and event["category"] == "Family group"
        assert (
            not {"year", "notes", "aliases", "created_at", "updated_at", "share_with_assist"}
            & event.keys()
        )
        assert "Archived" not in repr(result)
    settings = await request(reader, "settings")
    assert "Archived category" not in settings["categories"]
    assert not settings["is_admin"] and settings["event_count"] == 1
    assert settings["reminders"] is None
    await request(reader, "get", event_id=disabled.id, error="not_found")
    for needle in ["Distinctive", "Museum", "Archived"]:
        assert not (await request(reader, "list", search=needle))["events"]
        assert not (await request(reader, "search", query=needle))["events"]
        await reader.send_json_auto_id(
            {
                "type": "call_service",
                "domain": DOMAIN,
                "service": "search",
                "service_data": {"query": needle},
                "return_response": True,
            }
        )
        resp = await reader.receive_json()
        assert resp["success"] and resp["result"]["response"]["count"] == 0
    assert (await request(admin, "get", event_id=visible.id))["notes"] == "Distinctive notes"
    assert (await request(admin, "list", search="Distinctive"))["pagination"]["total"] == 1
    assert (await request(admin, "list", search="Museum"))["pagination"]["total"] == 1
    for cmd, fields in (
        ("export", {}),
        ("import", {"data": {}}),
        ("erase", {"confirm": "ERASE", "revision": manager.revision}),
        (
            "bulk",
            {
                "event_ids": [visible.id],
                "changes": {"enabled": False},
                "revision": manager.revision,
            },
        ),
    ):
        await request(reader, cmd, error="unauthorized", **fields)
    sensor_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"event_{visible.id}")
    attrs = hass.states.get(sensor_id).attributes
    assert not {"original_year", "notes", "aliases"} & attrs.keys()
    await manager.async_update_event(visible.id, {"expose_year": True})
    await hass.async_block_till_done()
    assert hass.states.get(sensor_id).attributes["original_year"] == 1981
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["category_counts"] == {"other": 2}
    assert all(
        v not in repr(diag)
        for v in ("Family group", "Archived", "Museum", "Distinctive", visible.id)
    )


@pytest.mark.parametrize("size", [49, 50, 51])
async def test_overview_never_loses_tomorrow_and_list_only_serializes_page(
    hass, hass_ws_client, freezer, size, monkeypatch
):
    client, manager = await setup_websocket(hass, hass_ws_client)
    freezer.move_to("2026-08-01 18:00:00+00:00")
    records = [
        AnnualEvent.create(event_data(name=f"Item {i}", day=1)).to_dict() for i in range(size)
    ]
    records.append(AnnualEvent.create(event_data(name="Tomorrow", day=2)).to_dict())
    await manager.async_import(
        {"domain": DOMAIN, "version": 1, "events": records},
        replace=False,
        preview=False,
        revision=manager.revision,
    )
    summary = await request(client, "overview")
    assert summary["today"]["total"] == size and summary["today"]["has_more"]
    assert summary["upcoming"]["occurrences"][0]["name"] == "Tomorrow"
    assert summary["upcoming"]["total"] == 1
    import custom_components.annual_events.websocket_api as ws

    calls = []
    real_summary = ws.event_summary

    def count(*args, **kwargs):
        calls.append(True)
        return real_summary(*args, **kwargs)

    monkeypatch.setattr(ws, "event_summary", count)
    page = await request(client, "list", limit=3)
    assert len(calls) == 3
    assert page["revision"] == summary["revision"] and page["local_date"] == summary["local_date"]
    assert (await request(client, "upcoming", limit=1))["has_more"]
    assert (await request(client, "search", query="Item", limit=1))["has_more"]
    assert (await request(client, "between", start="2026-08-01", end="2026-08-02", limit=1))[
        "has_more"
    ]


async def test_export_import_preview_bulk_and_conflict(hass, hass_ws_client):
    client, manager = await setup_websocket(hass, hass_ws_client)
    original = await manager.async_create_event(
        event_data(
            name="Original", notes="One\nTwo", aliases=["Last, First"], share_with_assist=True
        )
    )
    exported = await request(client, "export")
    assert exported["events"] == [original.to_dict()]
    await manager.async_update_event(original.id, {"name": "Current"})
    more = AnnualEvent.create(event_data(name="Another", expose_entity=True))
    exported["events"].append(more.to_dict())
    initial = manager.revision
    preview = await request(client, "import", data=exported)
    assert (preview["added"], preview["updated"], preview["skipped"]) == (1, 0, 1)
    assert preview["preview"] and preview["revision"] == initial == manager.revision
    await request(client, "import", data=exported, preview=False, error="invalid_format")
    preview = await request(client, "import", data=exported, duplicates="replace")
    assert preview["updated"] == 1 and preview["shared"] == preview["exposed"] == 1
    for invalid in [
        more.to_dict(),
        {"month": 0},
        {**more.to_dict(), "name": "a" * 121},
        {**more.to_dict(), "extra": True},
    ]:
        bad = deepcopy(exported)
        bad["events"].append(invalid)
        await request(
            client,
            "import",
            data=bad,
            duplicates="replace",
            preview=False,
            revision=initial,
            error="invalid_format",
        )
    assert manager.revision == initial and len(manager.async_list_events()) == 1
    untouched = await manager.async_create_event(event_data(name="Newer"))
    await request(
        client,
        "import",
        data=exported,
        duplicates="replace",
        preview=False,
        revision=initial,
        error="conflict",
    )
    revision = (await request(client, "import", data=exported, duplicates="replace"))["revision"]
    saved = await request(
        client, "import", data=exported, duplicates="replace", preview=False, revision=revision
    )
    assert saved["updated"] == saved["added"] == 1 and saved["revision"] != revision
    assert manager.async_get_event(original.id).name == "Original"
    assert manager.async_get_event(untouched.id) == untouched
    assert manager.async_get_event(more.id) == more
    await request(
        client,
        "bulk",
        event_ids=[more.id],
        changes={"share_with_assist": True},
        revision=revision,
        error="conflict",
    )
    await request(
        client,
        "bulk",
        event_ids=[more.id, "missing"],
        changes={"share_with_assist": True},
        revision=saved["revision"],
        error="not_found",
    )
    assert not manager.async_get_event(more.id).share_with_assist
    response = await request(
        client,
        "bulk",
        event_ids=[more.id, untouched.id],
        changes={"share_with_assist": True},
        revision=saved["revision"],
    )
    assert response["updated"] == 2
    assert all(row.share_with_assist for row in manager.async_list_events())


async def authenticated_client(hass, hass_ws_client, hass_admin_user):
    """Issue a test token at the simulated time, after Core has registered its HTTP routes."""
    refresh = await hass.auth.async_create_refresh_token(
        hass_admin_user, client_id="https://example.com/"
    )
    return await hass_ws_client(hass, hass.auth.async_create_access_token(refresh))


async def test_confirmed_erase_and_reload(
    hass, hass_ws_client, hass_storage, freezer, hass_admin_user
):
    freezer.move_to("2026-08-07 18:00:00+00:00")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    client = await authenticated_client(hass, hass_ws_client, hass_admin_user)
    previous = entry.runtime_data.revision
    event = await entry.runtime_data.async_create_event(event_data())
    await hass.async_block_till_done()
    key = f"{DELIVERY_STORAGE_KEY}.{entry.entry_id}"
    assert hass_storage[key]["data"]["deliveries"]
    revision = entry.runtime_data.revision
    await request(client, "erase", revision=revision, confirm="no", error="invalid_format")
    await request(client, "erase", revision=previous, confirm="ERASE", error="conflict")
    assert entry.runtime_data.async_get_event(event.id) == event
    assert (await request(client, "erase", revision=revision, confirm="ERASE"))["history_cleared"]
    await hass.async_block_till_done()
    assert not hass_storage[STORAGE_KEY]["data"]["events"]
    assert not hass_storage[key]["data"]["deliveries"] and not hass_storage[key]["data"]["pending"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert not entry.runtime_data.async_list_events()


async def test_subscription_and_midnight_refresh(hass, hass_ws_client, freezer, hass_admin_user):
    await hass.config.async_set_time_zone("Europe/Dublin")
    freezer.move_to("2026-12-30 23:59:54+00:00")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    client = await authenticated_client(hass, hass_ws_client, hass_admin_user)
    await entry.runtime_data.async_create_event(event_data(month=12, day=31))
    await hass.async_block_till_done()
    assert (await request(client, "overview"))["upcoming"]["total"] == 1
    await client.send_json_auto_id({"type": "annual_events/subscribe"})
    response = await client.receive_json()
    sub = response["id"]
    assert response["success"]
    freezer.move_to("2026-12-31 00:00:04+00:00")
    async_fire_time_changed(hass, datetime(2026, 12, 31, 0, 0, 4, tzinfo=UTC))
    await hass.async_block_till_done()
    assert (await client.receive_json()) == {"id": sub, "type": "event", "event": {}}
    assert (await request(client, "overview"))["today"]["total"] == 1
    assert hass.states.get("sensor.next_annual_event").attributes["days_until"] == 0
    await client.send_json_auto_id({"type": "unsubscribe_events", "subscription": sub})
    assert (await client.receive_json())["success"]
    async_dispatcher_send(hass, SIGNAL_UPDATED)
    assert (await request(client, "overview"))["today"]["total"] == 1


async def test_time_zone_change_refreshes_date_order_and_sensors(hass, freezer):
    """Changing the HA time zone must invalidate the date without another edit."""
    await hass.config.async_set_time_zone("Europe/Dublin")
    freezer.move_to("2026-08-03 00:30:00+00:00")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"trigger_time": "23:00:00"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    original = entry.runtime_data
    await original.async_create_event(event_data(name="Local day", day=2))
    await original.async_create_event(event_data(name="Dublin day", day=3))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.next_annual_event_name").state == "Dublin day"
    await hass.config.async_update(time_zone="America/Los_Angeles")
    await hass.async_block_till_done()
    assert entry.runtime_data is not original and not original.available
    assert hass.states.get("sensor.next_annual_event_name").state == "Local day"
    assert hass.states.get("sensor.next_annual_event").attributes["days_until"] == 0


async def test_order_filter_permissions_and_cache_invalidation(hass, hass_ws_client, freezer):
    client, manager = await setup_websocket(hass, hass_ws_client)
    freezer.move_to("2026-08-01 18:00:00+00:00")
    hidden = await manager.async_create_event(
        event_data(name="Alpha", day=1, enabled=False, category="Hidden club", aliases=["Find"])
    )
    await manager.async_create_event(event_data(name="Alpha Find", day=2))
    beta = await manager.async_create_event(event_data(name="Beta Find", day=1))
    assert manager.visible_metadata(admin=True)[0] == 3
    count, categories = manager.visible_metadata(admin=False)
    assert count == 2 and "Hidden club" not in categories
    assert (await request(client, "overview"))["today"]["total"] == 1

    async def names(**kwargs):
        return [r["name"] for r in (await request(client, "list", **kwargs))["events"]]

    assert await names(search="Find") == ["Alpha", "Beta Find", "Alpha Find"]
    assert await names(sort="relevance", search="Find") == ["Alpha", "Alpha Find", "Beta Find"]
    assert await names(sort="name", search="Find", direction="desc") == [
        "Beta Find",
        "Alpha Find",
        "Alpha",
    ]
    assert await names(sort="name", offset=1, limit=1) == ["Alpha Find"]
    assert await names(sort="next_occurrence", direction="desc") == [
        "Alpha Find",
        "Beta Find",
        "Alpha",
    ]
    assert await names() == ["Alpha", "Beta Find", "Alpha Find"]
    await manager.async_update_event(hidden.id, {"enabled": True})
    await manager.async_update_event(beta.id, {"day": 3, "name": "New"})
    assert await names() == ["Alpha", "Alpha Find", "New"]
    assert "Hidden club" in manager.visible_metadata(admin=False)[1]
    result = await request(client, "overview")
    assert result["today"]["occurrences"][0]["name"] == "Alpha"
    assert result["upcoming"]["total"] == 2
    freezer.move_to("2026-08-02 18:00:00+00:00")
    assert await names() == ["Alpha Find", "New", "Alpha"]
    assert (await request(client, "overview"))["today"]["occurrences"][0]["name"] == "Alpha Find"
    await manager.async_delete_event(hidden.id)
    assert "Hidden club" not in manager.visible_metadata(admin=True)[1]
