<p align="center">
  <img src="images/dwarfalplogo.png" alt="dwarfAlp logo" width="180">
</p>

# dwarfAlp

> ASCOM Alpaca bridge for DWARFLAB smart telescopes.

[![Windows release](https://img.shields.io/github/v/release/acocalypso/dwarfAlp?label=Windows%20release)](https://github.com/acocalypso/dwarfAlp/releases/latest)
[![API documentation](https://github.com/acocalypso/dwarfAlp/actions/workflows/docs-pages.yml/badge.svg)](https://acocalypso.github.io/dwarfAlp/)
[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue.svg)](LICENSE)

dwarfAlp makes a DWARFLAB telescope available to astronomy software through
ASCOM Alpaca. It is intended primarily for Windows users who want to control a
DWARF 2, DWARF 3, DWARF mini, or DWARF Draco (Standard and SHO) from NINA, while keeping the DWARF protocol and
network handling inside one Control Center application.

## Project status

dwarfAlp is an independent, experimental open-source driver, not an official
DWARFLAB or ASCOM product. Device firmware changes may affect compatibility.
Start with an attended, short test exposure before using an automated sequence.

| Device | Telescope | Camera | Focuser | Filter wheel | Verification |
| --- | :---: | :---: | :---: | :---: | --- |
| DWARF 2 | Implemented | Implemented | Implemented | Not present | Automated tests; current hardware not physically verified |
| DWARF 3 | Implemented | Implemented | Implemented | Implemented | Automated tests and physical camera, focuser, filter, slew, and NINA capture tests |
| DWARF mini | Implemented | Implemented | Implemented | Implemented | Automated tests and physical camera/filter capture tests; camera, filters, focuser and axis moves through PINS on a Raspberry Pi 5 |
| Draco Standard / SHO | Implemented | Implemented | Implemented | Implemented (Astro/HO, SHO adds SO) | Draco SHO 1.1.0.134: camera, filters, focuser, axis moves, rotator, dew heater and cooling |

The Draco additionally exposes a **Rotator** (camera roll, for framing) and a
**Switch** with the dew heater and sensor cooling; camera `CoolerOn` also controls
the cooling. See the [Draco guide](docs/user-guide/draco.md).

All three profiles use the shared V3 protocol family. “Automated tests” means
simulation and protocol mocks, not certification against every firmware version.
See [device support](docs/user-guide/device-models.md) for details.

## Features

- ASCOM Alpaca telescope, camera, and focuser devices
- Model-aware filter wheel support for DWARF 3, DWARF mini, and Draco
- Draco rotator (framing), dew heater, and sensor cooling control
- Optional Draco HDR merge of the high/low conversion-gain channels (about 2.5 stops)
- Draco guiding status timeline in the Control Center (the Draco guides on the device)
- NINA discovery, connection, slewing, focusing, and FITS capture
- Windows Control Center with model, address, location, and server settings
- Wi-Fi onboarding through BLE provisioning
- Simulation mode for setup without hardware
- Headless [Raspberry Pi service](docs/getting-started/raspberry-pi.md) for PINS / Touch 'N' Stars or remote N.I.N.A.
- Browser [setup page](docs/user-guide/configuration.md#setup-page) at `/setup` for the settings changed in the field
- Wired USB link to a DWARF mini with automatic fallback to Wi-Fi
- Experimental: the [wide-angle camera](docs/user-guide/wide-camera.md) as a second Alpaca camera, and guide pulses
- Structured logs and a generated API/protocol reference

## Quick start

### 1. Install on Windows

1. Open the [latest GitHub release](https://github.com/acocalypso/dwarfAlp/releases/latest).
2. Download `DwarfAlpacaGUI-<version>-windows-x64.exe`.
3. Place it in a writable folder and start it. Windows may show an unrecognized-app
   warning because releases are not currently code-signed.
4. Allow private-network access if Windows Firewall asks. Alpaca discovery needs it.

See the [Windows installation guide](docs/getting-started/installation.md) if you
prefer to run from source or need release checksum instructions.

### 2. PINS on Raspberry Pi

Use this instead of step 1 to run dwarfAlp as a background service on a Raspberry Pi,
beside PINS / Touch 'N' Stars. There is nothing to download from the releases page:
the Pi runs dwarfAlp from source and the installer fetches what it needs.

1. Use a Raspberry Pi 5 with 64-bit Raspberry Pi OS Trixie (the PINS image works) and
   internet access during the installation.
2. On the Pi, as the same user that runs PINS (`pi` by default):

   ```bash
   sudo apt-get install -y git
   git clone https://github.com/JGDenver/dwarfAlp.git ~/dwarfAlp
   ~/dwarfAlp/packaging/raspberry-pi/install.sh
   ```

3. Open `http://<pi address>:11111/setup` in a browser, on the Pi or on a phone on the
   same network. On the PINS hotspot the address is `http://10.42.0.1:11111/setup`.

The [Raspberry Pi guide](docs/getting-started/raspberry-pi.md) covers the network
layouts, the optional USB cable link to a DWARF mini and the PINS settings that the
DWARF needs. This path has been tested with a DWARF mini on two Raspberry Pi 5s.

### 3. Connect the DWARF

1. Power on the telescope and connect the PC to the same network. The device can be
   in its own access-point (AP) mode or connected to your home network (STA mode).
2. In **Settings**, select the exact model and enter its reachable IP address.
3. Enter or fetch your observing coordinates if calibration or slewing will be used.
4. Select **Start server** and wait for the Control Center to report that the server
   is running.

Use the **Provisioning** tab if the DWARF still needs home-network credentials. The
[first-run guide](docs/getting-started/first-run.md) explains both network modes.

> **On a Raspberry Pi** there is no Control Center and the server starts by itself.
> Set the model and the DWARF's address on the setup page (`/setup`), select **Save**,
> then **Restart**. The status box on that page shows whether the DWARF answers. Leave
> latitude, longitude and time zone empty if you travel: the site then comes from
> PINS each time the mount connects. To give the DWARF Wi-Fi credentials, run
> `~/dwarfAlp/.venv/bin/dwarf-alpaca guide` on the Pi.

### 4. Connect NINA

With dwarfAlp still running, open NINA and scan for Alpaca equipment. Add the DWARF
camera, telescope, focuser, and—where supported—filter wheel, then connect them.
Follow the illustrated [NINA setup guide](docs/user-guide/nina.md) for the exact
order and discovery checks.

> **On a Raspberry Pi** do the same in Touch 'N' Stars: scan for Alpaca equipment, or
> add the devices at `127.0.0.1` port `11111`. PINS answers the same scan, so both
> servers are listed. Raise the camera and autofocus timeouts in PINS before the first
> session; see
> [PINS settings for the DWARF](docs/getting-started/raspberry-pi.md#pins-settings-for-the-dwarf).
> After every dwarfAlp restart the equipment has to be reconnected in Touch 'N' Stars.

### 5. Verify safely

Begin with an attended short exposure. Indoors or in daylight, use very low gain and
a millisecond exposure on DWARF 2/3; ordinary astronomy values can saturate the
sensor. Confirm that NINA receives the FITS image before starting a sequence.

> **On a Raspberry Pi** with a DWARF mini, the first exposure after connecting can take
> up to a minute before the first frame arrives. Do not cancel it. The
> [DWARF mini test checklist](docs/development/dwarf-mini-field-tests.md) lists the
> values to enter and the checks to run indoors and at night.

## Simulation

Simulation verifies the Alpaca server and NINA setup without connecting hardware.
Enable **Force simulation mode** in the Control Center, start the server, and connect
NINA normally. See [simulation mode](docs/getting-started/simulation.md).

## Documentation

- [Documentation home](docs/README.md)
- [Installation](docs/getting-started/installation.md) and [first run](docs/getting-started/first-run.md)
- [Raspberry Pi with PINS](docs/getting-started/raspberry-pi.md) and the [DWARF mini test checklist](docs/development/dwarf-mini-field-tests.md)
- [NINA setup](docs/user-guide/nina.md)
- [DWARF Draco guide](docs/user-guide/draco.md)
- [Configuration reference](docs/user-guide/configuration.md)
- [Capture behavior](docs/user-guide/capture.md)
- [Troubleshooting](docs/user-guide/troubleshooting.md)
- [Developer setup](docs/development/setup.md) and [contributing](CONTRIBUTING.md)
- [Protocol, APK, and firmware research](docs/research/README.md)
- [Generated API Observatory](https://acocalypso.github.io/dwarfAlp/)

## Known limitations

- Hardware verification covers specific devices and firmware, not every release.
- The DWARF remains responsible for calibration, tracking, safety limits, and much
  of the astronomy workflow; dwarfAlp translates the client requests.
- Graceful `StopExposure` is not advertised because distinct firmware behavior is
  unproven. The astronomy workflow supports abort.
- DWARF 2 has no built-in filter wheel and does not expose one through Alpaca.
- Draco: GoTo, calibration and long exposures still need a night-sky verification;
  the rotator covers 180 degrees, so set NINA's rotator range type to *Half*.
- Raspberry Pi: verified only with a DWARF mini and PINS on a Raspberry Pi 5. On the
  mini a capture can take 25 to 60 s to start and 10 to 60 s to stop; guiding through
  the wide camera has not been tested on the sky.

## Contributing

Code, documentation, hardware observations, and sanitized protocol evidence are
welcome. Physical hardware is not required for ordinary contributions. Read
[CONTRIBUTING.md](CONTRIBUTING.md) for the reproducible development and validation
workflow.

## License

dwarfAlp is licensed under the [GNU General Public License v3.0](LICENSE).
