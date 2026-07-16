from __future__ import annotations

import uuid
from typing import Any

import asyncssh
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .const import (
    CONF_DEVICE_ID,
    CONF_DEVICE_NAME,
    CONF_DEVICES,
    CONF_HOST_KEY_FINGERPRINT,
    CONF_PASSPHRASE,
    CONF_PRIVATE_KEY,
    DEFAULT_PORT,
    DOMAIN,
)
from .exceptions import CannotConnect, HostKeyMismatch, InvalidAuth
from .ssh import SwitchSSHClient


def _credentials_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME)): str,
            vol.Required(CONF_PRIVATE_KEY): TextSelector(TextSelectorConfig(multiline=True)),
            vol.Optional(CONF_PASSPHRASE): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            vol.Optional(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): int,
        }
    )


def _device_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_DEVICE_NAME): str,
            vol.Required(CONF_HOST): str,
        }
    )


def _parse_credentials(user_input: dict[str, Any]) -> tuple[dict[str, Any], asyncssh.SSHKey]:
    private_key = asyncssh.import_private_key(
        user_input[CONF_PRIVATE_KEY], user_input.get(CONF_PASSPHRASE) or None
    )
    data = {
        CONF_USERNAME: user_input[CONF_USERNAME],
        CONF_PRIVATE_KEY: user_input[CONF_PRIVATE_KEY],
        CONF_PASSPHRASE: user_input.get(CONF_PASSPHRASE),
        CONF_PORT: user_input.get(CONF_PORT, DEFAULT_PORT),
    }
    return data, private_key


async def _async_test_device(
    username: str, port: int, private_key: asyncssh.SSHKey, host: str
) -> str | None:
    client = SwitchSSHClient(host=host, port=port, username=username, private_key=private_key)
    await client.async_test_connection()
    return client.stored_fingerprint


class UnifiSwitchLedConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._private_key: asyncssh.SSHKey | None = None
        self._devices: list[dict[str, Any]] = []
        self._reauth_entry: config_entries.ConfigEntry | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                data, private_key = _parse_credentials(user_input)
            except asyncssh.KeyImportError:
                errors["base"] = "invalid_key"
            else:
                self._data = data
                self._private_key = private_key
                self._devices = []
                return await self.async_step_add_device()

        return self.async_show_form(step_id="user", data_schema=_credentials_schema(), errors=errors)

    async def async_step_add_device(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST]
            if any(device[CONF_HOST] == host for device in self._devices):
                errors["base"] = "already_configured"
            else:
                assert self._private_key is not None
                try:
                    fingerprint = await _async_test_device(
                        self._data[CONF_USERNAME], self._data[CONF_PORT], self._private_key, host
                    )
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except HostKeyMismatch:
                    errors["base"] = "host_key_mismatch"
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    self._devices.append(
                        {
                            CONF_DEVICE_ID: str(uuid.uuid4()),
                            CONF_DEVICE_NAME: user_input[CONF_DEVICE_NAME],
                            CONF_HOST: host,
                            CONF_HOST_KEY_FINGERPRINT: fingerprint,
                        }
                    )
                    return await self.async_step_add_device_menu()

        return self.async_show_form(step_id="add_device", data_schema=_device_schema(), errors=errors)

    async def async_step_add_device_menu(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        return self.async_show_menu(step_id="add_device_menu", menu_options=["add_device", "finish"])

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        if not self._devices:
            return self.async_abort(reason="no_devices")

        count = len(self._devices)
        return self.async_create_entry(
            title=f"UniFi Switch LED ({count} device{'s' if count != 1 else ''})",
            data=self._data,
            options={CONF_DEVICES: self._devices},
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> config_entries.ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        assert self._reauth_entry is not None
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                data, private_key = _parse_credentials(user_input)
            except asyncssh.KeyImportError:
                errors["base"] = "invalid_key"
            else:
                devices = self._reauth_entry.options.get(CONF_DEVICES, [])
                try:
                    if devices:
                        await _async_test_device(
                            data[CONF_USERNAME], data[CONF_PORT], private_key, devices[0][CONF_HOST]
                        )
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except HostKeyMismatch:
                    errors["base"] = "host_key_mismatch"
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    return self.async_update_reload_and_abort(self._reauth_entry, data=data)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_credentials_schema(self._reauth_entry.data),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> UnifiSwitchLedOptionsFlow:
        return UnifiSwitchLedOptionsFlow(config_entry)


class UnifiSwitchLedOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self.config_entry = config_entry

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["add_device", "remove_device"])

    async def async_step_add_device(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        devices = list(self.config_entry.options.get(CONF_DEVICES, []))
        if user_input is not None:
            host = user_input[CONF_HOST]
            if any(device[CONF_HOST] == host for device in devices):
                errors["base"] = "already_configured"
            else:
                try:
                    private_key = asyncssh.import_private_key(
                        self.config_entry.data[CONF_PRIVATE_KEY],
                        self.config_entry.data.get(CONF_PASSPHRASE) or None,
                    )
                    fingerprint = await _async_test_device(
                        self.config_entry.data[CONF_USERNAME],
                        self.config_entry.data[CONF_PORT],
                        private_key,
                        host,
                    )
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except HostKeyMismatch:
                    errors["base"] = "host_key_mismatch"
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                else:
                    devices.append(
                        {
                            CONF_DEVICE_ID: str(uuid.uuid4()),
                            CONF_DEVICE_NAME: user_input[CONF_DEVICE_NAME],
                            CONF_HOST: host,
                            CONF_HOST_KEY_FINGERPRINT: fingerprint,
                        }
                    )
                    return self.async_create_entry(title="", data={CONF_DEVICES: devices})

        return self.async_show_form(step_id="add_device", data_schema=_device_schema(), errors=errors)

    async def async_step_remove_device(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        devices = list(self.config_entry.options.get(CONF_DEVICES, []))
        if user_input is not None:
            remove_ids = set(user_input[CONF_DEVICES])
            remaining = [device for device in devices if device[CONF_DEVICE_ID] not in remove_ids]
            return self.async_create_entry(title="", data={CONF_DEVICES: remaining})

        schema = vol.Schema(
            {
                vol.Required(CONF_DEVICES, default=[]): cv.multi_select(
                    {device[CONF_DEVICE_ID]: device[CONF_DEVICE_NAME] for device in devices}
                ),
            }
        )
        return self.async_show_form(step_id="remove_device", data_schema=schema)
