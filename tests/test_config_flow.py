from __future__ import annotations

from unittest.mock import patch

import asyncssh
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResultType

from custom_components.unifi_switch_led.config_flow import UnifiSwitchLedConfigFlow
from custom_components.unifi_switch_led.const import CONF_DEVICES, CONF_PRIVATE_KEY, DOMAIN
from custom_components.unifi_switch_led.exceptions import CannotConnect, HostKeyMismatch, InvalidAuth


def _private_key_text() -> str:
    key = asyncssh.generate_private_key("ssh-ed25519")
    return key.export_private_key().decode()


class _FakeSSHClient:
    def __init__(self, *, host, port, username, private_key, stored_fingerprint=None):
        self.host = host
        self.stored_fingerprint = stored_fingerprint

    async def async_test_connection(self):
        if self.host == "auth-fail":
            raise InvalidAuth("bad auth")
        if self.host == "conn-fail":
            raise CannotConnect("no route")
        if self.host == "mismatch-fail":
            raise HostKeyMismatch(self.host)
        self.stored_fingerprint = f"sha256:fake-{self.host}"
        return True


@pytest.fixture(autouse=True)
def fake_ssh_client():
    with patch("custom_components.unifi_switch_led.config_flow.SwitchSSHClient", _FakeSSHClient):
        yield


async def test_full_flow_adds_two_devices_and_creates_entry(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_USERNAME: "admin", CONF_PRIVATE_KEY: _private_key_text()},
    )
    assert result["step_id"] == "add_device"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Switch 1", CONF_HOST: "switch1.local"}
    )
    assert result["type"] == FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add_device"}
    )
    assert result["step_id"] == "add_device"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Switch 2", CONF_HOST: "switch2.local"}
    )
    assert result["type"] == FlowResultType.MENU

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "finish"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert len(result["options"][CONF_DEVICES]) == 2
    assert result["options"][CONF_DEVICES][0][CONF_HOST] == "switch1.local"
    assert result["options"][CONF_DEVICES][1][CONF_HOST] == "switch2.local"


async def test_invalid_private_key_shows_error(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "admin", CONF_PRIVATE_KEY: "not a key"}
    )
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_key"}


async def test_duplicate_host_rejected(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "admin", CONF_PRIVATE_KEY: _private_key_text()}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Switch 1", CONF_HOST: "switch1.local"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "add_device"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Switch 1 again", CONF_HOST: "switch1.local"}
    )
    assert result["step_id"] == "add_device"
    assert result["errors"] == {"base": "already_configured"}


@pytest.mark.parametrize(
    ("host", "expected_error"),
    [
        ("auth-fail", "invalid_auth"),
        ("conn-fail", "cannot_connect"),
        ("mismatch-fail", "host_key_mismatch"),
    ],
)
async def test_add_device_error_mapping(hass, host, expected_error):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "admin", CONF_PRIVATE_KEY: _private_key_text()}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "Switch", CONF_HOST: host}
    )
    assert result["step_id"] == "add_device"
    assert result["errors"] == {"base": expected_error}


async def test_finish_without_devices_aborts(hass):
    flow = UnifiSwitchLedConfigFlow()
    flow.hass = hass
    result = await flow.async_step_finish()
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_devices"


async def test_options_flow_add_and_remove_device(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_USERNAME: "admin", CONF_PRIVATE_KEY: _private_key_text(), CONF_PORT: 22},
        options={CONF_DEVICES: []},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == FlowResultType.MENU

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_device"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"name": "Switch 1", CONF_HOST: "switch1.local"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert len(result["data"][CONF_DEVICES]) == 1
    device_id = result["data"][CONF_DEVICES][0]["id"]

    hass.config_entries.async_update_entry(entry, options=result["data"])

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "remove_device"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_DEVICES: [device_id]}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_DEVICES] == []


async def test_reauth_updates_credentials(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_USERNAME: "admin", CONF_PRIVATE_KEY: _private_key_text(), CONF_PORT: 22},
        options={CONF_DEVICES: [{"id": "abc", "name": "Switch 1", "host": "switch1.local"}]},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_REAUTH, "entry_id": entry.entry_id},
        data=entry.data,
    )
    assert result["step_id"] == "reauth_confirm"

    new_key = _private_key_text()
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "admin2", CONF_PRIVATE_KEY: new_key}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_USERNAME] == "admin2"
