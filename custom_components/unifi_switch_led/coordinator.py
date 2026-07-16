from __future__ import annotations

import asyncio
import logging

import asyncssh

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DEFAULT_SCAN_INTERVAL, DOMAIN
from .exceptions import CannotConnect, HostKeyMismatch, InvalidAuth
from .ssh import SwitchSSHClient

_LOGGER = logging.getLogger(__name__)

_DEVICE_ERRORS = (CannotConnect, InvalidAuth, asyncssh.Error, OSError, asyncio.TimeoutError)


class UnifiSwitchAvailabilityCoordinator(DataUpdateCoordinator[dict[str, bool]]):
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        clients: dict[str, SwitchSSHClient],
    ) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=DEFAULT_SCAN_INTERVAL)
        self._entry = entry
        self._clients = clients

    async def _async_update_data(self) -> dict[str, bool]:
        results = await asyncio.gather(
            *(self._check_device(device_id, client) for device_id, client in self._clients.items())
        )
        return dict(results)

    async def _check_device(self, device_id: str, client: SwitchSSHClient) -> tuple[str, bool]:
        issue_id = f"host_key_mismatch_{device_id}"
        try:
            available = await client.async_test_connection()
        except HostKeyMismatch:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="host_key_mismatch",
                translation_placeholders={"host": client.host},
            )
            return device_id, False
        except _DEVICE_ERRORS:
            return device_id, False

        ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        return device_id, available
