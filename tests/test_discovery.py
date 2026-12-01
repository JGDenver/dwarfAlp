from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.discovery import (
    DEVICE_LIST,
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
