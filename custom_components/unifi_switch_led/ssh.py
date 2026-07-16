from __future__ import annotations

import asyncio
from collections.abc import Callable

import asyncssh

from .const import CONNECTIVITY_TEST_COMMAND, DEFAULT_COMMAND_TIMEOUT, DEFAULT_CONNECT_TIMEOUT
from .exceptions import CannotConnect, HostKeyMismatch, InvalidAuth


class _TofuClient(asyncssh.SSHClient):
    def __init__(self, stored_fingerprint: str | None, on_new_fingerprint: Callable[[str], None]) -> None:
        self._stored_fingerprint = stored_fingerprint
        self._on_new_fingerprint = on_new_fingerprint

    def validate_host_public_key(self, host: str, addr: str, port: int, key: asyncssh.SSHKey) -> bool:
        fingerprint = key.get_fingerprint("sha256")
        if self._stored_fingerprint is None:
            self._on_new_fingerprint(fingerprint)
            return True
        return fingerprint == self._stored_fingerprint


class SwitchSSHClient:
    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        private_key: asyncssh.SSHKey,
        stored_fingerprint: str | None = None,
        connect_timeout: int = DEFAULT_CONNECT_TIMEOUT,
        command_timeout: int = DEFAULT_COMMAND_TIMEOUT,
    ) -> None:
        self.host = host
        self.port = port
        self._username = username
        self._private_key = private_key
        self._stored_fingerprint = stored_fingerprint
        self._connect_timeout = connect_timeout
        self._command_timeout = command_timeout
        self._lock = asyncio.Lock()

    @property
    def stored_fingerprint(self) -> str | None:
        return self._stored_fingerprint

    def _remember_fingerprint(self, fingerprint: str) -> None:
        self._stored_fingerprint = fingerprint

    async def async_run_command(self, command: str) -> asyncssh.SSHCompletedProcess:
        # known_hosts is an empty in-memory table rather than None: with known_hosts=None
        # asyncssh skips host key checking entirely, so TOFU verification has to be done
        # through validate_host_public_key against a (possibly empty) trusted key set.
        def client_factory() -> asyncssh.SSHClient:
            return _TofuClient(self._stored_fingerprint, self._remember_fingerprint)

        async with self._lock:
            try:
                conn = await asyncssh.connect(
                    self.host,
                    port=self.port,
                    username=self._username,
                    client_keys=[self._private_key],
                    known_hosts=asyncssh.import_known_hosts(""),
                    client_factory=client_factory,
                    connect_timeout=self._connect_timeout,
                )
            except asyncssh.HostKeyNotVerifiable as err:
                raise HostKeyMismatch(self.host) from err
            except asyncssh.PermissionDenied as err:
                raise InvalidAuth(str(err)) from err
            except (OSError, asyncssh.Error, asyncio.TimeoutError) as err:
                raise CannotConnect(str(err)) from err

            async with conn:
                return await conn.run(command, check=False, timeout=self._command_timeout)

    async def async_test_connection(self) -> bool:
        result = await self.async_run_command(CONNECTIVITY_TEST_COMMAND)
        return result.exit_status == 0
