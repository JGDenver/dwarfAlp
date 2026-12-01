import asyncio
import socket
import sys

import pytest
from structlog.testing import capture_logs

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.discovery import (
    DEVICE_LIST,
    DiscoveryService,
    _open_shared_discovery_socket,
    _resolve_discovery_interface,
    build_discovery_payload,
)


def test_discovery_payload_lists_all_devices():
    settings = Settings()
    payload = build_discovery_payload(settings, "192.168.1.100")

    assert payload["DeviceCount"] == len(DEVICE_LIST)
    assert payload["Devices"] == DEVICE_LIST
    assert payload["DeviceList"] == DEVICE_LIST
    assert payload["AlpacaPort"] == settings.http_port

    device_types = {device["DeviceType"] for device in payload["Devices"]}
    assert device_types == {"Telescope", "Camera", "Focuser", "FilterWheel"}

    assert payload["ServerUrl"] == "http://192.168.1.100:11111"


def test_discovery_payload_uses_mini_model_labels():
    settings = Settings(dwarf_device_model="dwarfmini")
    payload = build_discovery_payload(settings, "192.168.1.100")

    assert payload["ServerName"] == "DWARF mini Alpaca Server"
    assert payload["ServerID"].startswith("DWARFmini")
    assert all("DWARF mini" in device["DeviceName"] for device in payload["Devices"])


def test_discovery_binds_to_advertised_lan_interface(monkeypatch):
    monkeypatch.setattr("dwarf_alpaca.discovery.sys.platform", "win32")
    settings = Settings(
        discovery_interface="0.0.0.0",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings) == "192.168.1.42"


def test_discovery_binds_to_wildcard_off_windows(monkeypatch):
    # Linux only delivers broadcast discovery requests to wildcard-bound sockets.
    monkeypatch.setattr("dwarf_alpaca.discovery.sys.platform", "linux")
    settings = Settings(
        discovery_interface="0.0.0.0",
        http_advertise_host="192.168.1.42",
    )

    assert _resolve_discovery_interface(settings) == "0.0.0.0"


def test_explicit_discovery_interface_is_kept_off_windows(monkeypatch):
    monkeypatch.setattr("dwarf_alpaca.discovery.sys.platform", "linux")
    settings = Settings(discovery_interface="10.0.0.5")

    assert _resolve_discovery_interface(settings) == "10.0.0.5"


@pytest.mark.skipif(sys.platform.startswith("win"), reason="port sharing is POSIX-only")
def test_discovery_port_can_be_shared_with_another_alpaca_server():
    # PINS answers Alpaca discovery on the same Pi, so both must bind the port.
    first = _open_shared_discovery_socket("127.0.0.1", 0)
    try:
        port = first.getsockname()[1]
        second = _open_shared_discovery_socket("127.0.0.1", port)
        second.close()
    finally:
        first.close()


def test_discovery_bind_failure_is_logged_not_silent():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    try:
        port = blocker.getsockname()[1]
        settings = Settings(discovery_interface="127.0.0.1", discovery_port=port)
        with capture_logs() as logs:
            asyncio.run(DiscoveryService(settings)._serve())
    finally:
        blocker.close()

    assert [entry["event"] for entry in logs] == ["discovery.failed"]
    assert logs[0]["port"] == port
