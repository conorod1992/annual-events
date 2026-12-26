"""Exercise an isolated real Core and frontend with a temporary local collection.

Run with python -m tests_live.run --engine chromium from the repo root.
"""

import argparse
import asyncio
import json
import logging
import socket
import tempfile
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path

from aiohttp import ClientSession
from homeassistant import bootstrap, loader
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components.onboarding.const import STEPS
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers import llm

from custom_components.annual_events.const import DOMAIN, EVENT_OCCURRENCE, STORAGE_KEY
from custom_components.annual_events.models import AnnualEvent

_LOGGER = logging.getLogger("annual_events.tests")
today = datetime.now(UTC).date()


def seed(folder, corrupt):
    folder.mkdir()

    def save(key, data, v=1):
        (folder / key).write_text(
            json.dumps({"version": v, "minor_version": 1, "key": key, "data": data}),
            encoding="utf-8",
        )

    def make(name, offset, **values):
        target = today + timedelta(days=offset)
        return AnnualEvent.create(
            {
                "name": name,
                "day": target.day,
                "month": target.month,
                "category": "birthday",
                **values,
            }
        ).to_dict()

    save("onboarding", {"done": list(STEPS)}, 4)
    if corrupt:
        (folder / STORAGE_KEY).write_text('{"version":1,"data":{"events":[', encoding="utf-8")
        return
    save(
        STORAGE_KEY,
        {
            "schema_version": 1,
            "events": [
                make(
                    "Alex\u2019s birthday",
                    0,
                    year=2000,
                    important=True,
                    icon="mdi:cake-variant",
                    notes="Example note",
                    expose_entity=True,
                    share_with_assist=True,
                ),
                make(
                    "River\u2019s adoption",
                    1,
                    category="pet",
                    icon="mdi:paw",
                    aliases=["River, the dog", "Rí Rua"],
                    notes="Line one\nLine two",
                ),
                make("Family anniversary", 5, category="anniversary", important=True),
                make("First day at work", 17, category="work"),
                make("Dormant date", 21, category="custom", enabled=False),
            ],
        },
    )


async def exercise(hass, base, folder, args):
    _LOGGER.warning(
        "Core %s. Frontend %s", version("homeassistant"), version("home-assistant-frontend")
    )
    received = []

    @callback
    def track(event):
        received.append(event.data["name"])

    hass.bus.async_listen("ae_test_received", track)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    entry = result["result"]
    await hass.async_block_till_done()
    if args.corrupt:
        assert entry.state is ConfigEntryState.SETUP_ERROR
        assert not hasattr(entry, "runtime_data")
        assert not (folder / STORAGE_KEY).exists()
        evidence = list(folder.glob(STORAGE_KEY + ".corrupt.*"))
        assert (
            len(evidence) == 1
            and evidence[0].read_text(encoding="utf-8") == '{"version":1,"data":{"events":['
        )
        assert not await hass.config_entries.async_reload(entry.entry_id)
        assert not (folder / STORAGE_KEY).exists()
        return
    assert entry.state is ConfigEntryState.LOADED, entry.reason
    # Always exercise cold startup after the trigger, regardless of runner time zone.
    hass.config_entries.async_update_entry(
        entry, options={"trigger_time": "00:00:00", "advance_notice_days": [7]}
    )
    await hass.async_block_till_done()
    assert not received
    await hass.async_start()
    await hass.async_block_till_done()
    assert received == ["Alex\u2019s birthday"], received
    assert len(entry.runtime_data.async_list_events()) == 5
    assert hass.states.get("sensor.upcoming_annual_events").state == "4"
    assert hass.states.get("calendar.annual_events").state == "on"

    user = await hass.auth.async_create_user(
        "Local Test", group_ids=[GROUP_ID_ADMIN], local_only=True
    )
    refresh = await hass.auth.async_create_refresh_token(user, client_id=base + "/")
    access = hass.auth.async_create_access_token(refresh)
    async with ClientSession(headers={"Authorization": f"Bearer {access}"}) as client:
        async with client.post(
            base + "/api/config/config_entries/options/flow", json={"handler": entry.entry_id}
        ) as response:
            assert response.status == 200, response.status
            body = await response.json()
            assert len(body["data_schema"]) == 7
        async with client.post(
            base + "/api/config/config_entries/options/flow/" + body["flow_id"],
            json={
                "trigger_time": "09:00:00",
                "advance_notice_days": "7",
                "show_panel": True,
                "upcoming_days": 30,
                "leap_day_policy": "feb_28",
                "emit_day_of": True,
                "expired_reminders": "replay",
            },
        ) as response:
            assert response.status == 200 and (await response.json())["type"] == "create_entry"
        await hass.async_block_till_done()
        assert entry.options["trigger_time"] == "09:00:00"
        assert entry.options["advance_notice_days"] == [7]
        async with client.get(base + "/annual_events_static/annual-events-panel.js") as response:
            assert response.status == 200

    context = llm.LLMContext(
        platform="conversation",
        context=Context(user_id=user.id),
        language="en",
        assistant="conversation",
        device_id=None,
    )
    assistant = await llm.async_get_api(hass, "assist", context)
    for name, args_in in [
        ("search_annual_events", {"query": "Alex"}),
        ("get_upcoming_annual_events", {}),
        ("get_annual_events_between", {"start": today.isoformat(), "end": today.isoformat()}),
    ]:
        key = f"{DOMAIN}__{name}"
        tool = next(t for t in assistant.tools if t.name == key)
        assert tool.integration == DOMAIN and tool.annotations.read_only
        schema = llm.probatio.to_openapi(
            tool.parameters, custom_serializer=assistant.custom_serializer
        )
        assert schema["properties"]["limit"]["type"] == "integer"
        result = await assistant.async_call_tool(llm.ToolInput(key, args_in))
        assert (
            not result.error
            and result.data["count"] == 1
            and "Example note" not in repr(result.data)
        )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert received == ["Alex\u2019s birthday"]
    if args.engine:
        from .panel import browser_tests

        await browser_tests(hass, entry, base, access, refresh.token, args.output, args.engine)
    if args.storage:
        from .storage import verify_storage

        await verify_storage(hass, entry, folder)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("chromium", "firefox", "webkit"))
    parser.add_argument("--corrupt", action="store_true")
    parser.add_argument("--storage", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("test-results"))
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="annual-events-synthetic-") as dirname:
        folder = Path(dirname) / ".storage"
        seed(folder, args.corrupt)
        hass = HomeAssistant(dirname)
        loader.async_setup(hass)
        hass.config.skip_pip = True
        hass.config.skip_pip_packages = []
        conf = {
            "homeassistant": {
                "name": "Annual Events Lab",
                "time_zone": "UTC",
                "latitude": 53.3,
                "longitude": -6.2,
                "elevation": 11,
                "unit_system": "metric",
                "country": "IE",
            },
            "http": {"server_host": ["127.0.0.1"], "server_port": port},
            "frontend": {},
            "config": {},
            "llm": {},
            "recorder": {},
            "automation": [
                {
                    "alias": "Annual test observer",
                    "triggers": [{"trigger": "event", "event_type": EVENT_OCCURRENCE}],
                    "actions": [
                        {
                            "event": "ae_test_received",
                            "event_data": {"name": "{{ trigger.event.data.name }}"},
                        }
                    ],
                }
            ],
        }
        try:
            assert await bootstrap.async_from_config_dict(conf, hass)
            assert hass.config.api.host == "127.0.0.1" and hass.config.api.port == port
            await exercise(hass, base, folder, args)
        finally:
            await hass.async_stop(force=True)
    _LOGGER.warning("Passed live checks with %s", args.engine or "Core only")


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(main())
