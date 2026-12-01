"""Config flow for Presence Simulator."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry, OptionsFlowWithReload
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector, entity_registry as er
from .schedule import WINDOWS, MODES, get_windows

from .const import (
    ACTIVITY_WINDOW_MODE_FIXED,
    ACTIVITY_WINDOW_MODE_SUN,
    CONF_ACTIVITY_WINDOW_MODE,
    CONF_FIXED_END_TIME,
    CONF_FIXED_START_TIME,
    CONF_FIXED_WEEKDAYS,
    CONF_LIGHTS,
    CONF_MAX_INITIAL_DELAY_MINUTES,
    CONF_MAX_OFF_MINUTES,
    CONF_MAX_ON_MINUTES,
    CONF_MAX_SIMULTANEOUS,
    CONF_MIN_INITIAL_DELAY_MINUTES,
    CONF_MIN_OFF_MINUTES,
    CONF_MIN_ON_MINUTES,
    CONF_SUN_END_EVENT,
    CONF_SUN_END_OFFSET_MINUTES,
    CONF_SUN_START_EVENT,
    CONF_SUN_START_OFFSET_MINUTES,
    DEFAULT_ACTIVITY_WINDOW_MODE,
    DEFAULT_FIXED_END_TIME,
    DEFAULT_FIXED_START_TIME,
    DEFAULT_FIXED_WEEKDAYS,
    DEFAULT_MAX_INITIAL_DELAY_MINUTES,
    DEFAULT_MAX_OFF_MINUTES,
    DEFAULT_MAX_ON_MINUTES,
    DEFAULT_MAX_SIMULTANEOUS,
    DEFAULT_MIN_INITIAL_DELAY_MINUTES,
    DEFAULT_MIN_OFF_MINUTES,
    DEFAULT_MIN_ON_MINUTES,
    DEFAULT_SUN_END_EVENT,
    DEFAULT_SUN_END_OFFSET_MINUTES,
    DEFAULT_SUN_START_EVENT,
    DEFAULT_SUN_START_OFFSET_MINUTES,
    DOMAIN,
    SUN_EVENT_SUNRISE,
    SUN_EVENT_SUNSET,
)


class PresenceSimulatorConfigFlow(
    config_entries.ConfigFlow,
    domain=DOMAIN,
):
    """Handle a config flow for Presence Simulator."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        """Handle initial setup."""

        errors = {}
        if user_input is not None and not user_input[CONF_LIGHTS]:
            errors["base"] = "no_devices_selected"
        if user_input is not None and not errors:
            await self.async_set_unique_id("presence_simulator")
            self._abort_if_unique_id_configured()

            return self.async_create_entry(
                title=user_input[CONF_NAME],
                data=user_input,
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_NAME,
                    default="Presence Simulator",
                ): selector.TextSelector(),
                vol.Required(CONF_LIGHTS): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=["light", "switch"],
                        multiple=True,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: ConfigEntry,
    ) -> PresenceSimulatorOptionsFlow:
        """Create the options flow."""
        return PresenceSimulatorOptionsFlow()


class PresenceSimulatorOptionsFlow(OptionsFlowWithReload):
    """Handle Presence Simulator options."""

    def __init__(self) -> None:
        """Initialize the options flow."""

        self._pending_options: dict[str, Any] = {}

    def _current_value(self, key: str, default: Any) -> Any:
        """Return pending, saved, or default value."""

        if key in self._pending_options:
            return self._pending_options[key]

        return self.config_entry.options.get(key, default)

    async def async_step_init(self, user_input=None) -> FlowResult:
        """Choose the number of daily activity windows."""
        if user_input is not None:
            self._count = int(user_input["window_count"])
            self._old_windows = get_windows(self.config_entry.options)
            self._windows = []
            return await self.async_step_window()
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required("window_count", default=len(get_windows(self.config_entry.options))):
                selector.NumberSelector(selector.NumberSelectorConfig(min=1, max=10, step=1,
                    mode=selector.NumberSelectorMode.BOX))
        }))

    async def async_step_window(self, user_input=None) -> FlowResult:
        """Choose independent boundary types and weekdays."""
        index = len(self._windows)
        old = self._old_windows[index] if index < len(self._old_windows) else {
            "weekdays": DEFAULT_FIXED_WEEKDAYS,
            "start": {"mode": "fixed", "time": DEFAULT_FIXED_START_TIME},
            "end": {"mode": "fixed", "time": DEFAULT_FIXED_END_TIME},
        }
        self._old = old
        errors = {}
        if user_input is not None:
            if user_input["weekdays"]:
                self._window = {"weekdays": user_input["weekdays"],
                                "start": {"mode": user_input["start_mode"]},
                                "end": {"mode": user_input["end_mode"]}}
                return await self.async_step_start()
            errors["base"] = "no_weekdays_selected"
        mode_selector = selector.SelectSelector(selector.SelectSelectorConfig(
            options=MODES, translation_key="boundary_mode"))
        return self.async_show_form(step_id="window", errors=errors,
            description_placeholders={"index": str(index + 1), "count": str(self._count)},
            data_schema=vol.Schema({
                vol.Required("start_mode", default=old["start"]["mode"]): mode_selector,
                vol.Required("end_mode", default=old["end"]["mode"]): mode_selector,
                vol.Required("weekdays", default=old["weekdays"]):
                    selector.SelectSelector(selector.SelectSelectorConfig(
                        options=DEFAULT_FIXED_WEEKDAYS, multiple=True,
                        translation_key="weekdays")),
            }))

    async def _boundary_step(self, side, user_input):
        spec = self._window[side]
        old = self._old[side]
        if user_input is not None:
            spec.update(user_input)
            if side == "start":
                return await self.async_step_end()
            self._windows.append(self._window)
            if len(self._windows) < self._count:
                return await self.async_step_window()
            self._pending_options[WINDOWS] = self._windows
            return await self.async_step_activity()
        fields = {}
        if spec["mode"] in ("sunrise", "sunset"):
            fields[vol.Required("offset", default=old.get("offset", 0))] = (
                selector.NumberSelector(selector.NumberSelectorConfig(
                    min=-360, max=360, step=1, mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="min")))
        else:
            fields[vol.Required("time", default=old.get("time",
                DEFAULT_FIXED_START_TIME if side == "start" else DEFAULT_FIXED_END_TIME))] = selector.TimeSelector()
            if spec["mode"] == "random":
                fields[vol.Required("latest", default=old.get("latest",
                    "20:00:00" if side == "start" else "09:00:00"))] = selector.TimeSelector()
        return self.async_show_form(step_id=side, data_schema=vol.Schema(fields),
            description_placeholders={"index": str(len(self._windows) + 1)})

    async def async_step_start(self, user_input=None) -> FlowResult:
        return await self._boundary_step("start", user_input)

    async def async_step_end(self, user_input=None) -> FlowResult:
        return await self._boundary_step("end", user_input)

    async def async_step_activity(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> FlowResult:
        """Configure lights and activity timings."""

        errors: dict[str, str] = {}

        if user_input is not None:
            if not user_input[CONF_LIGHTS]:
                errors["base"] = "no_devices_selected"
            if (
                user_input[CONF_MIN_INITIAL_DELAY_MINUTES]
                > user_input[CONF_MAX_INITIAL_DELAY_MINUTES]
            ):
                errors["base"] = "min_initial_delay_greater_than_max"

            if (
                user_input[CONF_MIN_ON_MINUTES]
                > user_input[CONF_MAX_ON_MINUTES]
            ):
                errors["base"] = "min_on_greater_than_max"

            if (
                user_input[CONF_MIN_OFF_MINUTES]
                > user_input[CONF_MAX_OFF_MINUTES]
            ):
                errors["base"] = "min_off_greater_than_max"

            if not errors:
                self._pending_options.update(user_input)

                return self.async_create_entry(
                    title="",
                    data={**self.config_entry.options, **self._pending_options},
                )

        original_lights = self.config_entry.data.get(CONF_LIGHTS, [])
        own_switch = er.async_get(self.hass).async_get_entity_id(
            "switch", DOMAIN, f"{self.config_entry.entry_id}_simulation")
        excluded = [own_switch] if own_switch else []

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_LIGHTS,
                    default=self._current_value(
                        CONF_LIGHTS,
                        original_lights,
                    ),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain=["light", "switch"],
                        multiple=True,
                        exclude_entities=excluded,
                    )
                ),

                vol.Required(
                    CONF_MIN_INITIAL_DELAY_MINUTES,
                    default=self._current_value(
                        CONF_MIN_INITIAL_DELAY_MINUTES,
                        DEFAULT_MIN_INITIAL_DELAY_MINUTES,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=180,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),

                vol.Required(
                    CONF_MAX_INITIAL_DELAY_MINUTES,
                    default=self._current_value(
                        CONF_MAX_INITIAL_DELAY_MINUTES,
                        DEFAULT_MAX_INITIAL_DELAY_MINUTES,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=180,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),

                vol.Required(
                    CONF_MIN_ON_MINUTES,
                    default=self._current_value(
                        CONF_MIN_ON_MINUTES,
                        DEFAULT_MIN_ON_MINUTES,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=180,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),

                vol.Required(
                    CONF_MAX_ON_MINUTES,
                    default=self._current_value(
                        CONF_MAX_ON_MINUTES,
                        DEFAULT_MAX_ON_MINUTES,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=180,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),

                vol.Required(
                    CONF_MIN_OFF_MINUTES,
                    default=self._current_value(
                        CONF_MIN_OFF_MINUTES,
                        DEFAULT_MIN_OFF_MINUTES,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=360,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),

                vol.Required(
                    CONF_MAX_OFF_MINUTES,
                    default=self._current_value(
                        CONF_MAX_OFF_MINUTES,
                        DEFAULT_MAX_OFF_MINUTES,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=360,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),

                vol.Required(
                    CONF_MAX_SIMULTANEOUS,
                    default=self._current_value(
                        CONF_MAX_SIMULTANEOUS,
                        DEFAULT_MAX_SIMULTANEOUS,
                    ),
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=10,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="activity",
            data_schema=schema,
            errors=errors,
        )