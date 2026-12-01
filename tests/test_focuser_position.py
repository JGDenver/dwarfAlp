"""The focuser reports the focus motor's current position, not the saved infinity focus."""

from unittest.mock import AsyncMock

import pytest

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.dwarf.session import DwarfSession
from dwarf_alpaca.proto.focus_pb2 import ResUserInfinityPos
from dwarf_alpaca.proto.task_center_pb2 import ResGetDeviceStateInfo


def _snapshot(position: int) -> ResGetDeviceStateInfo:
    response = ResGetDeviceStateInfo(shooting_mode=2)
    response.focus_motor_state_info.focus_position.pos = position
    return response


def _session() -> DwarfSession:
    session = DwarfSession(Settings(force_simulation=False, dwarf_device_model="dwarfmini"))
    session._ensure_ws = AsyncMock()
    return session


def test_device_state_snapshot_sets_the_focus_position():
    session = _session()
    session.focuser_state.position = 600

    parsed = session._apply_v3_device_state_info(_snapshot(3))

    assert parsed["focus_position"] == 3
    assert session.focuser_state.position == 3


def test_device_state_snapshot_does_not_override_a_running_move():
    session = _session()
    session.focuser_state.position = 250
    session.focuser_state.is_moving = True

    session._apply_v3_device_state_info(_snapshot(3))

    assert session.focuser_state.position == 250


@pytest.mark.asyncio
async def test_connect_reads_current_position_instead_of_infinity_focus():
    # On a DWARF mini the user infinity position (600) was reported as the
    # current position after every connect, while the lens sat at 0.
    session = _session()
    session._send_request = AsyncMock(
        side_effect=[_snapshot(0), ResUserInfinityPos(code=0, pos=600)]
    )

    await session.focuser_connect()

    assert session.focuser_state.position == 0
    assert session._send_request.await_count == 1


@pytest.mark.asyncio
async def test_connect_falls_back_to_infinity_focus_without_a_snapshot_position():
    session = _session()
    session._send_request = AsyncMock(
        side_effect=[ResGetDeviceStateInfo(shooting_mode=2), ResUserInfinityPos(code=0, pos=600)]
    )

    await session.focuser_connect()

    assert session.focuser_state.position == 600
