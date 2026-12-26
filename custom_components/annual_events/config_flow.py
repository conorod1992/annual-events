"""UI configuration flow for Annual Events."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .calculations import LeapDayPolicy
from .const import (
    CONF_ADVANCE_NOTICE_DAYS,
    CONF_EMIT_DAY_OF,
    CONF_EXPIRED_REMINDERS,
    CONF_LEAP_DAY_POLICY,
    CONF_SHOW_PANEL,
    CONF_TRIGGER_TIME,
    CONF_UPCOMING_DAYS,
    DEFAULT_ADVANCE_NOTICE_DAYS,
    DEFAULT_EMIT_DAY_OF,
    DEFAULT_EXPIRED_REMINDERS,
    DEFAULT_LEAP_DAY_POLICY,
    DEFAULT_SHOW_PANEL,
    DEFAULT_TRIGGER_TIME,
    DEFAULT_UPCOMING_DAYS,
    DOMAIN,
    EXPIRED_REMINDERS,
    NAME,
)
from .helpers import normalize_advance_notice_days


class AnnualEventsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Create the single collection-level entry."""

    VERSION = 1
    MINOR_VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Create a credential-free entry after explicit confirmation."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(title=NAME, data={})
        return self.async_show_form(step_id="user", data_schema=vol.Schema({}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> AnnualEventsOptionsFlow:
        """Return the options flow."""
        return AnnualEventsOptionsFlow()


class AnnualEventsOptionsFlow(config_entries.OptionsFlow):
    """Configure collection-wide recurrence and UI behaviour."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Manage integration options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            # The frontend can serialize int + Range, unlike a custom validator.
            # bool is an int subclass, so reject it explicitly as well.
            if isinstance(user_input[CONF_UPCOMING_DAYS], bool):
                errors[CONF_UPCOMING_DAYS] = "invalid_upcoming_days"
            try:
                days = normalize_advance_notice_days(user_input.get(CONF_ADVANCE_NOTICE_DAYS))
            except ValueError:
                errors[CONF_ADVANCE_NOTICE_DAYS] = "invalid_advance_notice_days"
            if not errors:
                return self.async_create_entry(
                    title="", data={**user_input, CONF_ADVANCE_NOTICE_DAYS: list(days)}
                )

        options = {**self.config_entry.options, **(user_input or {})}
        raw_advance = options.get(CONF_ADVANCE_NOTICE_DAYS, DEFAULT_ADVANCE_NOTICE_DAYS)
        if isinstance(raw_advance, list):
            advance_default = ", ".join(str(value) for value in raw_advance)
        else:
            advance_default = str(raw_advance) if raw_advance is not None else ""

        return self.async_show_form(
            step_id="init",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_LEAP_DAY_POLICY,
                        default=options.get(CONF_LEAP_DAY_POLICY, DEFAULT_LEAP_DAY_POLICY),
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[policy.value for policy in LeapDayPolicy],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                            translation_key="leap_day_policy",
                        )
                    ),
                    vol.Required(
                        CONF_UPCOMING_DAYS,
                        default=options.get(CONF_UPCOMING_DAYS, DEFAULT_UPCOMING_DAYS),
                    ): vol.All(int, vol.Range(min=1, max=3660)),
                    vol.Required(
                        CONF_SHOW_PANEL,
                        default=options.get(CONF_SHOW_PANEL, DEFAULT_SHOW_PANEL),
                    ): bool,
                    vol.Required(
                        CONF_ADVANCE_NOTICE_DAYS,
                        default=advance_default,
                    ): selector.TextSelector(),
                    vol.Required(
                        CONF_TRIGGER_TIME,
                        default=options.get(CONF_TRIGGER_TIME, DEFAULT_TRIGGER_TIME),
                    ): selector.TimeSelector(),
                    vol.Required(
                        CONF_EMIT_DAY_OF,
                        default=options.get(CONF_EMIT_DAY_OF, DEFAULT_EMIT_DAY_OF),
                    ): selector.BooleanSelector(),
                    vol.Required(
                        CONF_EXPIRED_REMINDERS,
                        default=options.get(CONF_EXPIRED_REMINDERS, DEFAULT_EXPIRED_REMINDERS),
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=list(EXPIRED_REMINDERS),
                            mode=selector.SelectSelectorMode.DROPDOWN,
                            translation_key="expired_reminders",
                        )
                    ),
                }
            ),
        )
