import asyncio

import pytest

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.dwarf.session import DwarfSession


def _session(**overrides) -> DwarfSession:
    settings = Settings(
        force_simulation=True,
        dwarf_device_model="dwarfmini",
        dwarf_ap_ip="10.42.0.80",
        **overrides,
    )
    return DwarfSession(settings)


def _hosts(session: DwarfSession) -> tuple[str, str, str]:
    return (session._ws_client.uri, session._http_client.host, session._ftp_client.host)


@pytest.mark.asyncio
async def test_link_stays_on_wifi_without_usb_address(monkeypatch):
    session = _session()

    async def fail(host):  # pragma: no cover - must not be called
        raise AssertionError("no probe expected")

    monkeypatch.setattr(session, "_device_host_reachable", fail)
    await session._select_device_host()

    assert session._device_link == "wifi"
    assert _hosts(session) == ("ws://10.42.0.80:9900/", "10.42.0.80", "10.42.0.80")


@pytest.mark.asyncio
async def test_link_prefers_usb_and_falls_back_to_wifi(monkeypatch):
    session = _session(dwarf_usb_ip="10.10.10.1")
    reachable = {"value": True}
    probed: list[str] = []

    async def probe(host):
        probed.append(host)
        return reachable["value"]

    monkeypatch.setattr(session, "_device_host_reachable", probe)

    await session._select_device_host()
    assert session._device_link == "usb"
    assert _hosts(session) == ("ws://10.10.10.1:9900/", "10.10.10.1", "10.10.10.1")

    reachable["value"] = False
    await session._select_device_host()
    assert session._device_link == "wifi"
    assert _hosts(session) == ("ws://10.42.0.80:9900/", "10.42.0.80", "10.42.0.80")

    reachable["value"] = True
    await session._select_device_host()
    assert session._device_link == "usb"
    assert probed == ["10.10.10.1"] * 3
    # The device keeps its identity (calibration, logs) under the Wi-Fi address.
    assert session.settings.dwarf_ap_ip == "10.42.0.80"


@pytest.mark.asyncio
async def test_link_selected_before_websocket_connect(monkeypatch):
    session = _session(dwarf_usb_ip="10.10.10.1")
    session.simulation = False
    seen: list[str] = []

    async def probe(host):
        return True

    async def connect():
        seen.append(session._ws_client.uri)
        raise OSError("stop here")

    monkeypatch.setattr(session, "_device_host_reachable", probe)
    monkeypatch.setattr(session._ws_client, "connect", connect)

    with pytest.raises(OSError):
        await session._ensure_ws()

    assert seen == ["ws://10.10.10.1:9900/"]


@pytest.mark.asyncio
async def test_device_host_probe_against_local_socket():
    server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    session = _session(dwarf_ws_port=port, dwarf_usb_probe_timeout_seconds=0.5)
    try:
        assert await session._device_host_reachable("127.0.0.1") is True
    finally:
        server.close()
        await server.wait_closed()
    assert await session._device_host_reachable("127.0.0.1") is False


@pytest.mark.asyncio
async def test_link_watch_falls_back_after_two_misses(monkeypatch):
    session = _session(dwarf_usb_ip="10.10.10.1", dwarf_usb_watch_interval_seconds=0.01)
    answers = iter([True, True, False, True, False, False])
    closed: list[bool] = []

    async def probe(host):
        return next(answers)

    async def close():
        closed.append(True)

    monkeypatch.setattr(session, "_device_host_reachable", probe)
    monkeypatch.setattr(session._ws_client, "close", close)

    await session._select_device_host()
    assert session._device_link == "usb"
    session.simulation = False
    session._ensure_link_watch_task()
    await asyncio.wait_for(session._link_watch_task, timeout=2.0)

    assert session._device_link == "wifi"
    assert _hosts(session) == ("ws://10.42.0.80:9900/", "10.42.0.80", "10.42.0.80")
    assert closed == [True]


@pytest.mark.asyncio
async def test_link_watch_not_started_on_wifi():
    session = _session(dwarf_usb_ip="10.10.10.1")
    session.simulation = False
    session._ensure_link_watch_task()
    assert session._link_watch_task is None
