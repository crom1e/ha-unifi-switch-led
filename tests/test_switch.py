from __future__ import annotations

from unittest.mock import patch

import asyncssh
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.const import CONF_PORT, CONF_USERNAME, STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from custom_components.unifi_switch_led.const import (
    CONF_DEVICES,
    CONF_PRIVATE_KEY,
    DOMAIN,
    LED_OFF_COMMAND,
    LED_ON_COMMAND,
)


def _private_key_text() -> str:
    key = asyncssh.generate_private_key("ssh-ed25519")
    return key.export_private_key().decode()


class _FakeResult:
    def __init__(self, exit_status: int = 0) -> None:
        self.exit_status = exit_status
        self.stdout = ""
        self.stderr = ""


class _FakeSSHClient:
    instances: list["_FakeSSHClient"] = []

    def __init__(self, *, host, port, username, private_key, stored_fingerprint=None):
        self.host = host
        self.stored_fingerprint = stored_fingerprint
        self.commands: list[str] = []
        self.fail_next = False
        _FakeSSHClient.instances.append(self)

    async def async_run_command(self, command: str) -> _FakeResult:
        self.commands.append(command)
        return _FakeResult(exit_status=1 if self.fail_next else 0)

    async def async_test_connection(self) -> bool:
        result = await self.async_run_command("true")
        return result.exit_status == 0


@pytest.fixture(autouse=True)
def fake_ssh_client():
    _FakeSSHClient.instances = []
    with patch("custom_components.unifi_switch_led.SwitchSSHClient", _FakeSSHClient):
        yield


async def _setup_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_USERNAME: "admin", CONF_PRIVATE_KEY: _private_key_text(), CONF_PORT: 22},
        options={CONF_DEVICES: [{"id": "dev1", "name": "Switch 1", "host": "switch1.local"}]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _entity_id(hass, entry: MockConfigEntry, device_id: str = "dev1") -> str:
    registry = er.async_get(hass)
    unique_id = f"{entry.entry_id}_{device_id}_led"
    entity_id = registry.async_get_entity_id("switch", DOMAIN, unique_id)
    assert entity_id is not None
    return entity_id


async def test_turn_on_sends_command_and_updates_state(hass):
    entry = await _setup_entry(hass)
    entity_id = await _entity_id(hass, entry)

    await hass.services.async_call("switch", "turn_on", {"entity_id": entity_id}, blocking=True)

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON
    assert _FakeSSHClient.instances[0].commands[-1] == LED_ON_COMMAND


async def test_turn_off_sends_command_and_updates_state(hass):
    entry = await _setup_entry(hass)
    entity_id = await _entity_id(hass, entry)

    await hass.services.async_call("switch", "turn_off", {"entity_id": entity_id}, blocking=True)

    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF
    assert _FakeSSHClient.instances[0].commands[-1] == LED_OFF_COMMAND


async def test_failed_command_raises_and_does_not_change_state(hass):
    entry = await _setup_entry(hass)
    entity_id = await _entity_id(hass, entry)
    _FakeSSHClient.instances[0].fail_next = True

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": entity_id}, blocking=True
        )

    state = hass.states.get(entity_id)
    assert state.state != STATE_ON


async def test_device_marked_unavailable_when_ssh_check_fails(hass):
    entry = await _setup_entry(hass)
    entity_id = await _entity_id(hass, entry)

    client = _FakeSSHClient.instances[0]

    async def _failing_test_connection() -> bool:
        return False

    client.async_test_connection = _failing_test_connection
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_UNAVAILABLE
