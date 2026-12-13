# Wide camera (Alpaca camera 1)

Status: experimental. Verified with a DWARF mini indoors; not yet tested on the night sky.

dwarfAlp can offer the DWARF's wide-angle camera as a second Alpaca camera, listed as
`<model> Wide Camera` with device number 1. It is off by default. Turn it on with

```yaml
wide_camera_enabled: true
```

in the settings file (or `DWARF_ALPACA_WIDE_CAMERA_ENABLED=true`), then restart the
server and scan for Alpaca devices again.

## How it works

The wide camera is read from the DWARF's live video stream
(`rtsp://<dwarf_ap_ip>:554/ch1/stream0`), not through the control connection. The
stream keeps running while the telephoto camera exposes, so both cameras can be used
at the same time, and connecting the wide camera does not need the telescope, focuser
or main camera to be connected.

An exposure averages the luminance of every video frame that arrives during the
requested time and returns one monochrome image scaled to 16 bits (0 to 65535).
Averaging lowers noise; it does not make the stream more sensitive, because each
video frame keeps the short exposure the DWARF chose.

| Property | Value |
| --- | --- |
| Image size | 1920 x 1080 (taken from the stream) |
| Sensor type | Monochrome (luminance of the colour stream) |
| Exposure | 1/30 s (one frame) to 60 s |
| Binning | 1 only |
| Subframes | Supported (`StartX`, `StartY`, `NumX`, `NumY`) |
| Gain, offset, temperature, cooler | Not available |
| Pulse guiding | Not available |

## Image scale

On the DWARF mini the stream covers 42.65 x 24.45 degrees, about 80 arcseconds per
pixel. The firmware does not identify the wide sensor, so the pixel size reported to
Alpaca clients, 2.9 um, is nominal. Enter a focal length of 7.1 mm in software that
computes the scale from pixel size and focal length.

The telephoto camera of the mini is about 4 arcseconds per pixel in its stream, so one
wide pixel spans roughly 20 telephoto pixels. The wide camera is suited to framing and
to watching for large drift, not to fine guiding of the telephoto camera.

## Limits

- Exposure time and gain of the stream are chosen by the DWARF and cannot be set.
- The image is compressed 8-bit video, not raw sensor data.
- Decoding the stream uses CPU for as long as the camera is connected.
- A guider can only correct the mount when [guide pulses](pulse-guiding.md) are turned
  on; the DWARF itself has no guide command.
