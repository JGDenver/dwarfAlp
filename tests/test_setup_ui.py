from fastapi.testclient import TestClient

from dwarf_alpaca import setup_ui
from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.config.yaml_loader import load_yaml_settings
from dwarf_alpaca.server import build_app

_FILE = """# header comment
dwarf_device_model: dwarfmini

# The DWARF's address.
dwarf_ap_ip: 10.42.0.80
# site_latitude: 52.52
# timezone_name: Europe/Berlin
wide_camera_enabled: true
"""


def _client(tmp_path, text=_FILE):
    path = tmp_path / "settings.yaml"
    path.write_text(text, encoding="utf-8")
    settings = load_yaml_settings(Settings(force_simulation=True), path)
    return TestClient(build_app(settings, str(path))), path


def test_update_yaml_text_keeps_comments_and_other_lines():
    out = setup_ui.update_yaml_text(
        _FILE,
        {
            "dwarf_ap_ip": "192.168.1.50",
            "dwarf_usb_ip": "10.10.10.1",
            "site_latitude": 33.75,
            "wide_camera_enabled": None,
        },
    )
    assert "# header comment" in out
    assert "# The DWARF's address.\ndwarf_ap_ip: 192.168.1.50\n" in out
    assert "site_latitude: 33.75\n" in out and "# site_latitude" not in out
    assert "# wide_camera_enabled: true\n" in out
    assert out.endswith("\ndwarf_usb_ip: 10.10.10.1\n")
    assert "# timezone_name: Europe/Berlin" in out


def test_setup_page_and_state(tmp_path):
    client, path = _client(tmp_path)
    page = client.get("/setup")
    assert page.status_code == 200 and "dwarfAlp setup" in page.text

    state = client.get("/setup/api/state").json()
    assert state["configPath"] == str(path)
    assert state["writable"] is True and state["restartPending"] is False
    values = {f["key"]: f["value"] for f in state["fields"]}
    assert values["dwarf_ap_ip"] == "10.42.0.80"
    assert values["dwarf_usb_ip"] is None
    assert values["wide_camera_enabled"] is True
    assert state["status"]["link"]["connected"] is False
    assert state["status"]["usb"]["reachable"] is None


def test_setup_save_writes_file_and_reports_pending(tmp_path):
    client, path = _client(tmp_path)
    res = client.post(
        "/setup/api/save",
        json={"values": {"dwarf_ap_ip": " 192.168.1.50 ", "dwarf_usb_ip": "10.10.10.1",
                         "site_latitude": "", "pulse_guide_enabled": True}},
    ).json()
    assert res == {"saved": True, "errors": {}}

    loaded = load_yaml_settings(Settings(), path)
    assert loaded.dwarf_ap_ip == "192.168.1.50"
    assert loaded.dwarf_usb_ip == "10.10.10.1"
    assert loaded.pulse_guide_enabled is True
    assert loaded.site_latitude is None
    assert "# header comment" in path.read_text()
    assert (tmp_path / "settings.yaml.bak").read_text() == _FILE
    assert client.get("/setup/api/state").json()["restartPending"] is True


def test_setup_save_rejects_bad_values_and_unknown_keys(tmp_path):
    client, path = _client(tmp_path)
    res = client.post(
        "/setup/api/save",
        json={"values": {"dwarf_ap_ip": "10.42.0", "dwarf_usb_ip": "cable",
                         "site_latitude": "123", "timezone_name": "Mars/Base",
                         "dwarf_device_model": "dwarf9", "wide_camera_enabled": "yes",
                         "setup_restart_command": "rm -rf /"}},
    ).json()
    assert res["saved"] is False
    assert set(res["errors"]) == {
        "dwarf_ap_ip", "dwarf_usb_ip", "site_latitude", "timezone_name",
        "dwarf_device_model", "wide_camera_enabled", "setup_restart_command",
    }
    assert path.read_text() == _FILE


def test_setup_posts_require_json(tmp_path):
    client, path = _client(tmp_path)
    res = client.post("/setup/api/save", data={"values": "x"})
    assert res.status_code == 415
    assert client.post("/setup/api/restart", data={}).status_code == 415
    assert path.read_text() == _FILE


def test_setup_restart_runs_configured_command(tmp_path, monkeypatch):
    client, _ = _client(tmp_path)
    ran = []
    monkeypatch.setattr(setup_ui, "_run_restart", ran.append)
    with client:
        res = client.post("/setup/api/restart", json={}).json()
        assert res == {"restarting": True, "error": None}
        import time

        deadline = time.time() + 3
        while not ran and time.time() < deadline:
            client.get("/setup/api/state")
            time.sleep(0.1)
    assert ran == [["sudo", "-n", "systemctl", "restart", "dwarfalp.service"]]


def test_setup_without_settings_file_is_read_only():
    client = TestClient(build_app(Settings(force_simulation=True)))
    state = client.get("/setup/api/state").json()
    assert state["configPath"] is None and state["writable"] is False
    res = client.post("/setup/api/save", json={"values": {"dwarf_ap_ip": "10.0.0.9"}}).json()
    assert res["saved"] is False
