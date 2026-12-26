"""Regression tests for real HA storage, startup automation and config-entry lifecycle."""

import asyncio

import pytest
from homeassistant.core import CoreState, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util.file import WriteError
from homeassistant.util.json import SerializationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.annual_events.const import (
    COLLECTION_KEY,
    DELIVERY_STORAGE_KEY,
    DOMAIN,
    EVENT_OCCURRENCE,
    STORAGE_KEY,
)
from custom_components.annual_events.manager import AnnualEventsManager, RevisionConflictError
from custom_components.annual_events.models import AnnualEvent
from custom_components.annual_events.proactive import (
    DeliveryStorage,
    ProactiveEventCoordinator,
)
from custom_components.annual_events.storage import AnnualEventsStorage, StorageWriteError
from tests.conftest import MemoryStorage


def new_row(name="Audit date", day=10):
    return AnnualEvent.create({"name": name, "month": 8, "day": day})


def attach(hass):
    seen = []

    @callback
    def track(event):
        seen.append(event.data["name"])

    hass.bus.async_listen(EVENT_OCCURRENCE, track)
    return seen


async def test_swallowed_ledger_write_error_never_dispatches(
    hass, hass_storage, freezer, monkeypatch, caplog
):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    row = new_row()
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    manager = AnnualEventsManager(MemoryStorage([row.to_dict()]), lambda: None)
    await manager.async_load()
    entry.runtime_data = manager
    key = f"{DELIVERY_STORAGE_KEY}.{entry.entry_id}"
    hass_storage[key] = {
        "version": 1,
        "data": {"deliveries": {}, "last_reconciled_date": "2026-08-09"},
    }
    storage = DeliveryStorage(hass, entry.entry_id)
    seen = attach(hass)
    failures = []

    async def fail(*args):
        failures.append(True)
        raise WriteError("simulated delivery write failure")

    with monkeypatch.context() as patched:
        patched.setattr(storage._store, "_async_write_data", fail)
        first = ProactiveEventCoordinator(hass, entry, manager, storage)
        await first.async_start()
        await hass.async_block_till_done()
        first.async_stop()
    assert "simulated delivery write failure" in caplog.text
    assert failures
    assert not seen and not hass_storage[key]["data"]["deliveries"]
    assert hass_storage[key]["data"]["last_reconciled_date"] == "2026-08-09"
    assert first.status["retry_pending"]
    second = ProactiveEventCoordinator(hass, entry, manager)
    await second.async_start()
    await hass.async_block_till_done()
    second.async_stop()
    assert seen == ["Audit date"]


async def test_remove_readd(hass, hass_storage, freezer):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    row = new_row("Retained")
    hass_storage[STORAGE_KEY] = {"version": 1, "data": {"events": [row.to_dict()]}}
    seen = attach(hass)
    first = MockConfigEntry(domain=DOMAIN, data={}, options={})
    first.add_to_hass(hass)
    assert await hass.config_entries.async_setup(first.entry_id)
    await hass.async_block_till_done()
    assert seen == ["Retained"]
    await hass.config_entries.async_remove(first.entry_id)
    await hass.async_block_till_done()
    assert not hass.config_entries.async_entries(DOMAIN)
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    second = result["result"]
    records = second.runtime_data.async_list_events()
    assert seen == ["Retained"] and records[0].id == row.id
    assert sum(k.startswith(DELIVERY_STORAGE_KEY) for k in hass_storage) == 1


async def test_one_malformed_ledger_row(hass, hass_storage, freezer):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    row = new_row("Already handled")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    key = f"{DELIVERY_STORAGE_KEY}.{entry.entry_id}"
    hass_storage[STORAGE_KEY] = {"version": 1, "data": {"events": [row.to_dict()]}}
    correct = f"{row.id}|2026-08-10|today|-"
    older = f"{new_row(day=5).id}|2026-08-05|today|-"
    hass_storage[key] = {
        "version": 1,
        "data": {
            "deliveries": {correct: "2026-08-10", older: "2026-08-05", "malformed": "bad-date"},
            "last_reconciled_date": "2026-08-10",
        },
    }
    seen = attach(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert seen == [] and older in hass_storage[key]["data"]["deliveries"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, "invalid_history")


async def test_unloaded_entry_read(hass, hass_storage):
    row = new_row()
    hass_storage[STORAGE_KEY] = {"version": 1, "data": {"events": [row.to_dict()]}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.services.has_service(DOMAIN, "create_event")


async def test_reload_during_create(hass, hass_storage, monkeypatch, freezer):
    """Pause only the old store's write, then perform a normal HA entry reload."""
    freezer.move_to("2026-08-10 15:00:00+00:00")
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    old = entry.runtime_data
    store = old._storage._store
    write = store._async_write_data
    started, release = asyncio.Event(), asyncio.Event()

    async def pause(*args, **kwargs):
        started.set()
        await release.wait()
        return await write(*args, **kwargs)

    async def create(name):
        result = await hass.services.async_call(
            DOMAIN,
            "create_event",
            {"name": name, "month": 10, "day": 1},
            blocking=True,
            return_response=True,
        )
        return result["event"]["name"]

    monkeypatch.setattr(store, "_async_write_data", pause)
    draining = asyncio.Event()
    real_drain = old.async_drain

    async def track_drain():
        draining.set()
        await real_drain()

    monkeypatch.setattr(old, "async_drain", track_drain)
    first = asyncio.create_task(create("First"))
    try:
        await asyncio.wait_for(started.wait(), 5)
        reload_task = asyncio.create_task(hass.config_entries.async_reload(entry.entry_id))
        await asyncio.wait_for(draining.wait(), 5)
        assert not reload_task.done()
        assert old.async_list_events() == []
    finally:
        release.set()
    name = await first
    assert await asyncio.wait_for(reload_task, 10)
    assert entry.runtime_data is not old
    with pytest.raises(HomeAssistantError, match="reloading"):
        await old.async_create_event({"name": "Too late", "day": 1, "month": 1})
    await hass.async_block_till_done()
    second = await create("Second")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    latest = [e.name for e in entry.runtime_data.async_list_events()]
    assert (name, second, latest) == ("First", "Second", ["First", "Second"])


@pytest.mark.parametrize("with_pending", [True, False])
async def test_real_automation_startup(hass, hass_storage, freezer, with_pending):
    freezer.move_to("2026-08-10 18:00:00+00:00")  # 11:00 Pacific in HA fixture
    hass.set_state(CoreState.not_running)
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"trigger_time": "09:00:00"})
    entry.add_to_hass(hass)
    row = new_row()
    key = f"{DELIVERY_STORAGE_KEY}.{entry.entry_id}"
    hass_storage[STORAGE_KEY] = {"version": 1, "data": {"events": [row.to_dict()]}}
    hass_storage[key] = {
        "version": 1,
        "data": {"deliveries": {}, "last_reconciled_date": "2026-08-09"},
    }
    if with_pending:
        hass_storage[key]["data"]["pending"] = {
            f"{row.id}|2026-08-10|today|-": {
                "delivered_on": "2026-08-10",
                "payload": {
                    "event_id": row.id,
                    "name": row.name,
                    "occurrence_date": "2026-08-10",
                    "trigger": "today",
                    "days_until": 0,
                    "important": False,
                },
            }
        }
    bus, actions = [], []

    @callback
    def watch(ev):
        bus.append((ev.data["trigger"], str(hass.state)))

    @callback
    def receive(ev):
        actions.append(ev.data["name"])

    hass.bus.async_listen(EVENT_OCCURRENCE, watch)
    hass.bus.async_listen("ae_audit_received", receive)
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "alias": "Annual audit observer",
                    "triggers": [{"trigger": "event", "event_type": EVENT_OCCURRENCE}],
                    "actions": [
                        {
                            "event": "ae_audit_received",
                            "event_data": {"name": "{{ trigger.event.data.name }}"},
                        }
                    ],
                }
            ]
        },
    )
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert not bus and not actions
    assert hass_storage[key]["data"]["last_reconciled_date"] == "2026-08-09"
    await hass.async_start()
    await hass.async_block_till_done()
    assert actions == [row.name] and bus == [("today", str(CoreState.running))]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert actions == [row.name]
    assert not hass_storage[key]["data"]["pending"]


@pytest.mark.parametrize("operation", ["create", "update", "delete"])
@pytest.mark.parametrize("error", [WriteError, SerializationError])
async def test_disk_write_error(hass, hass_storage, monkeypatch, operation, error):
    storage = AnnualEventsStorage(hass)
    notified = []
    manager = AnnualEventsManager(storage, lambda: notified.append(True))
    await manager.async_load()
    original = await manager.async_create_event({"name": "Original", "month": 8, "day": 10})

    async def fail(*args):
        raise error("simulated storage failure")

    monkeypatch.setattr(storage._store, "_async_write_data", fail)
    with pytest.raises(StorageWriteError):
        if operation == "create":
            await manager.async_create_event({"name": "Changed", "month": 8, "day": 10})
        elif operation == "delete":
            await manager.async_delete_event(original.id)
        else:
            await manager.async_update_event(original.id, {"name": "Changed"})
    assert manager.async_get_event(original.id) == original
    assert notified == [True]
    reloaded = AnnualEventsManager(AnnualEventsStorage(hass), lambda: None)
    await reloaded.async_load()
    assert reloaded.async_list_events() == [original]
    assert manager.async_list_events() == [original]


async def test_cancelled_and_uncommitted_reads():
    started = asyncio.Event()
    release = asyncio.Event()

    class Paused(MemoryStorage):
        async def async_save(self, records):
            started.set()
            await release.wait()
            await super().async_save(records)

    store = Paused()
    manager = AnnualEventsManager(store, lambda: None)
    await manager.async_load()
    task = asyncio.create_task(
        manager.async_create_event({"name": "Unsaved", "month": 12, "day": 26})
    )
    await asyncio.wait_for(started.wait(), 5)
    during = len(manager.async_list_events())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    after = len(manager.async_list_events())
    disk = len(store.records)
    release.set()
    await manager.async_create_event({"name": "Second", "month": 5, "day": 1})
    assert (during, after, disk, len(store.records)) == (0, 0, 0, 1)


async def test_malformed_row_registry(hass, hass_storage):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    row = await entry.runtime_data.async_create_event(
        {"name": "Existing exposed", "month": 7, "day": 1, "expose_entity": True}
    )
    await hass.async_block_till_done()
    reg = er.async_get(hass)
    uid = f"event_{row.id}"
    entity_id = reg.async_get_entity_id("sensor", DOMAIN, uid)
    assert entity_id
    reg.async_update_entity(entity_id, name="User-customized label")
    await hass.async_block_till_done()
    hass_storage[STORAGE_KEY]["data"]["events"][0]["month"] = 13
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    diag = entry.runtime_data.diagnostics_counts()
    new_id = reg.async_get_entity_id("sensor", DOMAIN, uid)
    assert new_id == entity_id and diag["storage_mutations_blocked"]
    assert reg.async_get(new_id).name == "User-customized label"
    assert entry.runtime_data.coordinator is None
    assert ir.async_get(hass).async_get_issue(DOMAIN, "collection_integrity")


async def test_stale_revision_and_post_commit_error(freezer):
    def fail_notify():
        raise RuntimeError("observer failed")

    storage = MemoryStorage()
    manager = AnnualEventsManager(storage, fail_notify)
    await manager.async_load()
    original = await manager.async_create_event({"name": "A", "month": 1, "day": 3})
    edited = await manager.async_update_event(
        original.id, {"name": "B"}, expected_updated_at=original.updated_at
    )
    assert edited.updated_at != original.updated_at
    with pytest.raises(RevisionConflictError):
        await manager.async_update_event(
            original.id, {"name": "C"}, expected_updated_at=original.updated_at
        )
    with pytest.raises(RevisionConflictError):
        await manager.async_delete_event(original.id, expected_updated_at=original.updated_at)
    assert storage.records == [edited.to_dict()] and storage.save_count == 2


async def test_established_collection_disappeared(hass, hass_storage):
    storage = AnnualEventsStorage(hass)
    assert await storage.async_load() == []
    await storage.async_initialize("owner")
    del hass_storage[STORAGE_KEY]
    with pytest.raises(ValueError, match="missing"):
        await AnnualEventsStorage(hass).async_load()


@pytest.mark.parametrize("operation", ["create", "update", "delete"])
async def test_cancellation_after_io_starts_finishes_the_commit(
    hass, hass_storage, monkeypatch, operation
):
    storage = AnnualEventsStorage(hass)
    manager = AnnualEventsManager(storage, lambda: None)
    await manager.async_load()
    original = await manager.async_create_event({"name": "Original", "month": 1, "day": 1})
    write = storage._store._async_write_data
    started, release = asyncio.Event(), asyncio.Event()

    async def pause(*args, **kwargs):
        started.set()
        await release.wait()
        await write(*args, **kwargs)

    monkeypatch.setattr(storage._store, "_async_write_data", pause)
    if operation == "create":
        job = manager.async_create_event({"name": "New", "month": 1, "day": 2})
    elif operation == "update":
        job = manager.async_update_event(original.id, {"name": "Edited"})
    else:
        job = manager.async_delete_event(original.id)
    task = asyncio.create_task(job)
    try:
        await asyncio.wait_for(started.wait(), 5)
        for _ in range(2):
            task.cancel()
            await asyncio.sleep(0)
            assert not task.done()
        assert manager.async_list_events() == [original]
    finally:
        release.set()
    await task
    reloaded = AnnualEventsManager(AnnualEventsStorage(hass), lambda: None)
    await reloaded.async_load()
    assert manager.async_list_events() == reloaded.async_list_events()
    assert manager.async_list_events() != [original]


async def test_unload_before_started_never_dispatches(hass, hass_storage, freezer):
    freezer.move_to("2026-08-10 18:00:00+00:00")
    hass.set_state(CoreState.not_running)
    row = new_row()
    hass_storage[STORAGE_KEY] = {"version": 1, "data": {"events": [row.to_dict()]}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    seen = attach(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_start()
    await hass.async_block_till_done()
    assert not seen


@pytest.mark.parametrize(
    "envelope",
    [
        {"events": {}},
        {"events": [], "schema_version": 2},
        {"events": [], "schema_version": True},
        [],
        {"missing": True},
    ],
)
async def test_invalid_collection_envelope_is_not_overwritten(hass, hass_storage, envelope):
    hass_storage[STORAGE_KEY] = {"version": 1, "data": envelope}
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert hass_storage[STORAGE_KEY]["data"] == envelope
    assert ir.async_get(hass).async_get_issue(DOMAIN, "collection_integrity")


@pytest.mark.parametrize("kind", ["deliveries", "pending", "checkpoint"])
async def test_legacy_missing_collection_and_empty_first_use(hass, hass_storage, kind):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    key = f"{DELIVERY_STORAGE_KEY}.{entry.entry_id}"
    row = new_row()
    delivery_id = f"{row.id}|2026-08-10|today|-"
    legacy = {"deliveries": {}, "pending": {}, "last_reconciled_date": "2026-08-10"}
    if kind == "pending":
        legacy["pending"][delivery_id] = {"delivered_on": "2026-08-10", "payload": {}}
    elif kind == "deliveries":
        legacy["deliveries"][delivery_id] = "2026-08-10"
    hass_storage[key] = {"version": 1, "data": legacy}
    started = await hass.config_entries.async_setup(entry.entry_id)
    if kind == "checkpoint":
        assert started
        assert hass_storage[STORAGE_KEY]["data"]["events"] == []
        assert hass_storage[COLLECTION_KEY]["data"]["delivery_owner"] == entry.entry_id
    else:
        assert not started
        assert STORAGE_KEY not in hass_storage and COLLECTION_KEY not in hass_storage
        assert hass_storage[key]["data"] == legacy
        assert ir.async_get(hass).async_get_issue(DOMAIN, "collection_integrity")


async def test_readback_failure_after_replacement_requires_reload(hass, hass_storage, monkeypatch):
    """Simulate a successful write and losing the read-back acknowledgement."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = entry.runtime_data
    storage = manager._storage
    real_save = storage.async_save

    async def lost_response(records):
        await real_save(records)
        raise StorageWriteError("Lost acknowledgement")

    with monkeypatch.context() as patched:
        patched.setattr(storage, "async_save", lost_response)
        with pytest.raises(StorageWriteError):
            await manager.async_create_event({"name": "Safely written", "month": 12, "day": 30})
    assert manager.incomplete and not manager.async_list_events()
    assert manager.diagnostics_counts()["storage_mutations_blocked"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, "collection_integrity")
    with pytest.raises(HomeAssistantError, match="Reload"):
        await manager.async_create_event({"name": "Overwrite", "month": 1, "day": 1})
    assert [r["name"] for r in hass_storage[STORAGE_KEY]["data"]["events"]] == ["Safely written"]
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert [r.name for r in entry.runtime_data.async_list_events()] == ["Safely written"]
    assert not entry.runtime_data.incomplete
    assert not ir.async_get(hass).async_get_issue(DOMAIN, "collection_integrity")
