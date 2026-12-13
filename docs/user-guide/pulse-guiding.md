# Guide pulses (experimental)

Status: experimental. Measured and tested indoors with a DWARF mini; not yet tested on
the night sky.

The DWARF has no guide command. dwarfAlp can still accept ASCOM `PulseGuide` on the
telescope by turning each pulse into a slow joystick move that it stops after the
requested time. This lets guiders such as PHD2 or the PINS Native Guider, and
dithering, move the mount. It is off by default:

```yaml
pulse_guide_enabled: true
# Speed of a pulse on the MoveAxis scale. 0.03 is about 52 arcsec/s on a DWARF mini.
# pulse_guide_joystick_rate: 0.03
```

With it on, the telescope reports `CanPulseGuide` true and a guide rate of
`pulse_guide_joystick_rate x 0.48` degrees per second.

## Behaviour

- North and south move one motor axis, east and west the other. On a DWARF in alt-az
  mode these are altitude and azimuth, not declination and right ascension; the
  guider's calibration works out the directions, and needs repeating after large
  moves across the sky.
- Pulses on both axes may overlap. A pulse of 0 ms stops that axis. `AbortSlew` stops
  all pulses. The longest pulse is 10 s.
- A pulse does not end a capture that is in progress.

## Measurements (DWARF mini, 2026-12-12)

Measured with the wide camera against a fixed indoor scene:

| Joystick vector length | MoveAxis rate | Speed |
| --- | --- | --- |
| 0.0033 | 0.1 | about 177 arcsec/s |
| 0.001 | 0.03 | about 52 arcsec/s |
| 0.00033 | 0.01 | about 12 arcsec/s |
| 0.0001 and below | 0.003 | no movement |

Moves out and back matched to within the measurement noise (about 2 arcseconds).
Start and stop each take a command round trip, so very short pulses are less exact
than long ones; a slow rate with longer pulses is more repeatable.

## Limits

- With the [wide camera](wide-camera.md) as the guide camera, one pixel is about 80
  arcseconds, so only large drift can be seen. Expect dithering and coarse correction,
  not fine guiding at the telephoto scale.
- The speeds above are for the DWARF mini. Other models are not measured.
