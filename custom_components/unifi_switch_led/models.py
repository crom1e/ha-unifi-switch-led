from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypeAlias

from homeassistant.config_entries import ConfigEntry

from .coordinator import UnifiSwitchAvailabilityCoordinator
from .ssh import SwitchSSHClient


@dataclass
class UnifiSwitchLedRuntimeData:
    clients: dict[str, SwitchSSHClient]
    coordinator: UnifiSwitchAvailabilityCoordinator
    devices: list[dict[str, Any]]


try:
    UnifiSwitchLedConfigEntry: TypeAlias = ConfigEntry[UnifiSwitchLedRuntimeData]
except TypeError:
    # ConfigEntry isn't generic on older HA cores; fall back so this still loads there
    UnifiSwitchLedConfigEntry: TypeAlias = ConfigEntry
