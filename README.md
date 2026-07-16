# UniFi Switch LED (SSH)

Home Assistant custom integration that turns the status LED on UniFi switches on and off over SSH.

There's no local API for this on UniFi switches, so the integration just SSHes in, runs `swctrl led set on` or `swctrl led set off`, and disconnects. Each switch shows up as a plain switch entity.

## Requirements

- SSH access to your UniFi switch(es) with a key that's already authorized (via the local admin account or a key pushed by the UniFi Network Controller). This integration doesn't provision access, it only uses it.
- The SSH user needs to be able to run `swctrl` without `sudo`. If your switch needs something different, this won't work out of the box.

## Installation

### HACS

1. HACS -> Integrations -> the three-dot menu -> Custom repositories.
2. Add this repository URL, category "Integration".
3. Install "UniFi Switch LED (SSH)" and restart Home Assistant.

### Manual

Copy `custom_components/unifi_switch_led` into your Home Assistant `custom_components` folder and restart.

## Setting it up

Settings -> Devices & Services -> Add Integration -> "UniFi Switch LED (SSH)".

You'll first be asked for the SSH username and private key (paste the key contents directly, passphrase optional). These are shared across every switch you add. Then you'll be asked to add switches one at a time — a name and a host/IP each — with an option to keep adding more before finishing.

You can add or remove switches later from the integration's options, and there's a reauth flow if the stored key or username stops working.

## How it handles SSH host keys

The first time it connects to a switch, it remembers the host key it's shown. Every connection after that has to match. If a switch ever presents a different key — reflashed firmware, a swapped device, something else answering on that IP — the integration refuses to connect and raises a repair issue in Home Assistant instead of connecting anyway. If the change is expected, just remove and re-add that switch.

## Limitations

- There's no command to read the LED state back from the switch, so entities are assumed-state: Home Assistant only knows what it last told the switch, not what the switch is actually doing. State is restored across restarts.
- Only tested against UniFi switches. Access points and gateways use different firmware and aren't supported.
- A switch being offline doesn't affect the others in the same entry — availability is tracked per device.

## License

MIT, see [LICENSE](LICENSE).
