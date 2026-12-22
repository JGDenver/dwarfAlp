# DWARF mini camera: exposure times and gain

This page lists the exposure times and gains the DWARF mini's main (tele) camera
accepts through dwarfAlp, and what to expect when you use them from N.I.N.A. or PINS.
The values come from the mini's own astronomy parameter catalogue, read from a mini on
2026-12-01. The [device guide](device-models.md) compares all models.

dwarfAlp captures every frame in the mini's astronomy mode. Each frame is a
1920 x 1080 RGGB FITS with 12-bit values (0 to 4095).

## Exposure times

The mini accepts only the exposure times below, from 1/10000 s to 180 s. Any other
time is refused, and the error lists the valid ones. Enter the value in the
"Type this" column. Thirds and sixtieths need all the digits shown: `0.333333` works
but `0.33` does not.

| Exposure | Type this | | Exposure | Type this |
| --- | --- | --- | --- | --- |
| 1/10000 s | 0.0001 | | 1/30 s | 0.0333333 |
| 1/8000 s | 0.000125 | | 1/25 s | 0.04 |
| 1/6400 s | 0.00015625 | | 1/20 s | 0.05 |
| 1/5000 s | 0.0002 | | 1/15 s | 0.0666667 |
| 1/4000 s | 0.00025 | | 1/13 s | 0.0769231 |
| 1/3200 s | 0.0003125 | | 1/10 s | 0.1 |
| 1/2500 s | 0.0004 | | 1/8 s | 0.125 |
| 1/2000 s | 0.0005 | | 1/6 s | 0.166667 |
| 1/1600 s | 0.000625 | | 1/5 s | 0.2 |
| 1/1250 s | 0.0008 | | 1/4 s | 0.25 |
| 1/1000 s | 0.001 | | 1/3 s | 0.333333 |
| 1/800 s | 0.00125 | | 0.4 s | 0.4 |
| 1/640 s | 0.0015625 | | 0.5 s | 0.5 |
| 1/500 s | 0.002 | | 0.6 s | 0.6 |
| 1/400 s | 0.0025 | | 0.8 s | 0.8 |
| 1/320 s | 0.003125 | | 1, 1.3, 1.6, 2, 2.5, 3.2 s | as written |
| 1/250 s | 0.004 | | 4, 5, 6, 8, 10, 13, 15 s | as written |
| 1/200 s | 0.005 | | 30, 45, 60, 90, 120, 180 s | as written |
| 1/160 s | 0.00625 | | | |
| 1/125 s | 0.008 | | | |
| 1/100 s | 0.01 | | | |
| 1/80 s | 0.0125 | | | |
| 1/60 s | 0.0166667 | | | |
| 1/50 s | 0.02 | | | |
| 1/40 s | 0.025 | | | |

There is nothing between 15 s and 30 s, and 180 s is the longest exposure. The
DWARFLAB app's quick presets start at 1 s; the shorter times are in the firmware
catalogue and work through dwarfAlp.

## Gain

| Setting | Value |
| --- | --- |
| Accepted | 0, 2, 5, then 10 to 240 in steps of 10 |
| Lowest / highest | 0 / 240 |
| Used until you set one | 40 |
| Between steps | Rounded to the nearest accepted value (4 becomes 5, 65 becomes 60) |
| Below 0 or above 240 | Refused with an "invalid value" error |

N.I.N.A. and PINS show gain as a range from 0 to 240. Gains 0 to 30 are below the
DWARFLAB app's astro settings, which start at 40, but the mini applies them.

## What to expect

- **The first frame takes about 10 to 15 s**, even for a short exposure, while the
  mini switches to its astronomy mode. Do not cancel it.
- **Later frames at the same settings come faster.** After the first exposure the
  mini keeps capturing in the background, about one frame a second for short
  exposures, and dwarfAlp hands you the next new frame. The background capture stops
  after 2 minutes without a request (`continuous_astro_idle_timeout_seconds`).
- **Changing the exposure time, gain or filter restarts the capture.** The mini first
  stops the running one, which has taken up to 40 s. Wait for each exposure to finish
  before changing settings.
- **Background frames stay on the mini.** They are saved in
  `/Astronomy/DWARF_RAW_TELE_EXP_<time>_GAIN_<gain>_<date>` folders and are not
  deleted unless `delete_astro_session_after_download` is set. Remove old folders in
  the DWARFLAB app's album now and then.
- **A frame where every pixel reads 4095 is overexposed, not empty.** N.I.N.A. and
  PINS show such an even frame as flat black or grey. In daylight, start around
  0.001 to 0.01 s at gain 0 to 40. The sensor's dark level is about 170, so a frame
  averaging close to that received very little light.

## Choosing settings

| Situation | Starting point |
| --- | --- |
| Daylight test, indoor scene | 0.001 to 0.01 s, gain 0 to 40 |
| Moon | 0.001 to 0.01 s, gain 0 to 40, then adjust |
| Bright stars, focusing | 1 to 5 s, gain 60 to 100 |
| Deep sky, Astro filter | 15 to 60 s, gain 60 to 120 |
| Deep sky, HO filter | 60 to 180 s, gain 100 to 160 |

These are starting points to adjust, not tested recommendations. The longest single
exposure is 180 s; stack many frames for deep-sky targets.

## Verification

Checked on a DWARF mini through PINS on a Raspberry Pi 5 (2026-12-01): exposures of
1 s, 0.05 s, 0.001 s and 0.0008 s, gains 0, 20 and 40 to 200, and the Astro and HO
filters. The mini's FITS headers recorded the requested `EXPTIME` and `GAIN`.

## Dark frames

The filter wheel lists a third position, **Dark**, which closes the light path. Select
it like any filter, or take frames of type DARK in N.I.N.A. or PINS: dwarfAlp then uses
the Dark position by itself and returns to the filter selected before for the next
light frame. Use the same exposure time and gain as the light frames. Checked indoors
on 2026-12-22 (mean level 200, against 2031 with the Astro filter on the same scene).

