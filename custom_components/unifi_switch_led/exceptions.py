from homeassistant.exceptions import HomeAssistantError


class CannotConnect(HomeAssistantError):
    pass


class InvalidAuth(HomeAssistantError):
    pass


class InvalidKey(HomeAssistantError):
    pass


class DuplicateHost(HomeAssistantError):
    pass


class HostKeyMismatch(HomeAssistantError):
    def __init__(self, host: str) -> None:
        super().__init__(f"host key for {host} does not match the fingerprint on file")
        self.host = host
