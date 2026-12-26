"""Read-only, explicitly shared Annual Events tools for Assist."""

from __future__ import annotations

from abc import abstractmethod
from datetime import timedelta
from typing import Any

import voluptuous as vol
from homeassistant.components import llm as llm_component
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
from homeassistant.helpers.llm import LLMContext, ToolInput

from .const import DOMAIN, MAX_BETWEEN_DAYS, MAX_SEARCH_LIMIT
from .helpers import event_page, get_manager, get_policy, local_today, occurrence_page, parse_date

_LIMIT = vol.All(int, vol.Range(min=1, max=MAX_SEARCH_LIMIT))
_ANNOTATIONS = getattr(llm, "ToolAnnotations", None)
_TOOL_RESULT = getattr(llm, "ToolResult", None)


class AnnualEventsTool(llm.Tool):
    """Apply schema defaults even when the calling API passes raw arguments."""

    integration = DOMAIN
    if _ANNOTATIONS is not None:
        annotations = _ANNOTATIONS(
            read_only=True, destructive=False, idempotent=True, open_world=False
        )

    async def async_call(
        self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext
    ) -> Any:
        try:
            args = self.parameters(tool_input.tool_args)
            for field in ("limit", "days"):
                if isinstance(args.get(field), bool):
                    raise vol.Invalid(f"{field} must be a whole number")
        except vol.Invalid as err:
            raise HomeAssistantError(f"Invalid annual event arguments: {err}") from err
        result = self.query(hass, args)
        # Core 2026.8 and .9 expect a dictionary. Newer Core returns ToolResult.
        return _TOOL_RESULT(data=result) if _TOOL_RESULT else result

    @abstractmethod
    def query(self, hass: HomeAssistant, args: dict[str, Any]) -> dict[str, Any]:
        """Run a bounded read with validated arguments."""


class SearchAnnualEventsTool(AnnualEventsTool):
    """Find shared records by name, alias or category."""

    name = "annual_events__search_annual_events"
    description = "Search annual events shared with Assist by name, alias or category. Returns next dates, days remaining and occurrence numbers when known."
    parameters = vol.Schema(
        {
            vol.Required("query"): str,
            vol.Optional("limit", default=10): _LIMIT,
        }
    )

    def query(self, hass: HomeAssistant, args: dict[str, Any]) -> dict[str, Any]:
        records = get_manager(hass).async_search_events(
            args["query"], limit=args["limit"] + 1, include_notes=False, assist_only=True
        )
        return event_page(hass, records, args["limit"])


class UpcomingAnnualEventsTool(AnnualEventsTool):
    """Find upcoming concrete occurrences."""

    name = "annual_events__get_upcoming_annual_events"
    description = (
        "Get shared annual events from today through an inclusive number of local calendar days."
    )
    parameters = vol.Schema(
        {
            vol.Optional("days", default=31): vol.All(int, vol.Range(min=0, max=MAX_BETWEEN_DAYS)),
            vol.Optional("important_only", default=False): bool,
            vol.Optional("category"): str,
            vol.Optional("limit", default=50): _LIMIT,
        }
    )

    def query(self, hass: HomeAssistant, args: dict[str, Any]) -> dict[str, Any]:
        today = local_today()
        records = get_manager(hass).async_get_upcoming(
            today,
            days=args["days"],
            policy=get_policy(hass),
            limit=args["limit"] + 1,
            important_only=args["important_only"],
            category=args.get("category"),
            assist_only=True,
        )
        return occurrence_page(records, today, args["limit"])


class BetweenAnnualEventsTool(AnnualEventsTool):
    """Find annual events within an inclusive date range."""

    name = "annual_events__get_annual_events_between"
    description = "Get shared annual events in an inclusive local date range, including ranges crossing New Year. Supply YYYY-MM-DD dates."
    parameters = vol.Schema(
        {
            vol.Required("start"): str,
            vol.Required("end"): str,
            vol.Optional("important_only", default=False): bool,
            vol.Optional("category"): str,
            vol.Optional("limit", default=100): _LIMIT,
        }
    )

    def query(self, hass: HomeAssistant, args: dict[str, Any]) -> dict[str, Any]:
        start, end = parse_date(args["start"], "start"), parse_date(args["end"], "end")
        if end < start or end - start > timedelta(days=MAX_BETWEEN_DAYS):
            raise HomeAssistantError(
                f"Range must be ordered and no longer than {MAX_BETWEEN_DAYS} days"
            )
        records = get_manager(hass).async_get_occurrences_between(
            start,
            end,
            policy=get_policy(hass),
            limit=args["limit"] + 1,
            important_only=args["important_only"],
            category=args.get("category"),
            assist_only=True,
        )
        return occurrence_page(records, local_today(), args["limit"])


@callback
def async_get_tools(
    hass: HomeAssistant, llm_context: LLMContext, api_id: str
) -> llm_component.LLMTools | None:
    """Contribute only to Assist while the collection is loaded."""
    if api_id != llm.LLM_API_ASSIST:
        return None
    try:
        if not get_manager(hass).available:
            return None
    except HomeAssistantError:
        return None
    return llm_component.LLMTools(
        tools=[SearchAnnualEventsTool(), UpcomingAnnualEventsTool(), BetweenAnnualEventsTool()],
        prompt=(
            "Annual Events tools are read-only and cover only events explicitly shared with Assist. "
            "Never infer an age when occurrence_number is null. A missing result may be unshared."
        ),
    )
