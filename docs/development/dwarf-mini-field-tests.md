# DWARF mini + PINS night test checklist

Checklist for the first night-sky test of the DWARF mini through dwarfAlp on a
Raspberry Pi running PINS. Everything here has only been checked indoors so far
(2026-12-12, branch `raspberry-pi-support`, commit `9f9ce53`). Fill in the result
column and note the time of each test so the dwarfAlp log can be matched afterwards.

## Values to enter

| Where | Setting | Value |
| --- | --- | --- |
| Telescope (main) | Focal length | 150 mm |
| Telescope (main) | Focal ratio | f/5 (30 mm aperture) |
| Main camera | Pixel size | 2.9 um |
| Main camera | Image scale | about 4.0 arcsec/pixel, field 2.1 x 1.2 degrees |
| Guide camera (wide) | Focal length | 7.1 mm |
| Guide camera (wide) | Pixel size | 2.9 um (nominal) |
| Guide camera (wide) | Image scale | about 84 arcsec/pixel, field 42.6 x 24.4 degrees |
| Guide camera (wide) | Exposure | 2 s to start (1 to 4 s) |
| Guide camera (wide) | Binning, gain | 1, not settable |
| Mount | Guide speed | about 52 arcsec/s on both axes (reported by dwarfAlp) |
| Guider | Calibration step | 4000 ms (about 2.5 guide pixels per step) |
| Guider | Minimum move | 0.2 pixel |
| Guider | Longest pulse | 2000 ms (dwarfAlp refuses pulses over 10 000 ms) |
| Dither | Amount | 1 guide pixel (about 84 arcsec, 21 main-camera pixels) |
| Dither | Settle | within 1.5 pixels for 10 s, timeout 40 s |
| Site | Latitude, longitude | as in the PINS profile, or the field site |

One guide-camera pixel covers about 21 main-camera pixels. The best a guider can do
with it is roughly 0.1 to 0.2 pixel, which is 8 to 17 arcseconds or 2 to 4
main-camera pixels. Expect dithering and correction of large drift, not fine guiding.

## Before going out (daylight is fine)

| # | Step | Expected | Result |
| --- | --- | --- | --- |
| 1 | Charge the mini fully. Power the Pi, wait 2 minutes, join the phone to the `pins-dwarf` Wi-Fi. | Touch 'N' Stars opens at `http://10.42.0.1:5000`. | |
| 2 | Power the mini with the DWARF app closed. | It joins `pins-dwarf` and gets 10.42.0.80. | |
| 3 | With no network cable in the Pi, scan for Alpaca devices. | Devices are listed at `10.42.0.1`, not the Pi's home network address. | |
| 4 | Connect telescope, main camera, filter wheel, focuser. | All four connect. | |
| 5 | Check the site latitude and longitude shown for the telescope. If PINS asks which way to sync the location, choose PINS to telescope. | Matches the site. dwarfAlp showed 0, 0 on 2026-12-12. | |
| 6 | Guider page: choose Native Guider, guide camera `DWARF mini Wide Camera`, focal length 7.1 mm, connect. | Guider connects and the wide camera stays selected. Note any "api 400" message and the time. | |

## At night

| # | Test | Settings | Expected | Result |
| --- | --- | --- | --- | --- |
| 7 | Focus on a bright star with the main camera. | 1 to 5 s, gain 60 to 100, Astro filter | Sharp stars; focuser position changes as shown. | |
| 8 | Wide camera on the sky. | 2 s, then 4 s | Stars visible. Count roughly how many. If none, the wide stream is too insensitive for guiding; stop the guiding tests here. | |
| 9 | GoTo a bright star (Capella, Aldebaran, Betelgeuse or Sirius). | Mini level, pointed at open sky | The mini calibrates on the stars first, then slews. Note how long it takes and any error. | |
| 10 | Exposure on the GoTo target. | 15 s, gain 80, Astro filter | Star is in the frame. Note how far from the centre. | |
| 11 | Plate solve the image from test 10. | Focal length 150 mm, pixel 2.9 um | Solves; reported scale near 4.0 arcsec/pixel. | |
| 12 | Tracking drift without guiding. | 10 frames of 30 s, gain 80 | Note star shift from first to last frame in pixels. This is the drift guiding has to beat. | |
| 13 | Manual nudge while tracking. | Slowest manual rate, 2 s each way | Target moves and tracking carries on afterwards. | |
| 14 | Guider calibration. | Guide exposure 2 s, step 4000 ms | Calibration finishes on both axes. Note the steps taken and the reported rates and angle. | |
| 15 | Guiding run. | 10 minutes, minimum move 0.2 pixel | Graph stays stable, no runaway. Note the RMS in pixels and arcseconds. | |
| 16 | Guided exposures. | 10 frames of 30 s, gain 80, guiding on | Compare the star shift with test 12. | |
| 17 | Dither between frames. | 1 guide pixel, every frame, 5 frames of 30 s | Dither settles within 40 s; stars shift about 20 main-camera pixels between frames; every image arrives. | |
| 18 | Longer exposure. | 60 s, gain 100, Astro filter, guiding on | Round stars, image arrives. | |
| 19 | HO filter. | 60 s, gain 120, HO filter | Filter changes; image arrives. | |
| 20 | Other guiders, if test 15 worked. | PHD2, then Mount Dither | Note whether PHD2 stays selected or falls back to Mount Dither. | |
| 21 | Second GoTo to a target at least 60 degrees away, then recalibrate the guider. | As tests 9 and 14 | GoTo lands; calibration is needed again because the mini is alt-az. | |

## If something goes wrong

- Guiding overcorrects or oscillates: raise the minimum move to 0.4 pixel, or halve the
  guide speed by adding `pulse_guide_joystick_rate: 0.015` to
  `~/.config/dwarfalp/settings.yaml` and running `sudo systemctl restart dwarfalp`.
  The slowest speed that still moves the mount is about 0.01 (12 arcsec/s).
- Calibration says the star did not move enough: raise the calibration step to 8000 ms.
- Changing the exposure time, gain or filter restarts the capture and can take up to
  40 s; wait for it.
- An all-white frame (every pixel 4095) is overexposed, not empty.
- After the session leave the Pi powered so the log can be read:
  `journalctl -u dwarfalp --since "today 17:00"`.

## Results

| Date | Firmware / app | Test numbers | Notes |
| --- | --- | --- | --- |
| 2026-12-21 | not recorded | 7, 9, 10, 11 | GoTo to M 42, M 33, Alcyone and M 45 each took about 45 s and reported tracking; a 5 s frame on M 42 plate solved at the target. 50 frames delivered, including two runs of 19 frames of 15 s. Guiding not tried. See the findings below. |

### Findings from 2026-12-21

- Every capture start waits 25 to 60 s before its first frame (the mini counts
  `CMD_NOTIFY_WAIT_SHOOTING_PROGRESS` up to 60 and usually answers `-11514`), and a
  stop takes 20 to 30 s. After a change of exposure, gain, filter or focus the first
  frame therefore arrived after the 60 s that N.I.N.A. allows on top of the exposure
  time: "Camera download failed". Frames within a running series arrive on time. The
  PINS camera timeout was raised to 180 s afterwards. A start without a GoTo target
  (`-11513`) delivered its first frame in 9 s.
- Autofocus failed for the same reason, and because focuser moves blocked the Alpaca
  request (about 4 steps a second, so 200 steps take 50 s): N.I.N.A. timed out, sent
  the next move while the first still ran, and the two moves fought over the lens.
  Moves now run in the background, a newer move replaces the running one, and a move
  waits for the capture to finish closing.
- On M 45 the mini answered 15 s at gain 120 with `-11526` (overexposure warning) and
  kept shooting; dwarfAlp treated it as a failure, so every frame failed. It is now a
  warning.
- 2 s plate-solve frames on M 33 did not solve; use 5 s or more.
- The mini's battery went from 68 % to 20 % in 1.5 hours.

### Indoor hardware checks, 2026-12-22

- Focuser: a move returns after 2 s with `IsMoving` true; a second move replaced a
  running one and ended on its own target; `Halt` stopped a move at once.
- Focus during capture: 20 and 40 steps while a capture ran, no step dropped, the
  capture kept running. A move plus the next 2 s frame took about 10 s, against 1.5
  to 2.5 minutes with a stop and restart.
- Dark: a capture with the filter wheel on Dark (`ir_index` 3) gave a mean level of
  200, against 2031 with Astro and 452 with HO on the same scene. `Light=false` gives
  the same frame and the previous filter comes back for the next light frame.
- Capture start indoors, without a GoTo target: first frame after 8 to 11 s (the
  wait counts to 5 and answers `-11513`). `force_start` made no difference. The 25
  to 60 s wait of the night test needs a tracked target and could not be reproduced.
- Capture stop: 9 to 60 s, the same with the fast-stop command 11037. This is the
  larger part of the delay after a change of exposure, gain or filter.
- With a USB cable the mini appears on the Pi as a network adapter (RNDIS, `usb0`)
  and a storage device. Neither is used yet.

