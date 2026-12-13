"""Alpaca camera 1: the DWARF wide-angle camera, read from its live video stream.

The wide camera is not driven through the control connection. Its RTSP stream
(``ch1``) keeps running while the telephoto camera exposes, so this device only
reads video: an "exposure" averages the stream's luminance frames over the
requested duration and returns one monochrome 16-bit image. The stream's own
automatic exposure and gain apply; they cannot be set here.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
import structlog
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from .. import __version__
from ..config.settings import Settings
from ..device_profile import get_active_device_profile
from .camera import (
    _IMAGEBYTES_MEDIA_TYPE,
    _encode_image_json,
    _encode_imagebytes,
    _resolve_image_array,
    _wants_imagebytes,
)
from .utils import alpaca_response, bind_request_context, resolve_parameter

router = APIRouter(dependencies=[Depends(bind_request_context)])
logger = structlog.get_logger(__name__)

CAMERA_STATE_IDLE = 0
CAMERA_STATE_EXPOSING = 2
CAMERA_STATE_ERROR = 5

_NOT_IMPLEMENTED = 0x400
_INVALID_VALUE = 0x401
_NOT_CONNECTED = 0x407
_INVALID_OPERATION = 0x40B
_UNSPECIFIED_ERROR = 0x500

# Geometry of the wide stream as the DWARF mini reports it (device state 16405):
# 1920 x 1080 covering 42.65 x 24.45 degrees, about 80 arcseconds per pixel.
STREAM_WIDTH = 1920
STREAM_HEIGHT = 1080
# The wide sensor is not identified by the firmware. 2.9 um is a nominal pixel
# size; with it, a focal length of 7.1 mm reproduces the measured field of view.
NOMINAL_PIXEL_SIZE_UM = 2.9
MIN_EXPOSURE_S = 1.0 / 30.0
MAX_EXPOSURE_S = 60.0
MAX_ADU = 65535
_CONNECT_TIMEOUT_S = 15.0
# An exposure that gets no frames for this long after it should have ended failed.
_STALL_GRACE_S = 10.0

FrameSource = Callable[[threading.Event], Iterator[np.ndarray]]


def _rtsp_frames(url: str) -> FrameSource:
    def source(stop: threading.Event) -> Iterator[np.ndarray]:
        import av  # imported here so simulation and tests need no video stack

        container = av.open(
            url, options={"rtsp_transport": "tcp", "fflags": "nobuffer"}, timeout=10
        )
        try:
            stream = container.streams.video[0]
            stream.thread_type = "AUTO"
            for frame in container.decode(stream):
                if stop.is_set():
                    return
                # The Y plane of the (full-range) YUV stream: 8-bit luminance.
                yield frame.to_ndarray(format="gray")
        finally:
            container.close()

    return source


def _simulated_frames(stop: threading.Event) -> Iterator[np.ndarray]:
    rng = np.random.default_rng(1)
    stars = rng.integers(40, 1000, size=(25, 2))
    while not stop.is_set():
        frame = rng.normal(12.0, 2.0, size=(STREAM_HEIGHT, STREAM_WIDTH))
        for y, x in stars:
            frame[y : y + 3, x : x + 3] += 150.0
        yield np.clip(frame, 0, 255).astype(np.uint8)
        time.sleep(0.02)


@dataclass
class _Exposure:
    duration: float
    started_wall: float
    ends_at: float
    total: np.ndarray | None = None
    frames: int = 0


class WideStreamReader:
    """Read frames on a thread; average them into an image on request."""

    def __init__(self, source: FrameSource, *, label: str) -> None:
        self._source = source
        self._label = label
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._exposure: _Exposure | None = None
        self.frame_count = 0
        self.frame_shape: tuple[int, int] | None = None
        self.last_frame_at: float | None = None
        self.last_error: str | None = None
        self.image: np.ndarray | None = None
        self.image_duration: float | None = None
        self.image_started_wall: float | None = None
        self.image_frames = 0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wide-camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread is not threading.current_thread():
            thread.join(timeout=5.0)
        self._thread = None
        with self._lock:
            self._exposure = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                for frame in self._source(self._stop):
                    self._on_frame(frame)
                    if self._stop.is_set():
                        break
                if not self._stop.is_set():
                    self.last_error = "stream ended"
            except Exception as exc:  # pragma: no cover - depends on the stream
                self.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("wide_camera.stream_error", url=self._label, error=self.last_error)
            # Reconnect after a short pause, unless stopping.
            self._stop.wait(1.0)

    def _on_frame(self, frame: np.ndarray) -> None:
        now = time.monotonic()
        with self._lock:
            self.frame_count += 1
            self.frame_shape = (int(frame.shape[0]), int(frame.shape[1]))
            self.last_frame_at = now
            exposure = self._exposure
            if exposure is None:
                return
            if exposure.total is None or exposure.total.shape != frame.shape:
                exposure.total = np.zeros(frame.shape, dtype=np.uint32)
                exposure.frames = 0
            exposure.total += frame
            exposure.frames += 1
            if now < exposure.ends_at:
                return
            # Mean luminance scaled from 8 to 16 bits; averaging keeps fractions.
            scaled = exposure.total.astype(np.float32) * (256.0 / exposure.frames)
            self.image = np.rint(scaled).astype(np.int32)
            self.image_duration = exposure.duration
            self.image_started_wall = exposure.started_wall
            self.image_frames = exposure.frames
            self._exposure = None

    def begin_exposure(self, duration: float) -> None:
        with self._lock:
            self.image = None
            self._exposure = _Exposure(
                duration=duration,
                started_wall=time.time(),
                ends_at=time.monotonic() + duration,
            )

    def abort_exposure(self) -> None:
        with self._lock:
            self._exposure = None

    @property
    def exposing(self) -> bool:
        return self._exposure is not None

    def exposure_stalled(self) -> bool:
        exposure = self._exposure
        return exposure is not None and time.monotonic() > exposure.ends_at + _STALL_GRACE_S

    def percent_completed(self) -> int:
        exposure = self._exposure
        if exposure is None:
            return 100 if self.image is not None else 0
        remaining = exposure.ends_at - time.monotonic()
        done = 1.0 - remaining / exposure.duration if exposure.duration > 0 else 1.0
        return max(0, min(99, int(100 * done)))


@dataclass
class WideCameraState:
    connected: bool = False
    start_x: int = 0
    start_y: int = 0
    num_x: int = STREAM_WIDTH
    num_y: int = STREAM_HEIGHT
    width: int = STREAM_WIDTH
    height: int = STREAM_HEIGHT


state = WideCameraState()
_settings: Settings | None = None
_reader: WideStreamReader | None = None
_frame_source_override: FrameSource | None = None


def configure_wide_camera(settings: Settings) -> None:
    """Remember the settings and reset the device; called when the app is built."""

    global _settings, state
    shutdown_wide_camera()
    _settings = settings
    state = WideCameraState()


def set_frame_source(source: FrameSource | None) -> None:
    """Replace the video source (tests)."""

    global _frame_source_override
    _frame_source_override = source


def shutdown_wide_camera() -> None:
    global _reader
    if _reader is not None:
        _reader.stop()
        _reader = None
    state.connected = False


def _stream_url() -> str:
    assert _settings is not None
    return f"rtsp://{_settings.dwarf_ap_ip}:{_settings.dwarf_rtsp_port}/ch1/stream0"


def _make_reader() -> WideStreamReader:
    if _frame_source_override is not None:
        return WideStreamReader(_frame_source_override, label="override")
    if _settings is None or _settings.force_simulation:
        return WideStreamReader(_simulated_frames, label="simulation")
    url = _stream_url()
    return WideStreamReader(_rtsp_frames(url), label=url)


def _not_connected():
    return alpaca_response(error_number=_NOT_CONNECTED, error_message="Wide camera not connected")


def _not_implemented(what: str):
    return alpaca_response(
        error_number=_NOT_IMPLEMENTED,
        error_message=f"{what} is not available on the wide camera",
    )


def _name() -> str:
    return f"{get_active_device_profile().display_name} Wide Camera"


def _static(path: str, value_factory: Callable[[], object]) -> None:
    def endpoint():
        return alpaca_response(value=value_factory())

    router.add_api_route(path, endpoint, methods=["GET"])


def _unsupported(path: str, what: str, methods: tuple[str, ...] = ("GET",)) -> None:
    def endpoint():
        return _not_implemented(what)

    router.add_api_route(path, endpoint, methods=list(methods))


_static("/description", lambda: f"{_name()} (live video stream, luminance)")
_static("/name", _name)
_static("/driverversion", lambda: __version__)
_static("/driverinfo", lambda: "DWARF Alpaca Wide Camera Driver (video stream)")
_static("/interfaceversion", lambda: 2)
_static("/supportedactions", lambda: [])
_static("/canabortexposure", lambda: True)
_static("/canstopexposure", lambda: False)
_static("/canpulseguide", lambda: False)
_static("/ispulseguiding", lambda: False)
_static("/canasymmetricbin", lambda: False)
_static("/canfastreadout", lambda: False)
_static("/cangetcoolerpower", lambda: False)
_static("/cansetccdtemperature", lambda: False)
_static("/hasshutter", lambda: False)
_static("/cameraxsize", lambda: state.width)
_static("/cameraysize", lambda: state.height)
_static("/maxbinx", lambda: 1)
_static("/maxbiny", lambda: 1)
_static("/binx", lambda: 1)
_static("/biny", lambda: 1)
_static("/pixelsizex", lambda: NOMINAL_PIXEL_SIZE_UM)
_static("/pixelsizey", lambda: NOMINAL_PIXEL_SIZE_UM)
_static("/exposuremax", lambda: MAX_EXPOSURE_S)
_static("/exposuremin", lambda: MIN_EXPOSURE_S)
_static("/exposureresolution", lambda: MIN_EXPOSURE_S)
_static("/readoutmode", lambda: 0)
_static("/readoutmodes", lambda: ["Video stream"])
_static("/sensortype", lambda: 0)  # monochrome: the stream's luminance
_static("/sensorname", lambda: "")
_static("/maxadu", lambda: MAX_ADU)
_static("/bayeroffsetx", lambda: 0)
_static("/bayeroffsety", lambda: 0)
_static("/cooleron", lambda: False)
_static("/numx", lambda: state.num_x)
_static("/numy", lambda: state.num_y)
_static("/startx", lambda: state.start_x)
_static("/starty", lambda: state.start_y)

_unsupported("/gain", "Gain", ("GET", "PUT"))
_unsupported("/gainmin", "Gain")
_unsupported("/gainmax", "Gain")
_unsupported("/gains", "Gain")
_unsupported("/offset", "Offset", ("GET", "PUT"))
_unsupported("/offsetmin", "Offset")
_unsupported("/offsetmax", "Offset")
_unsupported("/offsets", "Offset")
_unsupported("/electronsperadu", "ElectronsPerADU")
_unsupported("/fullwellcapacity", "FullWellCapacity")
_unsupported("/ccdtemperature", "CCDTemperature")
_unsupported("/heatsinktemperature", "HeatSinkTemperature")
_unsupported("/coolerpower", "CoolerPower")
_unsupported("/setccdtemperature", "SetCCDTemperature", ("GET", "PUT"))
_unsupported("/stopexposure", "StopExposure", ("PUT",))
_unsupported("/pulseguide", "PulseGuide", ("PUT",))
_unsupported("/fastreadout", "FastReadout", ("GET", "PUT"))


@router.put("/cooleron")
def put_cooler_on():
    return _not_implemented("Cooler")


@router.put("/readoutmode")
async def put_readout_mode(request: Request, ReadoutMode: int | None = Query(None)):
    value = await resolve_parameter(request, "ReadoutMode", int, ReadoutMode)
    if value != 0:
        return alpaca_response(error_number=_INVALID_VALUE, error_message="Only readout mode 0")
    return alpaca_response()


async def _put_bin(request: Request, name: str, query_value: int | None):
    value = await resolve_parameter(request, name, int, query_value)
    if value != 1:
        return alpaca_response(
            error_number=_INVALID_VALUE, error_message="The wide camera supports binning 1 only"
        )
    return alpaca_response()


@router.put("/binx")
async def put_bin_x(request: Request, BinX: int | None = Query(None)):
    return await _put_bin(request, "BinX", BinX)


@router.put("/biny")
async def put_bin_y(request: Request, BinY: int | None = Query(None)):
    return await _put_bin(request, "BinY", BinY)


async def _put_frame_value(
    request: Request, name: str, query_value: int | None, attribute: str, minimum: int, limit: int
):
    value = await resolve_parameter(request, name, int, query_value)
    if value < minimum or value > limit:
        return alpaca_response(
            error_number=_INVALID_VALUE,
            error_message=f"{name} must be between {minimum} and {limit}",
        )
    setattr(state, attribute, value)
    return alpaca_response()


@router.put("/numx")
async def put_num_x(request: Request, NumX: int | None = Query(None)):
    return await _put_frame_value(request, "NumX", NumX, "num_x", 1, state.width)


@router.put("/numy")
async def put_num_y(request: Request, NumY: int | None = Query(None)):
    return await _put_frame_value(request, "NumY", NumY, "num_y", 1, state.height)


@router.put("/startx")
async def put_start_x(request: Request, StartX: int | None = Query(None)):
    return await _put_frame_value(request, "StartX", StartX, "start_x", 0, state.width - 1)


@router.put("/starty")
async def put_start_y(request: Request, StartY: int | None = Query(None)):
    return await _put_frame_value(request, "StartY", StartY, "start_y", 0, state.height - 1)


@router.get("/connected")
def get_connected():
    return alpaca_response(value=state.connected)


@router.put("/connected")
async def put_connected(request: Request, Connected: bool | None = Query(None)):
    global _reader
    value = await resolve_parameter(request, "Connected", bool, Connected)
    if not value:
        if state.connected:
            await asyncio.to_thread(shutdown_wide_camera)
            logger.info("alpaca.wide_camera.disconnected")
        return alpaca_response()
    if state.connected and _reader is not None:
        return alpaca_response()
    reader = _make_reader()
    reader.start()
    deadline = time.monotonic() + _CONNECT_TIMEOUT_S
    while reader.frame_count == 0 and time.monotonic() < deadline:
        await asyncio.sleep(0.1)
    if reader.frame_count == 0:
        await asyncio.to_thread(reader.stop)
        detail = reader.last_error or "no video frames arrived"
        logger.warning("alpaca.wide_camera.connect_failed", error=detail)
        return alpaca_response(
            error_number=_UNSPECIFIED_ERROR,
            error_message=f"The DWARF wide camera stream could not be read: {detail}",
        )
    _reader = reader
    if reader.frame_shape is not None and reader.frame_shape != (state.height, state.width):
        state.height, state.width = reader.frame_shape
        state.start_x = state.start_y = 0
        state.num_x, state.num_y = state.width, state.height
    state.connected = True
    logger.info("alpaca.wide_camera.connected", width=state.width, height=state.height)
    return alpaca_response()


def _connected_reader() -> WideStreamReader | None:
    return _reader if state.connected else None


@router.get("/camerastate")
def get_camera_state():
    reader = _connected_reader()
    if reader is None:
        return alpaca_response(value=CAMERA_STATE_IDLE)
    if reader.exposure_stalled():
        return alpaca_response(value=CAMERA_STATE_ERROR)
    return alpaca_response(value=CAMERA_STATE_EXPOSING if reader.exposing else CAMERA_STATE_IDLE)


@router.put("/startexposure")
async def start_exposure(
    request: Request,
    Duration: float | None = Query(None),
    Light: bool | None = Query(None),
):
    reader = _connected_reader()
    if reader is None:
        return _not_connected()
    duration = await resolve_parameter(request, "Duration", float, Duration)
    await resolve_parameter(request, "Light", bool, Light)
    if duration < 0.0 or duration > MAX_EXPOSURE_S:
        return alpaca_response(
            error_number=_INVALID_VALUE,
            error_message=f"Duration must be between 0 and {MAX_EXPOSURE_S:g} s",
        )
    if state.start_x + state.num_x > state.width or state.start_y + state.num_y > state.height:
        return alpaca_response(
            error_number=_INVALID_VALUE, error_message="The subframe extends past the sensor"
        )
    if reader.exposing and not reader.exposure_stalled():
        return alpaca_response(
            error_number=_INVALID_OPERATION, error_message="An exposure is already in progress"
        )
    reader.begin_exposure(duration)
    return alpaca_response()


@router.put("/abortexposure")
def abort_exposure():
    reader = _connected_reader()
    if reader is None:
        return _not_connected()
    reader.abort_exposure()
    return alpaca_response()


@router.get("/imageready")
def get_image_ready():
    reader = _connected_reader()
    if reader is None:
        return alpaca_response(value=False)
    if reader.exposure_stalled():
        return alpaca_response(
            error_number=_UNSPECIFIED_ERROR,
            error_message=(
                "Exposure failed: the wide camera stream stopped"
                + (f" ({reader.last_error})" if reader.last_error else "")
            ),
        )
    return alpaca_response(value=reader.image is not None)


@router.get("/percentcompleted")
def get_percent_completed():
    reader = _connected_reader()
    return alpaca_response(value=reader.percent_completed() if reader else 0)


@router.get("/lastexposureduration")
def get_last_exposure_duration():
    reader = _connected_reader()
    if reader is None or reader.image_duration is None:
        return alpaca_response(error_number=_INVALID_OPERATION, error_message="No image taken yet")
    return alpaca_response(value=reader.image_duration)


@router.get("/lastexposurestarttime")
def get_last_exposure_start_time():
    reader = _connected_reader()
    if reader is None or reader.image_started_wall is None:
        return alpaca_response(error_number=_INVALID_OPERATION, error_message="No image taken yet")
    started = datetime.fromtimestamp(reader.image_started_wall, tz=timezone.utc)
    return alpaca_response(value=started.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3])


async def _image_response(request: Request) -> Response | dict:
    reader = _connected_reader()
    if reader is None:
        return _not_connected()
    image = reader.image
    if image is None:
        return alpaca_response(error_number=_INVALID_OPERATION, error_message="Image not ready")
    image = image[
        state.start_y : state.start_y + state.num_y, state.start_x : state.start_x + state.num_x
    ]
    processed, type_code = _resolve_image_array(image)
    envelope = alpaca_response()
    if _wants_imagebytes(request):
        body = await asyncio.to_thread(
            _encode_imagebytes,
            processed,
            type_code,
            int(envelope.get("ClientTransactionID", 0)),
            int(envelope.get("ServerTransactionID", 0)),
        )
        return Response(content=body, media_type=_IMAGEBYTES_MEDIA_TYPE)
    body = await asyncio.to_thread(_encode_image_json, envelope, processed, type_code)
    return Response(content=body, media_type="application/json")


@router.get("/imagearray")
async def get_image_array(request: Request):
    return await _image_response(request)


@router.get("/imagearrayvariant")
async def get_image_array_variant(request: Request):
    return await _image_response(request)
