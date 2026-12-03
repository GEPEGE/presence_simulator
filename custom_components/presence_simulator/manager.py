"""Runtime manager for Presence Simulator."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .const import (
    CONF_LIGHTS, CONF_MAX_INITIAL_DELAY_MINUTES, CONF_MAX_OFF_MINUTES,
    CONF_MAX_ON_MINUTES, CONF_MAX_SIMULTANEOUS, CONF_MIN_INITIAL_DELAY_MINUTES,
    CONF_MIN_OFF_MINUTES, CONF_MIN_ON_MINUTES, DEFAULT_MAX_INITIAL_DELAY_MINUTES,
    DEFAULT_MAX_OFF_MINUTES, DEFAULT_MAX_ON_MINUTES, DEFAULT_MAX_SIMULTANEOUS,
    DEFAULT_MIN_INITIAL_DELAY_MINUTES, DEFAULT_MIN_OFF_MINUTES, DEFAULT_MIN_ON_MINUTES,
)
from .schedule import active_at, get_windows, window_details
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)



class PresenceSimulatorManager:
    """Manage runtime state for one Presence Simulator config entry."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the manager."""

        self.hass = hass
        self.entry = entry
        self.is_running = False

        self.light_entity_ids: list[str] = self.entry.options.get(
            CONF_LIGHTS,
            self.entry.data[CONF_LIGHTS],
        )

        registry = er.async_get(hass)
        own_switch = registry.async_get_entity_id("switch", "presence_simulator", f"{entry.entry_id}_simulation")
        self.light_entity_ids = list(dict.fromkeys(
            entity_id for entity_id in self.light_entity_ids
            if entity_id != own_switch and entity_id.split(".", 1)[0] in ("light", "switch")
        ))
        self._windows = get_windows(entry.options)
        self._window_lock = asyncio.Lock()
        self._window_listeners: list[Callable[[], None]] = []
        self._state_listeners: list[Callable[[], None]] = []

        self._light_tasks: dict[str, asyncio.Task] = {}
        self._simulated_lights_on: set[str] = set()
        self._simultaneous_limit: asyncio.Semaphore | None = None

    @callback
    def async_add_state_listener(
        self,
        listener: Callable[[], None],
    ) -> Callable[[], None]:
        """Subscribe to simulator state changes."""

        self._state_listeners.append(listener)

        @callback
        def remove_listener() -> None:
            if listener in self._state_listeners:
                self._state_listeners.remove(listener)

        return remove_listener

    @callback
    def _notify_state_listeners(self) -> None:
        """Notify entities that manager state changed."""

        for listener in list(self._state_listeners):
            listener()

    def _get_window_mode(self) -> str:
        """Return the window mode for existing diagnostic consumers."""
        return "multiple" if len(self._windows) > 1 else "independent"

    def is_activity_window_active(self) -> bool:
        """Return whether any configured window is active."""
        return active_at(self.hass, self.entry.entry_id, self._windows, dt_util.utcnow())

    def get_window_details(self) -> dict:
        """Expose calculated schedule boundaries for the status sensor."""
        return window_details(self.hass, self.entry.entry_id, self._windows, dt_util.utcnow())

    def _get_initial_delay_options(self) -> tuple[int, int]:
        """Return initial delay range in seconds."""

        options = self.entry.options

        return (
            int(
                options.get(
                    CONF_MIN_INITIAL_DELAY_MINUTES,
                    DEFAULT_MIN_INITIAL_DELAY_MINUTES,
                )
            )
            * 60,
            int(
                options.get(
                    CONF_MAX_INITIAL_DELAY_MINUTES,
                    DEFAULT_MAX_INITIAL_DELAY_MINUTES,
                )
            )
            * 60,
        )

    def _get_timing_options(self) -> tuple[int, int, int, int]:
        """Return ON and OFF timing ranges in seconds."""

        options = self.entry.options

        return (
            int(options.get(CONF_MIN_ON_MINUTES, DEFAULT_MIN_ON_MINUTES)) * 60,
            int(options.get(CONF_MAX_ON_MINUTES, DEFAULT_MAX_ON_MINUTES)) * 60,
            int(options.get(CONF_MIN_OFF_MINUTES, DEFAULT_MIN_OFF_MINUTES)) * 60,
            int(options.get(CONF_MAX_OFF_MINUTES, DEFAULT_MAX_OFF_MINUTES)) * 60,
        )

    def _get_max_simultaneous(self) -> int:
        """Return maximum number of lights allowed ON simultaneously."""

        configured = int(
            self.entry.options.get(
                CONF_MAX_SIMULTANEOUS,
                DEFAULT_MAX_SIMULTANEOUS,
            )
        )

        return max(1, min(configured, len(self.light_entity_ids)))

    async def _async_turn_light_on(self, light_entity_id: str) -> None:
        """Turn on one simulated light."""

        self._simulated_lights_on.add(light_entity_id)
        await self.hass.services.async_call(
            light_entity_id.split(".", 1)[0],
            "turn_on",
            {"entity_id": light_entity_id},
            blocking=True,
        )

    async def _async_turn_light_off(self, light_entity_id: str) -> None:
        """Turn off one light if the simulator owns it."""

        if light_entity_id not in self._simulated_lights_on:
            return

        await self.hass.services.async_call(
            light_entity_id.split(".", 1)[0],
            "turn_off",
            {"entity_id": light_entity_id},
            blocking=True,
        )

        self._simulated_lights_on.discard(light_entity_id)

    async def _async_light_worker(self, light_entity_id: str) -> None:
        """Run an independent activity loop for one light."""

        try:
            min_initial, max_initial = self._get_initial_delay_options()

            initial_delay = random.randint(
                min_initial,
                max_initial,
            )

            if initial_delay > 0:
                await asyncio.sleep(initial_delay)

            while self.is_running and self.is_activity_window_active():
                min_on, max_on, min_off, max_off = self._get_timing_options()

                if self._simultaneous_limit is None:
                    break

                async with self._simultaneous_limit:
                    if (
                        not self.is_running
                        or not self.is_activity_window_active()
                    ):
                        break

                    state = self.hass.states.get(light_entity_id)

                    if state is not None and state.state == "off":
                        try:
                            await self._async_turn_light_on(light_entity_id)
                            await asyncio.sleep(
                                random.randint(min_on, max_on)
                            )
                        finally:
                            await self._async_turn_light_off(light_entity_id)

                if (
                    not self.is_running
                    or not self.is_activity_window_active()
                ):
                    break

                await asyncio.sleep(
                    random.randint(min_off, max_off)
                )

        except asyncio.CancelledError:
            await self._async_turn_light_off(light_entity_id)
            raise
        except Exception:
            _LOGGER.exception("Simulation worker failed for %s", light_entity_id)

    def _start_light_tasks(self) -> None:
        """Start one independent worker per configured light."""

        self._light_tasks = {key: task for key, task in self._light_tasks.items() if not task.done()}
        if self._simultaneous_limit is None:
            self._simultaneous_limit = asyncio.Semaphore(
                self._get_max_simultaneous()
            )

        for light_entity_id in self.light_entity_ids:
            if light_entity_id in self._light_tasks:
                continue
            self._light_tasks[light_entity_id] = self.hass.async_create_task(
                self._async_light_worker(light_entity_id)
            )

    async def _async_cancel_light_tasks(self) -> None:
        """Cancel all active light tasks."""

        tasks = list(self._light_tasks.values())

        for task in tasks:
            if not task.done():
                task.cancel()

        if tasks:
            await asyncio.gather(
                *tasks,
                return_exceptions=True,
            )

        self._light_tasks.clear()
        self._simultaneous_limit = None

        for light_entity_id in list(self._simulated_lights_on):
            try:
                await self._async_turn_light_off(light_entity_id)
            except Exception:
                _LOGGER.exception("Could not turn off simulated device %s", light_entity_id)

    async def _async_reevaluate_window(self) -> None:
        """Serialize window transitions and clean up at the end."""
        async with self._window_lock:
            if self.is_running and self.is_activity_window_active():
                self._start_light_tasks()
            else:
                await self._async_cancel_light_tasks()
            self._notify_state_listeners()

    @callback
    def _window_event_callback(self, *_) -> None:
        """Handle a fixed-time or sun boundary event."""

        self.hass.async_create_task(
            self._async_reevaluate_window()
        )

    def _remove_window_listeners(self) -> None:
        """Remove all activity-window listeners."""

        for remove_listener in self._window_listeners:
            remove_listener()

        self._window_listeners.clear()

    def _setup_window_listeners(self) -> None:
        """Check boundaries every minute to support arbitrary random times."""
        self._remove_window_listeners()
        self._window_listeners.append(async_track_time_change(
            self.hass, self._window_event_callback, second=0
        ))

    async def async_start(self) -> None:
        """Start the simulator."""

        if self.is_running:
            return

        self.is_running = True
        self._setup_window_listeners()

        await self._async_reevaluate_window()
        self._notify_state_listeners()

    async def async_stop(self) -> None:
        """Stop the simulator."""

        if not self.is_running:
            return

        self.is_running = False

        self._remove_window_listeners()
        async with self._window_lock:
            await self._async_cancel_light_tasks()

        self._notify_state_listeners()