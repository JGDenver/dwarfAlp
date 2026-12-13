"""Guide pulses on the telescope, emulated with slow joystick moves."""

from __future__ import annotations

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.devices import telescope
from dwarf_alpaca.dwarf.session import get_session
from dwarf_alpaca.server import build_app

BASE = "/api/v1/telescope/0"


@pytest.fixture
def rig(monkeypatch):
    app = build_app(
        Settings(force_simulation=True, dwarf_device_model="dwarfmini", pulse_guide_enabled=True)
    )
    vectors: list[tuple[float, float]] = []
    with TestClient(app) as client:
        session = client.portal.call(get_session)

        async def record(rate_x: float, rate_y: float) -> None:
            vectors.append((rate_x, rate_y))

        monkeypatch.setattr(session, "telescope_guide_vector", record)
        assert client.put(f"{BASE}/connected", data={"Connected": True}).status_code == 200
        yield client, vectors
        client.put(f"{BASE}/abortslew")
        client.put(f"{BASE}/connected", data={"Connected": False})
    telescope._pulse_rates.update({0: 0.0, 1: 0.0})


def _payload(response):
    assert response.status_code == 200
    return response.json()


def _wait_idle(client, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _payload(client.get(f"{BASE}/ispulseguiding"))["Value"] is False:
            return
        time.sleep(0.01)
    raise AssertionError("pulse never ended")


def test_disabled_by_default():
    client = TestClient(build_app(Settings(force_simulation=True, dwarf_device_model="dwarfmini")))
    assert _payload(client.get(f"{BASE}/canpulseguide"))["Value"] is False
    payload = _payload(client.put(f"{BASE}/pulseguide", data={"Direction": 0, "Duration": 100}))
    assert payload["ErrorNumber"] == 0x400


def test_reports_capability_and_guide_rate(rig):
    client, _ = rig
    assert _payload(client.get(f"{BASE}/canpulseguide"))["Value"] is True
    for name in ("guideratedeclination", "guideraterightascension"):
        assert _payload(client.get(f"{BASE}/{name}"))["Value"] == pytest.approx(0.03 * 0.48)


@pytest.mark.parametrize(
    ("direction", "expected"),
    [(0, (0.0, 0.03)), (1, (0.0, -0.03)), (2, (0.03, 0.0)), (3, (-0.03, 0.0))],
)
def test_pulse_moves_then_stops(rig, direction, expected):
    client, vectors = rig
    started = time.monotonic()
    payload = _payload(
        client.put(f"{BASE}/pulseguide", data={"Direction": direction, "Duration": 150})
    )
    assert payload["ErrorNumber"] == 0
    assert _payload(client.get(f"{BASE}/ispulseguiding"))["Value"] is True
    _wait_idle(client)
    assert time.monotonic() - started >= 0.14
    assert vectors == [expected, (0.0, 0.0)]


def test_two_axes_overlap(rig):
    client, vectors = rig
    _payload(client.put(f"{BASE}/pulseguide", data={"Direction": 2, "Duration": 300}))
    _payload(client.put(f"{BASE}/pulseguide", data={"Direction": 0, "Duration": 100}))
    _wait_idle(client)
    assert vectors == [(0.03, 0.0), (0.03, 0.03), (0.03, 0.0), (0.0, 0.0)]


def test_abort_stops_pulse(rig):
    client, vectors = rig
    _payload(client.put(f"{BASE}/pulseguide", data={"Direction": 3, "Duration": 5000}))
    assert _payload(client.put(f"{BASE}/abortslew"))["ErrorNumber"] == 0
    assert _payload(client.get(f"{BASE}/ispulseguiding"))["Value"] is False
    assert vectors[0] == (-0.03, 0.0) and vectors[-1] == (0.0, 0.0)


def test_rejects_bad_requests(rig):
    client, vectors = rig
    assert (
        _payload(client.put(f"{BASE}/pulseguide", data={"Direction": 7, "Duration": 100}))[
            "ErrorNumber"
        ]
        == 0x401
    )
    assert (
        _payload(client.put(f"{BASE}/pulseguide", data={"Direction": 0, "Duration": 60000}))[
            "ErrorNumber"
        ]
        == 0x401
    )
    assert vectors == []


def test_session_sends_slow_vector_without_minimum():
    from dwarf_alpaca.dwarf.session import DwarfSession

    sent = []

    class Probe(DwarfSession):
        def __init__(self):
            self._axis_direction_polarity = {0: 1, 1: 1}
            self._joystick_active = False

        simulation = False

        async def _ensure_ws(self):
            return None

        async def _send_and_check(self, module, command, request, **_):
            sent.append((command, request))

    probe = Probe()
    asyncio.run(probe.telescope_guide_vector(0.0, -0.03))
    asyncio.run(probe.telescope_guide_vector(0.0, 0.0))
    (start_cmd, start), (stop_cmd, _) = sent
    assert start.vector_length == pytest.approx(0.001)
    assert start.vector_angle == pytest.approx(270.0)
    assert start_cmd != stop_cmd
    assert probe._joystick_active is False
