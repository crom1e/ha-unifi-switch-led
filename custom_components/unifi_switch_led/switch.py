from __future__ import annotations

import asyncio
from typing import Any

import asyncssh

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_ID, CONF_DEVICE_NAME, DOMAIN, LED_OFF_COMMAND, LED_ON_COMMAND
from .coordinator import UnifiSwitchAvailabilityCoordinator
from .exceptions import CannotConnect, HostKeyMismatch, InvalidAuth
from .models import UnifiSwitchLedConfigEntry
from .ssh import SwitchSSHClient

_COMMAND_ERRORS = (CannotConnect, InvalidAuth, HostKeyMismatch, asyncssh.Error, OSError, asyncio.TimeoutError)


async def async_setup_entry(
    hass, entry: UnifiSwitchLedConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    data = entry.runtime_data
    async_add_entities(
        UnifiSwitchLedSwitch(data.coordinator, data.clients[device[CONF_DEVICE_ID]], device, entry.entry_id)
        for device in data.devices
    )


class UnifiSwitchLedSwitch(CoordinatorEntity[UnifiSwitchAvailabilityCoordinator], RestoreEntity, SwitchEntity):
    _attr_assumed_state = True
    _attr_has_entity_name = True
    _attr_translation_key = "led"

    def __init__(
        self,
        coordinator: UnifiSwitchAvailabilityCoordinator,
        ssh_client: SwitchSSHClient,
        device: dict[str, Any],
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._ssh_client = ssh_client
        self._device_id = device[CONF_DEVICE_ID]
        self._attr_unique_id = f"{entry_id}_{self._device_id}_led"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=device[CONF_DEVICE_NAME],
            manufacturer="Ubiquiti",
            model="UniFi Switch",
        )
        self._attr_is_on: bool | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None:
            self._attr_is_on = last_state.state == STATE_ON

    @property
    def available(self) -> bool:
        if not self.coordinator.last_update_success or self.coordinator.data is None:
            return True
        return self.coordinator.data.get(self._device_id, True)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._async_set_led(LED_ON_COMMAND, is_on=True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._async_set_led(LED_OFF_COMMAND, is_on=False)

    async def _async_set_led(self, command: str, *, is_on: bool) -> None:
        try:
            result = await self._ssh_client.async_run_command(command)
        except _COMMAND_ERRORS as err:
            raise HomeAssistantError(f"Failed to set LED for {self.name}: {err}") from err

        if result.exit_status != 0:
            raise HomeAssistantError(
                f"Failed to set LED for {self.name}: command exited with status {result.exit_status}"
            )

        self._attr_is_on = is_on
        self.async_write_ha_state()
