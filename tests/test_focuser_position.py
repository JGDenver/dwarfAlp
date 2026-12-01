"""The focuser reports the focus motor's current position, not the saved infinity focus."""

import asyncio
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


def _stepping_session(fail_calls: set[int]) -> tuple[DwarfSession, list[dict]]:
    """A mini whose step commands move one step, except the listed (1-based) calls."""

    session = _session()
    calls: list[dict] = []

    async def fake_send_and_check(module_id, command_id, request, **kwargs):
        calls.append(kwargs)
        if len(calls) in fail_calls:
            raise asyncio.TimeoutError
        session.focuser_state.position += 1
        session._focus_update_event.set()

    session._send_and_check = fake_send_and_check  # type: ignore[assignment]
    return session, calls


@pytest.mark.asyncio
async def test_focus_move_survives_an_unanswered_step():
    session, calls = _stepping_session(fail_calls={3})

    await session.focuser_move(5, target=5)

    assert session.focuser_state.position == 5
    assert session.focuser_state.is_moving is False
    assert len(calls) == 6
    # A lost reply must not close the DWARF control connection.
    assert all(call["close_ws_on_timeout"] is False for call in calls)
    assert all(call["timeout"] <= 2.0 for call in calls)


@pytest.mark.asyncio
async def test_focus_move_fails_after_three_unanswered_steps_in_a_row():
    session, _calls = _stepping_session(fail_calls={2, 3, 4})

    with pytest.raises(asyncio.TimeoutError):
        await session.focuser_move(5, target=5)

    assert session.focuser_state.position == 1
    assert session.focuser_state.is_moving is False
