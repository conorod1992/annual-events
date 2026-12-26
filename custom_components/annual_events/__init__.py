"""Annual Events integration setup."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig  # type: ignore[attr-defined]
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_change

from .const import (
    CONF_SHOW_PANEL,
    DEFAULT_SHOW_PANEL,
    DOMAIN,
    PANEL_ELEMENT,
    PANEL_STATIC_URL,
    PANEL_URL,
    PLATFORMS,
    SIGNAL_STATUS,
    SIGNAL_UPDATED,
    VERSION,
)
from .helpers import local_today
from .manager import AnnualEventsManager
from .proactive import ProactiveEventCoordinator
from .services import async_register_services, async_unregister_services
from .storage import AnnualEventsStorage
from .websocket_api import async_register_websocket_commands

type AnnualEventsConfigEntry = ConfigEntry[AnnualEventsManager]

_DATA_FRONTEND_REGISTERED = f"{DOMAIN}_frontend_registered"
_DATA_WEBSOCKET_REGISTERED = f"{DOMAIN}_websocket_registered"


async def async_setup_entry(hass: HomeAssistant, entry: AnnualEventsConfigEntry) -> bool:
    """Set up Annual Events from a config entry."""
    storage = AnnualEventsStorage(hass)

    @callback
    def changed() -> None:
        if manager.incomplete:
            _storage_issue(hass)
        async_dispatcher_send(hass, SIGNAL_UPDATED)

    manager = AnnualEventsManager(storage, changed)
    try:
        await manager.async_load()
        owner = None if manager.incomplete else await storage.async_initialize(entry.entry_id)
    except Exception as err:
        _storage_issue(hass)
        raise ConfigEntryError(
            "Annual Events data could not be verified. Check storage and restore a backup before reloading."
        ) from err
    if manager.incomplete:
        _storage_issue(hass)
    else:
        ir.async_delete_issue(hass, DOMAIN, "collection_integrity")

    entry.runtime_data = manager
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    if owner is not None:
        coordinator = ProactiveEventCoordinator(hass, entry, manager, owner=owner)
        manager.coordinator = coordinator
        entry.async_on_unload(coordinator.async_stop)
        await coordinator.async_start()

    # A time zone change requires rescheduling both the local daily trigger and
    # the date rollover. An hourly boundary also covers nonexistent midnights.
    last_day = local_today()

    @callback
    def check_day(_now: datetime) -> None:
        nonlocal last_day
        today = local_today()
        if today != last_day:
            last_day = today
            async_dispatcher_send(hass, SIGNAL_UPDATED)

    @callback
    def core_updated(event: Event[dict[str, object]]) -> None:
        if "time_zone" in event.data:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(async_track_time_change(hass, check_day, minute=0, second=0))
    entry.async_on_unload(hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, core_updated))

    if not hass.data.get(_DATA_WEBSOCKET_REGISTERED):
        async_register_websocket_commands(hass)
        hass.data[_DATA_WEBSOCKET_REGISTERED] = True

    await async_register_services(hass)
    await _async_setup_frontend(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    async_dispatcher_send(hass, SIGNAL_STATUS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: AnnualEventsConfigEntry) -> bool:
    """Unload platforms before removing integration-owned shared registrations."""
    manager = entry.runtime_data
    await manager.async_drain()
    try:
        unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    except BaseException:
        manager.resume()
        raise
    if not unload_ok:
        manager.resume()
        return False
    if manager.coordinator:
        await manager.coordinator.async_shutdown()

    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    remaining = [
        item
        for item in hass.config_entries.async_entries(DOMAIN)
        if item.entry_id != entry.entry_id
    ]
    if not remaining:
        async_unregister_services(hass)
    return True


@callback
def _storage_issue(hass: HomeAssistant) -> None:
    ir.async_create_issue(
        hass,
        DOMAIN,
        "collection_integrity",
        is_fixable=False,
        severity=ir.IssueSeverity.ERROR,
        translation_key="collection_integrity",
    )


async def _async_options_updated(hass: HomeAssistant, entry: AnnualEventsConfigEntry) -> None:
    """Reload after integration-wide options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def _async_setup_frontend(hass: HomeAssistant, entry: AnnualEventsConfigEntry) -> None:
    """Serve and register the build-free management panel."""
    if not hass.data.get(_DATA_FRONTEND_REGISTERED):
        frontend_dir = Path(__file__).parent / "frontend"
        await hass.http.async_register_static_paths(
            [StaticPathConfig(PANEL_STATIC_URL, str(frontend_dir), False)]
        )
        hass.data[_DATA_FRONTEND_REGISTERED] = True

    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    if entry.options.get(CONF_SHOW_PANEL, DEFAULT_SHOW_PANEL):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL,
            webcomponent_name=PANEL_ELEMENT,
            sidebar_title="Annual Events",
            sidebar_icon="mdi:calendar-heart",
            module_url=f"{PANEL_STATIC_URL}/annual-events-panel.js?v={VERSION}",
            require_admin=False,
            config_panel_domain=DOMAIN,
        )
