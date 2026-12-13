"""Alpaca camera 1: the wide-angle camera read from its video stream."""

from __future__ import annotations

import struct
import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from dwarf_alpaca import device_profile
from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.devices import wide_camera
from dwarf_alpaca.discovery import build_discovery_payload
from dwarf_alpaca.server import build_app

BASE = "/api/v1/camera/1"


@pytest.fixture
def client():
    saved = (device_profile._active_model_id, device_profile._wide_camera_enabled)
    app = build_app(
        Settings(force_simulation=True, dwarf_device_model="dwarfmini", wide_camera_enabled=True)
    )
    with TestClient(app) as test_client:
        yield test_client
    wide_camera.set_frame_source(None)
    wide_camera.shutdown_wide_camera()
    device_profile._active_model_id, device_profile._wide_camera_enabled = saved


def _payload(response):
    assert response.status_code == 200
    return response.json()


def _value(response):
    payload = _payload(response)
    assert payload["ErrorNumber"] == 0, payload
    return payload.get("Value")


def _expose(client, duration=0.1):
    assert (
        _payload(client.put(f"{BASE}/startexposure", data={"Duration": duration, "Light": True}))[
            "ErrorNumber"
        ]
        == 0
    )
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if _value(client.get(f"{BASE}/imageready")):
            return
        time.sleep(0.02)
    raise AssertionError("image never became ready")


def test_disabled_by_default():
    saved = (device_profile._active_model_id, device_profile._wide_camera_enabled)
    try:
        settings = Settings(force_simulation=True, dwarf_device_model="dwarfmini")
        client = TestClient(build_app(settings))
        devices = _value(client.get("/management/v1/configureddevices"))
        assert [d["DeviceNumber"] for d in devices if d["DeviceType"] == "Camera"] == [0]
        assert client.get(f"{BASE}/connected").status_code == 404
        payload = build_discovery_payload(settings, advertised_host="127.0.0.1")
        assert all(d["DeviceNumber"] == 0 for d in payload["Devices"])
    finally:
        device_profile._active_model_id, device_profile._wide_camera_enabled = saved


def test_listed_as_camera_one(client):
    devices = _value(client.get("/management/v1/configureddevices"))
    wide = [d for d in devices if d["DeviceType"] == "Camera" and d["DeviceNumber"] == 1]
    assert wide == [
        {
            "DeviceName": "DWARF mini Wide Camera",
            "DeviceType": "Camera",
            "DeviceNumber": 1,
            "UniqueID": "DWARFmini-WideCamera",
        }
    ]
    settings = Settings(
        force_simulation=True, dwarf_device_model="dwarfmini", wide_camera_enabled=True
    )
    payload = build_discovery_payload(settings, advertised_host="127.0.0.1")
    assert wide[0] in payload["Devices"]
    assert payload["DeviceCount"] == len(payload["Devices"])


def test_requires_connection(client):
    assert _value(client.get(f"{BASE}/connected")) is False
    payload = _payload(client.put(f"{BASE}/startexposure", data={"Duration": 1, "Light": True}))
    assert payload["ErrorNumber"] == 0x407


def test_exposure_returns_full_frame(client):
    _payload(client.put(f"{BASE}/connected", data={"Connected": True}))
    assert _value(client.get(f"{BASE}/connected")) is True
    assert _value(client.get(f"{BASE}/cameraxsize")) == 1920
    assert _value(client.get(f"{BASE}/cameraysize")) == 1080
    assert _value(client.get(f"{BASE}/sensortype")) == 0
    assert _value(client.get(f"{BASE}/camerastate")) == 0

    _expose(client)
    assert _value(client.get(f"{BASE}/lastexposureduration")) == pytest.approx(0.1)
    assert _value(client.get(f"{BASE}/percentcompleted")) == 100

    response = client.get(f"{BASE}/imagearray", headers={"Accept": "application/imagebytes"})
    assert response.status_code == 200
    header = struct.unpack("<iiIIiiiiiii", response.content[:44])
    assert header[1] == 0  # ErrorNumber
    assert header[5] == 2  # Int32
    assert header[7:11] == (2, 1920, 1080, 0)  # rank, width, height
    pixels = np.frombuffer(response.content[44:], dtype="<i4")
    assert pixels.size == 1920 * 1080
    assert 0 <= pixels.min() and pixels.max() <= 65535
    assert pixels.max() > 20000  # the simulated stars, scaled to 16 bits

    _payload(client.put(f"{BASE}/connected", data={"Connected": False}))
    assert _value(client.get(f"{BASE}/connected")) is False


def test_exposure_averages_frames_and_crops(client):
    values = iter([10, 20, 30, 40])

    def source(stop: threading.Event):
        level = 10
        while not stop.is_set():
            level = next(values, level)
            frame = np.full((1080, 1920), level, dtype=np.uint8)
            frame[100, 200] = 255
            yield frame
            time.sleep(0.01)

    wide_camera.set_frame_source(source)
    _payload(client.put(f"{BASE}/connected", data={"Connected": True}))
    _payload(client.put(f"{BASE}/startx", data={"StartX": 190}))
    _payload(client.put(f"{BASE}/starty", data={"StartY": 95}))
    _payload(client.put(f"{BASE}/numx", data={"NumX": 20}))
    _payload(client.put(f"{BASE}/numy", data={"NumY": 10}))
    _expose(client, duration=0.2)

    payload = _payload(client.get(f"{BASE}/imagearray"))
    assert payload["Rank"] == 2 and payload["Dimensions"] == [20, 10]
    image = np.array(payload["Value"])  # ASCOM order: [x][y]
    assert image[10, 5] == 255 * 256  # pixel (200, 100) inside the subframe
    background = image[0, 0]
    # An average of several 8-bit levels, scaled by 256: finer than one 8-bit step.
    assert 10 * 256 <= background <= 40 * 256


def test_rejects_bad_values(client):
    _payload(client.put(f"{BASE}/connected", data={"Connected": True}))
    assert _payload(client.put(f"{BASE}/binx", data={"BinX": 2}))["ErrorNumber"] == 0x401
    assert _payload(client.put(f"{BASE}/numx", data={"NumX": 5000}))["ErrorNumber"] == 0x401
    assert (
        _payload(client.put(f"{BASE}/startexposure", data={"Duration": 600, "Light": True}))[
            "ErrorNumber"
        ]
        == 0x401
    )
    assert _payload(client.get(f"{BASE}/gain"))["ErrorNumber"] == 0x400
    assert _payload(client.get(f"{BASE}/imagearray"))["ErrorNumber"] == 0x40B


def test_stream_that_never_starts_fails_connect(client, monkeypatch):
    def source(stop: threading.Event):
        raise OSError("connection refused")
        yield  # pragma: no cover

    monkeypatch.setattr(wide_camera, "_CONNECT_TIMEOUT_S", 0.3)
    wide_camera.set_frame_source(source)
    payload = _payload(client.put(f"{BASE}/connected", data={"Connected": True}))
    assert payload["ErrorNumber"] == 0x500
    assert "connection refused" in payload["ErrorMessage"]
    assert _value(client.get(f"{BASE}/connected")) is False
