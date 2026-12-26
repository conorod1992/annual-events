"""Portable event records. This format never imports delivery history or settings."""

from __future__ import annotations

from dataclasses import fields
from typing import Any

from .const import DOMAIN
from .models import AnnualEvent, EventValidationError

EXPORT_VERSION = 1
_RECORD_FIELDS = {field.name for field in fields(AnnualEvent)}
IMMUTABLE_FIELDS = {"id", "created_at", "updated_at"}


def export_events(records: list[AnnualEvent]) -> dict[str, Any]:
    """Return a versioned, round-trippable JSON object for administrator download."""
    review: list[int] = []
    for index, event in enumerate(records, 1):
        try:
            event.validate_new_values()
        except EventValidationError:
            # Older collections may contain values that cannot be created now.
            # Keep the original text and IDs intact and identify them for repair.
            review.append(index)
    return {
        "domain": DOMAIN,
        "version": EXPORT_VERSION,
        "events": [event.to_dict() for event in records],
        "review_before_import": review,
    }


def prepare_import(
    data: dict[str, Any], current: dict[str, AnnualEvent], *, replace: bool
) -> tuple[dict[str, AnnualEvent], dict[str, Any]]:
    """Validate the entire backup before considering a single write."""
    if (
        data.get("domain") != DOMAIN
        or not isinstance(data.get("version"), int)
        or isinstance(data.get("version"), bool)
        or data.get("version") != EXPORT_VERSION
        or not isinstance(data.get("events"), list)
    ):
        raise EventValidationError("Select an Annual Events version 1 JSON export.")
    candidate = current.copy()
    seen: set[str] = set()
    added = changed = skipped = shared = exposed = 0
    examples: list[dict[str, str]] = []
    for index, row in enumerate(data["events"], 1):
        try:
            if not isinstance(row, dict) or set(row) - _RECORD_FIELDS:
                raise EventValidationError("Expected an event with known fields.")
            record = AnnualEvent.from_dict(row)
            if record.id in seen:
                raise EventValidationError("Duplicate event ID in file.")
            seen.add(record.id)
            previous = current.get(record.id)
            if previous is not None:
                values = {k: v for k, v in record.to_dict().items() if k not in IMMUTABLE_FIELDS}
                original = previous.to_dict()
                if not replace or all(original[k] == v for k, v in values.items()):
                    skipped += 1
                    continue
                record = previous.updated(values)
                changed += 1
            else:
                record.validate_new_values()
                added += 1
            shared += record.share_with_assist and record.enabled
            exposed += record.expose_entity and record.enabled
            candidate[record.id] = record
            if len(examples) < 8:
                examples.append(
                    {
                        "id": record.id,
                        "name": record.name,
                        "action": "update" if previous else "add",
                    }
                )
        except EventValidationError as err:
            raise EventValidationError(f"Event {index}: {err}") from err
    return candidate, {
        "added": added,
        "updated": changed,
        "skipped": skipped,
        "shared": shared,
        "exposed": exposed,
        "examples": examples,
    }
