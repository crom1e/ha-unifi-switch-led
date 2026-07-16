from __future__ import annotations

import asyncssh
import pytest

from custom_components.unifi_switch_led.exceptions import CannotConnect, HostKeyMismatch, InvalidAuth
from custom_components.unifi_switch_led.ssh import SwitchSSHClient


class _EchoServer(asyncssh.SSHServer):
    def __init__(self, allowed_client_key: asyncssh.SSHKey) -> None:
        self._allowed_client_key = allowed_client_key

    def begin_auth(self, username: str) -> bool:
        return True

    def public_key_auth_supported(self) -> bool:
        return True

    def validate_public_key(self, username: str, key: asyncssh.SSHKey) -> bool:
        return key == self._allowed_client_key


async def _handle_process(process: asyncssh.SSHServerProcess) -> None:
    command = process.command or ""
    process.stdout.write(command)
    process.exit(0)


@pytest.fixture
async def ssh_server(socket_enabled):
    server_key = asyncssh.generate_private_key("ssh-ed25519")
    client_key = asyncssh.generate_private_key("ssh-ed25519")

    def server_factory():
        return _EchoServer(allowed_client_key=client_key.convert_to_public())

    server = await asyncssh.create_server(
        server_factory,
        "127.0.0.1",
        0,
        server_host_keys=[server_key],
        process_factory=_handle_process,
    )
    port = server.sockets[0].getsockname()[1]
    yield port, client_key
    server.close()
    await server.wait_closed()


async def test_first_connect_trusts_and_remembers_fingerprint(ssh_server):
    port, client_key = ssh_server
    client = SwitchSSHClient(host="127.0.0.1", port=port, username="admin", private_key=client_key)

    assert client.stored_fingerprint is None
    result = await client.async_run_command("true")

    assert result.exit_status == 0
    assert client.stored_fingerprint is not None


async def test_reconnect_with_correct_fingerprint_succeeds(ssh_server):
    port, client_key = ssh_server
    first = SwitchSSHClient(host="127.0.0.1", port=port, username="admin", private_key=client_key)
    await first.async_run_command("true")

    second = SwitchSSHClient(
        host="127.0.0.1",
        port=port,
        username="admin",
        private_key=client_key,
        stored_fingerprint=first.stored_fingerprint,
    )
    result = await second.async_run_command("true")
    assert result.exit_status == 0


async def test_mismatched_fingerprint_is_rejected(ssh_server):
    port, client_key = ssh_server
    client = SwitchSSHClient(
        host="127.0.0.1",
        port=port,
        username="admin",
        private_key=client_key,
        stored_fingerprint="sha256:not-the-real-fingerprint",
    )
    with pytest.raises(HostKeyMismatch):
        await client.async_run_command("true")


async def test_command_string_is_sent_verbatim(ssh_server):
    port, client_key = ssh_server
    client = SwitchSSHClient(host="127.0.0.1", port=port, username="admin", private_key=client_key)
    result = await client.async_run_command("swctrl led set on")
    assert result.stdout == "swctrl led set on"


async def test_wrong_key_raises_invalid_auth(ssh_server):
    port, _ = ssh_server
    wrong_key = asyncssh.generate_private_key("ssh-ed25519")
    client = SwitchSSHClient(host="127.0.0.1", port=port, username="admin", private_key=wrong_key)
    with pytest.raises(InvalidAuth):
        await client.async_run_command("true")


async def test_unreachable_host_raises_cannot_connect(socket_enabled):
    client_key = asyncssh.generate_private_key("ssh-ed25519")
    client = SwitchSSHClient(
        host="127.0.0.1", port=1, username="admin", private_key=client_key, connect_timeout=1
    )
    with pytest.raises(CannotConnect):
        await client.async_run_command("true")
