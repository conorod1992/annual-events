"""Panel response cost with synthetic fixtures and no network or disk waits."""

import logging
from statistics import median, quantiles
from time import perf_counter
from unittest.mock import Mock

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events import websocket_api as api
from custom_components.annual_events.const import DOMAIN
from custom_components.annual_events.manager import AnnualEventsManager
from custom_components.annual_events.models import AnnualEvent
from tests.conftest import MemoryStorage, event_data

_LOGGER = logging.getLogger(__name__)


async def test_panel_cost(hass):
    """Report warm and initial list, search and in-memory update latencies."""
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    msg = {"id": 1, "sort": "next_occurrence", "direction": "asc", "limit": 10, "offset": 0}
    conn = Mock()
    conn.user.is_admin = True
    for size in (100, 500, 2000, 5000):
        rows = [
            AnnualEvent.create(
                event_data(
                    name=f"Birthday {i:04d}",
                    month=1 + i % 12,
                    day=1 + i % 27,
                    year=2000,
                    aliases=["Familiar"],
                    notes="Hello",
                )
            ).to_dict()
            for i in range(size)
        ]
        manager = AnnualEventsManager(MemoryStorage(rows), lambda: None)
        await manager.async_load()
        entry.runtime_data = manager
        for label in ("list", "search", "panel", "save"):
            elapsed = []
            for i in range(21):
                before = perf_counter()
                if label == "save":
                    await manager.async_update_event(rows[0]["id"], {"important": i % 2 == 0})
                else:
                    if label == "panel":
                        api.websocket_settings(hass, conn, msg)
                        api.websocket_overview(hass, conn, msg)
                    params = {**msg, "search": "Familiar"} if label == "search" else msg
                    api.websocket_list(hass, conn, params)
                elapsed.append((perf_counter() - before) * 1000)
                if label != "save":
                    assert len(conn.send_result.call_args[0][1]["events"]) == 10
            _LOGGER.info(
                "%5d %-7s first %.3f warm p50 %.3f p95 %.3f ms",
                size,
                label,
                elapsed[0],
                median(elapsed[1:]),
                quantiles(elapsed[1:], n=20, method="inclusive")[-1],
            )
