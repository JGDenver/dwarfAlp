"""Gain limits and default gain through the Alpaca camera endpoints."""

from fastapi.testclient import TestClient

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.server import build_app


def _value(client: TestClient, endpoint: str):
    body = client.get(f"/api/v1/camera/0/{endpoint}").json()
    assert body["ErrorNumber"] == 0, body
    return body["Value"]


def test_mini_offers_gain_0_but_starts_at_40():
    client = TestClient(build_app(Settings(force_simulation=True, dwarf_device_model="dwarfmini")))
    try:
        assert client.put("/api/v1/camera/0/connected", data={"Connected": True}).json()[
            "ErrorNumber"
        ] == 0
        assert _value(client, "gainmin") == 0
        assert _value(client, "gainmax") == 240
        assert _value(client, "gain") == 40

        assert client.put("/api/v1/camera/0/gain", data={"Gain": 0}).json()["ErrorNumber"] == 0
        assert _value(client, "gain") == 0

        rejected = client.put("/api/v1/camera/0/gain", data={"Gain": -1}).json()
        assert rejected["ErrorNumber"] == 0x401
    finally:
        client.put("/api/v1/camera/0/connected", data={"Connected": False})
        # Leave the shared module state on the default model for other tests.
        build_app(Settings(force_simulation=True))
