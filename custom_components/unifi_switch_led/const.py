from datetime import timedelta

DOMAIN = "unifi_switch_led"

DEFAULT_PORT = 22
DEFAULT_CONNECT_TIMEOUT = 10
DEFAULT_COMMAND_TIMEOUT = 10
DEFAULT_SCAN_INTERVAL = timedelta(minutes=5)

CONF_PRIVATE_KEY = "private_key"
CONF_PASSPHRASE = "passphrase"
CONF_DEVICES = "devices"
CONF_DEVICE_ID = "id"
CONF_DEVICE_NAME = "name"
CONF_HOST_KEY_FINGERPRINT = "host_key_fingerprint"

LED_ON_COMMAND = "swctrl led set on"
LED_OFF_COMMAND = "swctrl led set off"
CONNECTIVITY_TEST_COMMAND = "true"
