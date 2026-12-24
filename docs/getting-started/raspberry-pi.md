# Raspberry Pi

dwarfAlp runs headless on a Raspberry Pi 5 with 64-bit Raspberry Pi OS Trixie. The
command-line server runs as a systemd service, starts at boot, and offers the DWARF
to any Alpaca client: [PINS](https://github.com/nitr57/pins) (the Linux port of
N.I.N.A. used with Touch 'N' Stars) on the same Pi, or N.I.N.A. on another computer.
The Windows Control Center is not installed; settings live in a YAML file.

Status: experimental. Verified on a Raspberry Pi 5 (Trixie) with PINS and a DWARF mini:
installer, discovery, camera exposures, filter changes, focuser moves and manual axis
moves. GoTo has not been verified on the Pi yet. Start with an attended test exposure.

## Requirements

- Raspberry Pi 5 with 64-bit Raspberry Pi OS **Trixie**. Bookworm is too old for
  the locked dependency wheels. Other 64-bit Pi models running Trixie may work but
  have not been tested.
- Network access during installation, for apt and Python packages.

## Install

```bash
sudo apt-get install -y git
git clone https://github.com/JGDenver/dwarfAlp.git ~/dwarfAlp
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

The DWARF must keep the same address, or dwarfAlp loses it. On a home network, reserve
the address in your router. On the PINS hotspot (NetworkManager, `10.42.0.0/24`),
reserve it on the Pi with the DWARF's MAC address, which `ip neigh` shows:

```bash
echo 'dhcp-host=<dwarf-mac>,10.42.0.80,dwarf,infinite' \
    | sudo tee /etc/NetworkManager/dnsmasq-shared.d/dwarf.conf
```

The reservation applies the next time the hotspot starts, for example after a reboot.

To join the DWARF to a network over Bluetooth from the Pi:

```bash
cd ~/dwarfAlp
.venv/bin/dwarf-alpaca guide
```

or non-interactively, `.venv/bin/dwarf-alpaca provision "<ssid>" "<password>"`. Put the
address it reports into `dwarf_ap_ip` and restart the service. See
[Wi-Fi and BLE provisioning](../user-guide/provisioning.md).

## Optional: wired USB link (DWARF mini)

A DWARF mini plugged into one of the Pi's USB ports appears as a USB network adapter
(`usb0`, RNDIS) and answers at `10.10.10.1` with the same control, file and video
services as on Wi-Fi. On the 2026-12-22 test a 2 s frame downloaded in 0.16 s over USB
against 0.88 s over Wi-Fi, and ping times were 0.4 ms against 21 ms.

The mini does not hand out an address, so give the Pi a fixed one once:

```bash
sudo nmcli con add type ethernet ifname usb0 con-name dwarf-usb \
  ipv4.method manual ipv4.addresses 10.10.10.2/24 ipv4.never-default yes \
  ipv6.method link-local connection.autoconnect yes connection.autoconnect-priority 50
```

Then add the wired address to `~/.config/dwarfalp/settings.yaml` and restart the
service. Keep `dwarf_ap_ip` set to the Wi-Fi address: it is the fallback.

```yaml
dwarf_usb_ip: 10.10.10.1
```

How dwarfAlp chooses the link:

- On every connection to the DWARF it tries the USB address first and uses Wi-Fi when
  the cable does not answer. The journal shows the choice as `dwarf.link.selected`.
- While on USB it checks the cable every 3 s. After two misses it logs
  `dwarf.link.lost`, switches to Wi-Fi and reconnects. In the test this took about 5 s
  and a running capture continued.
- After the cable is plugged in again, the next reconnection returns to USB.
- The wide camera stream still uses `dwarf_ap_ip`.

Both addresses can also be changed from a phone on the
[setup page](../user-guide/configuration.md#setup-page) at
`http://<pi address>:11111/setup`.

The DWARF stays on Wi-Fi as before; the cable only adds a second path. Only the DWARF
mini has been checked this way.

## Connect PINS or N.I.N.A.

Scan for Alpaca devices and add the DWARF's telescope, camera, focuser and filter
wheel (plus rotator and switch for a Draco). If discovery finds nothing, add the
devices by address: `127.0.0.1` port `11111` from PINS on the same Pi, or the Pi's
LAN address from another computer. Check from the Pi with:

```bash
curl http://127.0.0.1:11111/management/v1/configureddevices
```

The device list shows one entry per Pi address (for example `127.0.0.1`, the hotspot
and the LAN address). They are all the same dwarfAlp server; the DWARF itself never
appears there, because dwarfAlp reaches it through `dwarf_ap_ip`.

Then follow the [NINA guide](../user-guide/nina.md); it applies to PINS too. Notes from
testing with PINS:

- PINS answers Alpaca discovery on the same UDP port, 32227. dwarfAlp shares the port
  with it, so both servers reply to a scan.
- Choose **No guider** or **Mount Dither**. Guide pulses are off unless
  `pulse_guide_enabled` is set; with it, guiding through the wide camera is
  experimental and untested on the sky.
- The first exposure takes about 15 s, even for 1 s, while the DWARF switches to its
  astronomy mode. Do not cancel it.
- Only the exposure times the DWARF offers work; any other time is refused with the
  list (see [device support](../user-guide/device-models.md); for the DWARF mini,
  [exposure times and gain](../user-guide/dwarf-mini-camera.md)). In daylight 1 s
  saturates: every pixel reads 4095, which PINS shows as a flat image. Use about
  0.001 to 0.01 s instead.

## PINS settings for the DWARF

PINS's defaults assume a camera that answers within seconds. A DWARF needs longer to
start and stop a capture, so change these in the PINS / N.I.N.A. profile before the
first session. The values are the ones used with a DWARF mini.

| Setting (profile key) | Default | Use | Why |
| --- | --- | --- | --- |
| Camera timeout (`CameraSettings-Timeout`) | 60 s | 180 s | A capture can take 25 to 60 s to start and up to 60 s to stop. With 60 s PINS reports "camera download failed". |
| Autofocus timeout (`FocuserSettings-AutoFocusTimeoutSeconds`) | 600 s | 1800 s | An autofocus run takes many frames and focus moves. |
| Plate solve exposure (`PlateSolveSettings-ExposureTime`) | 2 s | 5 s | 2 s frames often did not solve; 5 s did. |

They are in the N.I.N.A. options, or can be set on the Pi through PINS's API, one line
per setting:

```bash
curl "http://127.0.0.1:1888/v2/api/profile/change-value?settingpath=CameraSettings-Timeout&newValue=180"
curl "http://127.0.0.1:1888/v2/api/profile/change-value?settingpath=FocuserSettings-AutoFocusTimeoutSeconds&newValue=1800"
curl "http://127.0.0.1:1888/v2/api/profile/change-value?settingpath=PlateSolveSettings-ExposureTime&newValue=5"
```

Focal lengths, pixel sizes and guider values for the DWARF mini are in the
[DWARF mini test checklist](../development/dwarf-mini-field-tests.md#values-to-enter).

## Desktop shortcut for the setup page

On a Pi with a desktop, this adds a **dwarfAlp Setup** icon that opens the
[setup page](../user-guide/configuration.md#setup-page). It needs a browser; the PINS
image has none, so install Chromium first.

```bash
sudo apt-get install -y chromium rpi-chromium-mods
cat > ~/Desktop/dwarfalp-setup.desktop <<'EOT'
[Desktop Entry]
Type=Application
Name=dwarfAlp Setup
Icon=/home/pi/dwarfAlp/images/dwarfalplogo.png
Exec=xdg-open http://localhost:11111/setup
Terminal=false
EOT
chmod +x ~/Desktop/dwarfalp-setup.desktop
```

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
