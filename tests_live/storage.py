"""Failure injection limited to a temporary real Home Assistant home."""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.file import WriteError
from homeassistant.util.json import SerializationError

from custom_components.annual_events.const import DELIVERY_STORAGE_KEY, DOMAIN, STORAGE_KEY


async def verify_storage(hass, entry, folder):
    assert folder.parent.name.startswith("annual-events-synthetic-")
    assert folder.name == ".storage" and folder.parent == Path(hass.config.config_dir)
    file = folder / STORAGE_KEY

    def names():
        return {r["name"] for r in json.loads(file.read_text(encoding="utf-8"))["data"]["events"]}

    async def create(name):
        response = await hass.services.async_call(
            DOMAIN,
            "create_event",
            {"name": name, "month": 4, "day": 7, "proactive_mode": "off"},
            blocking=True,
            return_response=True,
        )
        return response["event"]["name"]

    async def reload_entry():
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()

    original = await hass.async_add_executor_job(file.read_bytes)
    for failure in (WriteError, SerializationError):

        async def fail(*args, reason=failure, **kwargs):
            raise reason("synthetic write error")

        with patch.object(entry.runtime_data._storage._store, "_async_write_data", fail):
            try:
                await create("Unwritten")
            except HomeAssistantError:
                pass
            else:
                raise AssertionError("A failed write was acknowledged")
        assert original == await hass.async_add_executor_job(file.read_bytes)
        assert "Unwritten" not in {r.name for r in entry.runtime_data.async_list_events()}
        await reload_entry()
        assert "Unwritten" not in await hass.async_add_executor_job(names)

    manager = entry.runtime_data
    store = manager._storage._store
    real_write = store._async_write_data
    initial_inode = (await hass.async_add_executor_job(file.stat)).st_ino
    started, release, draining = asyncio.Event(), asyncio.Event(), asyncio.Event()
    real_drain = manager.async_drain

    async def pause(*args, **kwargs):
        started.set()
        await release.wait()
        await real_write(*args, **kwargs)

    async def drain():
        draining.set()
        await real_drain()

    with (
        patch.object(store, "_async_write_data", pause),
        patch.object(manager, "async_drain", drain),
    ):
        first = asyncio.create_task(create("First"))
        try:
            await asyncio.wait_for(started.wait(), 5)
            reload_task = asyncio.create_task(reload_entry())
            await asyncio.wait_for(draining.wait(), 5)
            assert not reload_task.done()
            assert "First" not in {e.name for e in manager.async_list_events()}
            assert "First" not in await hass.async_add_executor_job(names)
        finally:
            release.set()
        assert await first == "First"
        await reload_task
    after_first = await hass.async_add_executor_job(file.stat)
    assert after_first.st_ino != initial_inode
    assert after_first.st_mode & 0o077 == 0
    assert await create("Second") == "Second"
    await reload_entry()
    assert (
        {"First", "Second"}
        <= await hass.async_add_executor_job(names)
        == {r.name for r in entry.runtime_data.async_list_events()}
    )
    key = folder / f"{DELIVERY_STORAGE_KEY}.{entry.entry_id}"
    assert await hass.async_add_executor_job(key.exists)
    # Simulate a missing ledger and a later restore while the entry is unloaded.
    backup = key.with_suffix(".test-backup")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_add_executor_job(key.rename, backup)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.runtime_data.coordinator.status["retry_pending"]
    assert not await hass.async_add_executor_job(key.exists)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_add_executor_job(backup.rename, key)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert not entry.runtime_data.coordinator.status["retry_pending"]
