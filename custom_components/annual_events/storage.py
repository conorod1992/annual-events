"""Verified, atomic Home Assistant storage for the collection and reminder history."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any, cast

from homeassistant.core import CoreState, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import COLLECTION_KEY, DELIVERY_STORAGE_KEY, STORAGE_KEY, STORAGE_VERSION


class StorageWriteError(HomeAssistantError):
    """The target snapshot could not be verified."""


def private_store(hass: HomeAssistant, key: str, version: int = 1) -> Store[dict[str, Any]]:
    """Only immutable snapshots are passed to the worker thread."""
    return Store[dict[str, Any]](
        hass, version, key, private=True, atomic_writes=True, serialize_in_event_loop=False
    )


def _has_storage_evidence(path: str) -> bool:
    """Store can quarantine an unreadable file and return the first-use sentinel."""
    file = Path(path)
    return file.exists() or any(file.parent.glob(f"{file.name}.corrupt.*"))


async def async_load_checked(
    hass: HomeAssistant, store: Store[dict[str, Any]]
) -> dict[str, Any] | None:
    data = await store.async_load()
    if data is None and await hass.async_add_executor_job(_has_storage_evidence, store.path):
        raise HomeAssistantError("Stored data is unreadable. Restore a backup before continuing.")
    return data


async def async_save_verified(
    hass: HomeAssistant, store: Store[dict[str, Any]], data: dict[str, Any]
) -> None:
    """Confirm a new snapshot via a separate reader.

    Store can log WriteError or SerializationError and return normally. In addition
    to atomic replacement we need a positive acknowledgement before publishing
    a change or firing a reminder. Never read a pending in-memory write back.
    """
    if hass.state in (CoreState.stopping, CoreState.final_write, CoreState.stopped):
        raise StorageWriteError("Home Assistant is stopping. Retry after startup.")

    async def write_and_check() -> None:
        await store.async_save(data)
        reader = Store[dict[str, Any]](
            hass, store.version, store.key, minor_version=store.minor_version, read_only=True
        )
        try:
            actual = await reader.async_load()
        except Exception as err:
            raise StorageWriteError(
                "Annual Events could not read back the save. Reload and check before retrying."
            ) from err
        if actual != data:
            raise StorageWriteError(
                "Annual Events could not verify the saved data. Check storage and reload before retrying."
            )

    # Once the executor write has been issued it may complete even if the caller
    # disconnects. Keep the writer lock until its outcome is known.
    job = hass.async_create_task(write_and_check(), "annual_events_verified_save")
    while not job.done():
        try:
            await asyncio.shield(job)
        except asyncio.CancelledError:
            # A second cancellation (e.g. disconnect followed by reload) must
            # not propagate through an unshielded await to the executor task.
            continue
    job.result()


class AnnualEventsStorage:
    """Persist one versioned collection and retain its identity across re-adds."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store = private_store(hass, STORAGE_KEY, STORAGE_VERSION)
        self._identity = private_store(hass, COLLECTION_KEY)
        self._owner: str | None = None
        self._new = False

    async def async_load(self) -> list[dict[str, Any]]:
        """Never replace a missing established collection with an empty file."""
        self._new = False
        identity = await async_load_checked(self._hass, self._identity)
        if self._owner and identity is None:
            raise ValueError("The collection identity is missing")
        if identity is not None:
            owner = identity.get("delivery_owner") if isinstance(identity, dict) else None
            if not isinstance(owner, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", owner):
                raise ValueError("Invalid collection identity")
            if not isinstance(identity.get("history_ready", False), bool):
                raise ValueError("Invalid collection history marker")
            self._owner = owner
        data = await async_load_checked(self._hass, self._store)
        if data is None:
            if self._owner is not None:
                raise ValueError("Established Annual Events collection is missing")
            self._new = True
            return []
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("events"), list)
            or not isinstance(data.get("schema_version", STORAGE_VERSION), int)
            or isinstance(data.get("schema_version"), bool)
            or data.get("schema_version", STORAGE_VERSION) != STORAGE_VERSION
        ):
            raise ValueError("Annual Events storage has an invalid top-level structure")
        return cast(list[dict[str, Any]], data["events"])

    async def async_initialize(self, entry_id: str) -> str:
        """Adopt the legacy entry's existing ledger without copying any reminders."""
        if self._owner is None:
            if self._new:
                # The previous release could write a daily checkpoint before
                # anyone created their first event. A real delivery or pending
                # item, however, requires an earlier collection.
                ledger = await async_load_checked(
                    self._hass, private_store(self._hass, f"{DELIVERY_STORAGE_KEY}.{entry_id}")
                )
                if ledger is not None and (
                    not isinstance(ledger, dict)
                    or ledger.get("deliveries") != {}
                    or ledger.get("pending", {}) != {}
                ):
                    raise ValueError("Legacy Annual Events collection is missing")
                await self.async_save([])
                self._new = False
            await async_save_verified(self._hass, self._identity, {"delivery_owner": entry_id})
            self._owner = entry_id
        return self._owner

    async def async_save(self, records: list[dict[str, Any]]) -> None:
        await async_save_verified(
            self._hass,
            self._store,
            {
                "schema_version": STORAGE_VERSION,
                "events": sorted(records, key=lambda row: row["id"]),
            },
        )
