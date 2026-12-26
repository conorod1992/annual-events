"""Authenticated WebSocket API for the Annual Events panel."""

# Home Assistant intentionally re-exports its documented WebSocket decorators,
# but does not include them in the module's static export list.
# mypy: disable-error-code="attr-defined,dict-item"

from __future__ import annotations

from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .calculations import normalize_text, occurrence_sort_key
from .const import (
    BUILT_IN_CATEGORIES,
    CONF_ADVANCE_NOTICE_DAYS,
    CONF_EMIT_DAY_OF,
    CONF_EXPIRED_REMINDERS,
    CONF_LEAP_DAY_POLICY,
    CONF_TRIGGER_TIME,
    CONF_UPCOMING_DAYS,
    DEFAULT_EMIT_DAY_OF,
    DEFAULT_EXPIRED_REMINDERS,
    DEFAULT_LEAP_DAY_POLICY,
    DEFAULT_TRIGGER_TIME,
    DEFAULT_UPCOMING_DAYS,
    MAX_BETWEEN_DAYS,
    MAX_BETWEEN_RESULTS,
    MAX_LIST_LIMIT,
    MAX_SEARCH_LIMIT,
    SIGNAL_STATUS,
    SIGNAL_UPDATED,
)
from .helpers import (
    event_page,
    event_summary,
    event_with_next,
    get_advance_notice_days,
    get_entry,
    get_manager,
    get_policy,
    local_today,
    occurrence_page,
    parse_date,
)
from .manager import RevisionConflictError
from .models import AnnualEvent, EventNotFoundError, EventValidationError, category_key
from .schema import CREATE_FIELDS, UPDATE_FIELDS, coerce_integer

_UPDATE_KEYS = {str(marker.schema) for marker in UPDATE_FIELDS}


def _send_domain_error(connection: ActiveConnection, msg_id: int, err: Exception) -> None:
    if isinstance(err, EventNotFoundError):
        connection.send_error(msg_id, "not_found", f"Unknown annual event ID: {err.args[0]}")
    elif isinstance(err, RevisionConflictError):
        connection.send_error(msg_id, "conflict", str(err))
    elif isinstance(err, (EventValidationError, HomeAssistantError)):
        connection.send_error(msg_id, "invalid_format", str(err))
    else:
        connection.send_error(msg_id, "operation_failed", "Annual Events operation failed")


def _is_admin(connection: ActiveConnection) -> bool:
    return bool(connection.user and connection.user.is_admin)


def _filtered(hass: HomeAssistant, msg: dict[str, Any], admin: bool) -> list[AnnualEvent]:
    if not admin and msg.get("enabled") is False:
        return []
    return get_manager(hass).async_search_events(
        msg.get("search", ""),
        limit=None,
        category=msg.get("category"),
        enabled=msg.get("enabled") if admin else True,
        important=msg.get("important"),
        expose_entity=msg.get("expose_entity"),
        include_notes=admin,
        include_aliases=admin,
    )


@websocket_api.websocket_command(
    {
        "type": "annual_events/list",
        vol.Optional("search"): str,
        vol.Optional("category"): str,
        vol.Optional("enabled"): bool,
        vol.Optional("important"): bool,
        vol.Optional("expose_entity"): bool,
        vol.Optional("sort", default="next_occurrence"): vol.In(
            ["name", "next_occurrence", "relevance"]
        ),
        vol.Optional("direction", default="asc"): vol.In(["asc", "desc"]),
        vol.Optional("offset", default=0): vol.All(coerce_integer, vol.Range(min=0)),
        vol.Optional("limit", default=100): vol.All(
            coerce_integer, vol.Range(min=1, max=MAX_LIST_LIMIT)
        ),
    }
)
@callback
def websocket_list(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    """Rank and paginate light records before serializing just the visible rows."""
    admin = _is_admin(connection)
    manager, today, policy = get_manager(hass), local_today(), get_policy(hass)
    records = _filtered(hass, msg, admin)
    if msg["sort"] == "next_occurrence":
        records.sort(key=lambda e: occurrence_sort_key(manager.next_for_event(e, today, policy)))
    elif msg["sort"] == "name" and msg.get("search"):
        records.sort(key=lambda e: (normalize_text(e.name), e.id))
    if msg["direction"] == "desc":
        records.reverse()
    offset, limit = msg["offset"], msg["limit"]
    connection.send_result(
        msg["id"],
        {
            "revision": manager.revision,
            "local_date": today.isoformat(),
            "events": [
                event_summary(manager, e, today, policy, editor=admin)
                for e in records[offset : offset + limit]
            ],
            "pagination": {
                "offset": offset,
                "limit": limit,
                "total": len(records),
                "has_more": offset + limit < len(records),
            },
        },
    )


@websocket_api.websocket_command({"type": "annual_events/get", vol.Required("event_id"): str})
@callback
def websocket_get(hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]) -> None:
    """Return full edit details only to administrators."""
    try:
        manager = get_manager(hass)
        event = manager.async_get_event(msg["event_id"])
        if _is_admin(connection):
            result = event_with_next(hass, event)
        elif event.enabled:
            result = event_summary(manager, event, local_today(), get_policy(hass))
        else:
            raise EventNotFoundError(event.id)
        connection.send_result(msg["id"], result)
    except EventNotFoundError as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command({"type": "annual_events/create", **CREATE_FIELDS})
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_create(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Create a record; administrators only."""
    try:
        data = {key: value for key, value in msg.items() if key not in {"id", "type"}}
        event = await get_manager(hass).async_create_event(data)
        connection.send_result(msg["id"], event_with_next(hass, event))
    except (EventValidationError, EventNotFoundError, RevisionConflictError) as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command(
    {
        "type": "annual_events/update",
        vol.Required("event_id"): str,
        vol.Optional("expected_updated_at"): str,
        **UPDATE_FIELDS,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_update(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Apply explicit fields to a record; administrators only."""
    try:
        changes = {key: value for key, value in msg.items() if key in _UPDATE_KEYS}
        event = await get_manager(hass).async_update_event(
            msg["event_id"], changes, expected_updated_at=msg.get("expected_updated_at")
        )
        connection.send_result(msg["id"], event_with_next(hass, event))
    except (EventValidationError, EventNotFoundError, RevisionConflictError) as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command(
    {
        "type": "annual_events/delete",
        vol.Required("event_id"): str,
        vol.Optional("expected_updated_at"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_delete(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete an exact event ID; administrators only."""
    try:
        deleted = await get_manager(hass).async_delete_event(
            msg["event_id"], expected_updated_at=msg.get("expected_updated_at")
        )
        connection.send_result(msg["id"], {"deleted": True, "event_id": deleted.id})
    except (EventNotFoundError, RevisionConflictError) as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command(
    {
        "type": "annual_events/search",
        vol.Required("query"): str,
        vol.Optional("category"): str,
        vol.Optional("enabled"): bool,
        vol.Optional("limit", default=25): vol.All(
            coerce_integer, vol.Range(min=1, max=MAX_SEARCH_LIMIT)
        ),
    }
)
@callback
def websocket_search(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Rank without inferring private fields from the membership of a search."""
    records = _filtered(hass, {**msg, "search": msg["query"]}, _is_admin(connection))
    connection.send_result(msg["id"], event_page(hass, records, msg["limit"]))


@websocket_api.websocket_command(
    {
        "type": "annual_events/upcoming",
        vol.Optional("days", default=30): vol.All(
            coerce_integer, vol.Range(min=0, max=MAX_BETWEEN_DAYS)
        ),
        vol.Optional("limit", default=100): vol.All(
            coerce_integer, vol.Range(min=1, max=MAX_SEARCH_LIMIT)
        ),
        vol.Optional("category"): str,
        vol.Optional("important_only", default=False): bool,
        vol.Optional("enabled_only", default=True): bool,
    }
)
@callback
def websocket_upcoming(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return concrete upcoming occurrences."""
    today = local_today()
    occurrences = get_manager(hass).async_get_upcoming(
        today,
        days=msg["days"],
        policy=get_policy(hass),
        limit=msg["limit"] + 1,
        category=msg.get("category"),
        important_only=msg["important_only"],
        enabled_only=msg["enabled_only"] or not _is_admin(connection),
    )
    connection.send_result(msg["id"], occurrence_page(occurrences, today, msg["limit"]))


@websocket_api.websocket_command(
    {
        "type": "annual_events/between",
        vol.Required("start"): str,
        vol.Required("end"): str,
        vol.Optional("limit", default=500): vol.All(
            coerce_integer, vol.Range(min=1, max=MAX_BETWEEN_RESULTS)
        ),
        vol.Optional("category"): str,
        vol.Optional("important_only", default=False): bool,
        vol.Optional("enabled_only", default=True): bool,
    }
)
@callback
def websocket_between(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return concrete occurrences in an inclusive local-date range."""
    try:
        start, end = parse_date(msg["start"], "start"), parse_date(msg["end"], "end")
        if end < start:
            raise EventValidationError("end date must not be before start date")
        if end - start > timedelta(days=MAX_BETWEEN_DAYS):
            raise EventValidationError(f"date range cannot exceed {MAX_BETWEEN_DAYS} days")
        occurrences = get_manager(hass).async_get_occurrences_between(
            start,
            end,
            policy=get_policy(hass),
            limit=msg["limit"] + 1,
            category=msg.get("category"),
            important_only=msg["important_only"],
            enabled_only=msg["enabled_only"] or not _is_admin(connection),
        )
        today = local_today()
        connection.send_result(
            msg["id"],
            occurrence_page(occurrences, today, msg["limit"]),
        )
    except (EventValidationError, HomeAssistantError) as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command({"type": "annual_events/settings"})
@callback
def websocket_settings(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Return only visible categories, effective defaults and actual capabilities."""
    entry, admin = get_entry(hass), _is_admin(connection)
    manager = entry.runtime_data
    categories = {category_key(label): label for label in BUILT_IN_CATEGORIES}
    count = 0
    for event in manager.async_list_events():
        if admin or event.enabled:
            count += 1
            if event.category:
                categories.setdefault(category_key(event.category), event.category)
    connection.send_result(
        msg["id"],
        {
            "revision": manager.revision,
            "categories": list(categories.values()),
            "event_count": count,
            "incomplete": manager.incomplete,
            "options": {
                CONF_TRIGGER_TIME: DEFAULT_TRIGGER_TIME,
                CONF_UPCOMING_DAYS: DEFAULT_UPCOMING_DAYS,
                CONF_EMIT_DAY_OF: DEFAULT_EMIT_DAY_OF,
                CONF_EXPIRED_REMINDERS: DEFAULT_EXPIRED_REMINDERS,
                CONF_LEAP_DAY_POLICY: DEFAULT_LEAP_DAY_POLICY,
                **entry.options,
                CONF_ADVANCE_NOTICE_DAYS: list(get_advance_notice_days(entry)),
            },
            "is_admin": admin,
            "reminders": manager.coordinator.status if admin and manager.coordinator else None,
            "capabilities": {
                "llm_read": "llm" in hass.config.components and manager.available,
                "llm_mutation": False,
            },
        },
    )


@websocket_api.websocket_command({"type": "annual_events/overview"})
@callback
def websocket_overview(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Today's volume never consumes slots reserved for the next eight items."""
    entry, today, policy = get_entry(hass), local_today(), get_policy(hass)
    manager = entry.runtime_data
    days = entry.options.get(CONF_UPCOMING_DAYS, DEFAULT_UPCOMING_DAYS)
    present = manager.async_get_occurrences_between(today, today, policy=policy)
    future = manager.async_get_occurrences_between(
        today + timedelta(days=1), today + timedelta(days=days), policy=policy
    )
    connection.send_result(
        msg["id"],
        {
            "revision": manager.revision,
            "local_date": today.isoformat(),
            "today": {**occurrence_page(present, today, 8), "total": len(present)},
            "upcoming": {**occurrence_page(future, today, 8), "total": len(future)},
        },
    )


@websocket_api.websocket_command({"type": "annual_events/subscribe"})
@callback
def websocket_subscribe(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send no event data over the invalidation channel, even after a role change."""

    @callback
    def changed() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {}))

    unsubscribe = async_dispatcher_connect(hass, SIGNAL_UPDATED, changed)
    stop_status = async_dispatcher_connect(hass, SIGNAL_STATUS, changed)

    @callback
    def stop() -> None:
        unsubscribe()
        stop_status()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])


@websocket_api.websocket_command({"type": "annual_events/export"})
@websocket_api.require_admin
@callback
def websocket_export(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Export all records with IDs, including administrator-only fields."""
    connection.send_result(msg["id"], get_manager(hass).export())


@websocket_api.websocket_command(
    {
        "type": "annual_events/import",
        vol.Required("data"): dict,
        vol.Optional("duplicates", default="skip"): vol.In(("skip", "replace")),
        vol.Optional("preview", default=True): bool,
        vol.Optional("revision"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_import(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Preview or merge a validated export, never delete missing rows."""
    try:
        result = await get_manager(hass).async_import(
            msg["data"],
            replace=msg["duplicates"] == "replace",
            preview=msg["preview"],
            revision=msg.get("revision"),
        )
        connection.send_result(msg["id"], result)
    except (EventValidationError, RevisionConflictError) as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command(
    {
        "type": "annual_events/bulk",
        vol.Required("event_ids"): [str],
        vol.Required("revision"): str,
        vol.Required("changes"): {
            vol.Optional(field): bool
            for field in ("enabled", "important", "share_with_assist", "expose_entity")
        },
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_bulk(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Update an explicit set of IDs from one reviewed revision."""
    try:
        count = await get_manager(hass).async_bulk_update(
            msg["event_ids"], msg["changes"], msg["revision"]
        )
        connection.send_result(msg["id"], {"updated": count})
    except (EventNotFoundError, EventValidationError, RevisionConflictError) as err:
        _send_domain_error(connection, msg["id"], err)


@websocket_api.websocket_command(
    {"type": "annual_events/erase", vol.Required("confirm"): "ERASE", vol.Required("revision"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def websocket_erase(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Require a separate typed confirmation to erase local event data and history."""
    try:
        cleared = await get_manager(hass).async_erase(msg["revision"])
        connection.send_result(msg["id"], {"erased": True, "history_cleared": cleared})
    except RevisionConflictError as err:
        _send_domain_error(connection, msg["id"], err)


def async_register_websocket_commands(hass: HomeAssistant) -> None:
    """Register all integration-specific commands."""
    for command in (
        websocket_list,
        websocket_get,
        websocket_create,
        websocket_update,
        websocket_delete,
        websocket_search,
        websocket_upcoming,
        websocket_between,
        websocket_settings,
        websocket_overview,
        websocket_subscribe,
        websocket_export,
        websocket_import,
        websocket_bulk,
        websocket_erase,
    ):
        websocket_api.async_register_command(hass, command)
