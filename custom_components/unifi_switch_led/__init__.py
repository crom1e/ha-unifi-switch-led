from __future__ import annotations

import asyncssh

from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed

from .const import CONF_DEVICE_ID, CONF_DEVICES, CONF_HOST_KEY_FINGERPRINT, CONF_PASSPHRASE, CONF_PRIVATE_KEY
from .coordinator import UnifiSwitchAvailabilityCoordinator
from .exceptions import CannotConnect, HostKeyMismatch, InvalidAuth
from .models import UnifiSwitchLedConfigEntry, UnifiSwitchLedRuntimeData
from .ssh import SwitchSSHClient

PLATFORMS = [Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: UnifiSwitchLedConfigEntry) -> bool:
    try:
        private_key = asyncssh.import_private_key(
            entry.data[CONF_PRIVATE_KEY], entry.data.get(CONF_PASSPHRASE) or None
        )
    except asyncssh.KeyImportError as err:
        raise ConfigEntryAuthFailed(f"Stored private key is no longer valid: {err}") from err

    devices = entry.options.get(CONF_DEVICES, [])
    clients = {
        device[CONF_DEVICE_ID]: SwitchSSHClient(
            host=device[CONF_HOST],
            port=entry.data[CONF_PORT],
            username=entry.data[CONF_USERNAME],
            private_key=private_key,
            stored_fingerprint=device.get(CONF_HOST_KEY_FINGERPRINT),
        )
        for device in devices
    }

    if clients:
        # only one device needs to prove the shared credentials are good; a single
        # offline switch shouldn't fail the whole entry and trigger reauth
        try:
            await next(iter(clients.values())).async_test_connection()
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed("Unable to authenticate with the configured SSH credentials") from err
        except (CannotConnect, HostKeyMismatch):
            pass

    coordinator = UnifiSwitchAvailabilityCoordinator(hass, entry, clients)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = UnifiSwitchLedRuntimeData(clients=clients, coordinator=coordinator, devices=devices)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: UnifiSwitchLedConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: UnifiSwitchLedConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
