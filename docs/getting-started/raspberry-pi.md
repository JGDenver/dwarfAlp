# Raspberry Pi

dwarfAlp runs headless on a Raspberry Pi 5 with 64-bit Raspberry Pi OS Trixie. The
command-line server runs as a systemd service, starts at boot, and offers the DWARF
to any Alpaca client: [PINS](https://github.com/nitr57/pins) (the Linux port of
N.I.N.A. used with Touch 'N' Stars) on the same Pi, or N.I.N.A. on another computer.
The Windows Control Center is not installed; settings live in a YAML file.

Status: experimental. The server code is shared with Windows, but the Pi install has
not yet been verified with physical hardware. Start with an attended test exposure.

## Requirements

- Raspberry Pi 5 with 64-bit Raspberry Pi OS **Trixie**. Bookworm is too old for
  the locked dependency wheels. Other 64-bit Pi models running Trixie may work but
  have not been tested.
- Network access during installation, for apt and Python packages.

## Install

```bash
sudo apt-get install -y git
git clone https://github.com/acocalypso/dwarfAlp.git ~/dwarfAlp
~/dwarfAlp/packaging/raspberry-pi/install.sh
```

Run the script as your normal user, not with `sudo`; it asks for `sudo` when needed.
Run it as the same user as PINS (`pi` by default) so that both use the same home
folder. The repository path must not contain spaces. The script:

1. installs [uv](https://docs.astral.sh/uv/) with `pipx` if it is missing;
2. installs the locked dependencies into `~/dwarfAlp/.venv`, without the GUI (PySide6);
3. copies `packaging/raspberry-pi/settings.example.yaml` to
   `~/.config/dwarfalp/settings.yaml` (an existing file is kept);
4. adds you to the `bluetooth` group for BLE provisioning;
5. installs, enables and starts the `dwarfalp` systemd service, then waits until
   the server answers.

Use `--no-start` to install without starting and `--uninstall` to remove the
service. Start the server through the service or `.venv/bin/dwarf-alpaca`; `uv run`
would also install the GUI.

## Configure

Edit `~/.config/dwarfalp/settings.yaml` and restart the service:

```bash
nano ~/.config/dwarfalp/settings.yaml
sudo systemctl restart dwarfalp
```

Set at least `dwarf_device_model` (`dwarf2`, `dwarf3`, `dwarfmini`, `draco` or
`dracosho`), `dwarf_ap_ip`, `site_latitude` and `site_longitude`. Every field is in the
[configuration reference](../user-guide/configuration.md). To check the setup without
the telescope, add `force_simulation: true`, restart, and connect the simulated
devices; remove it afterwards.

Close the DWARFLAB app before connecting: only one client can hold the DWARF's
master lock.

## Network layouts

The Pi 5 has one Wi-Fi radio, so choose one of these:

- **DWARF in AP mode.** The Pi's Wi-Fi joins the DWARF's hotspot (DWARF address
  `192.168.88.1`). Reach the Pi, and Touch 'N' Stars, over Ethernet or a second
  network adapter.
- **DWARF in STA mode.** The DWARF, the Pi and your tablet or PC share one network,
  such as your home Wi-Fi or a hotspot run by the Pi. Set `dwarf_ap_ip` to the DWARF's
  address on that network.

To join the DWARF to a network over Bluetooth from the Pi:

```bash
cd ~/dwarfAlp
.venv/bin/dwarf-alpaca guide
```

or non-interactively, `.venv/bin/dwarf-alpaca provision "<ssid>" "<password>"`. Put the
address it reports into `dwarf_ap_ip` and restart the service. See
[Wi-Fi and BLE provisioning](../user-guide/provisioning.md).

## Connect PINS or N.I.N.A.

Scan for Alpaca devices and add the DWARF's telescope, camera, focuser and filter
wheel (plus rotator and switch for a Draco). If discovery finds nothing, add the
devices by address: `127.0.0.1` port `11111` from PINS on the same Pi, or the Pi's
LAN address from another computer. Check from the Pi with:

```bash
curl http://127.0.0.1:11111/management/v1/configureddevices
```

Then follow the [NINA guide](../user-guide/nina.md); it applies to PINS too.

## Logs and updates

```bash
journalctl -u dwarfalp -f
```

To update, pull the repository and run the installer again; it keeps your settings:

```bash
cd ~/dwarfAlp && git pull && ./packaging/raspberry-pi/install.sh
```

If discovery lists `0.0.0.0` as the server address (common on a Pi without internet
access), set `http_advertise_host` to the Pi's LAN address.
