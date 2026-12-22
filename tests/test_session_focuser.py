import asyncio
import types

import pytest

from dwarf_alpaca.config.settings import Settings
from dwarf_alpaca.dwarf.session import DwarfSession, FilterOption
from dwarf_alpaca.proto import protocol_pb2
from dwarf_alpaca.proto.dwarf_messages import (
    TYPE_NOTIFICATION,
    ResNotifyFocus,
    WsPacket,
)
from dwarf_alpaca.proto.focus_pb2 import ResUserInfinityPos
from dwarf_alpaca.proto.notify_pb2 import GeneralIntParam


@pytest.mark.asyncio
async def test_focus_notification_updates_state():
    session = DwarfSession(Settings(force_simulation=True))

    message = ResNotifyFocus()
    message.pos = 4321
    packet = WsPacket()
    packet.module_id = protocol_pb2.ModuleId.MODULE_NOTIFY
    packet.cmd = protocol_pb2.DwarfCMD.CMD_NOTIFY_FOCUS_POSITION
    packet.type = TYPE_NOTIFICATION
    packet.data = message.SerializeToString()

    assert session.focuser_state.position == 0
    await session._handle_notification(packet)

    assert session.focuser_state.position == 4321
    assert session.focuser_state.last_update is not None
    assert session._focus_update_event.is_set()


@pytest.mark.asyncio
async def test_focuser_move_fallback_without_notifications(monkeypatch):
    session = DwarfSession(Settings())
    session.focuser_state.position = 100

    async def _noop(self, *args, **kwargs):
        return None

    session._ensure_ws = types.MethodType(_noop, session)
    session._send_and_check = types.MethodType(_noop, session)

    async def _never_wait(self):
        await asyncio.sleep(1)

    session._focus_update_event.wait = types.MethodType(_never_wait, session._focus_update_event)

    await session.focuser_move(20, target=120)

    assert session.focuser_state.position == 120
    assert session.focuser_state.last_update is not None
    assert session.focuser_state.is_moving is False


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["dwarf2", "dwarf3", "dwarfmini"])
async def test_focuser_connect_initializes_position_from_v3_for_all_models(model) -> None:
    session = DwarfSession(Settings(dwarf_device_model=model))
    session.simulation = False

    async def _noop(self, *args, **kwargs):
        return None

    async def _fake_send_request(self, module_id, command_id, request, response_cls, **kwargs):  # type: ignore[override]
        assert module_id == protocol_pb2.ModuleId.MODULE_FOCUS
        assert command_id == 15011
        response = ResUserInfinityPos()
        response.code = protocol_pb2.OK
        response.pos = 712
        return response

    session._ensure_ws = types.MethodType(_noop, session)
    session._send_request = types.MethodType(_fake_send_request, session)

    await session.focuser_connect()

    assert session.focuser_state.connected is True
    assert session.focuser_state.position == 712
    assert session.focuser_state.last_update is not None


@pytest.mark.asyncio
async def test_v3_camera_param_notification_is_not_treated_as_filter_readback() -> None:
    session = DwarfSession(Settings(dwarf_device_model="dwarfmini", force_simulation=True))
    session._filter_options = [
        FilterOption(parameter={"id": 13}, mode_index=0, index=0, label="HO"),
        FilterOption(parameter={"id": 13}, mode_index=0, index=1, label="Dark"),
        FilterOption(
            parameter={"__control": "astro_capture_ir_index"},
            mode_index=0,
            index=2,
            label="HO",
        ),
    ]

    message = GeneralIntParam()
    message.param_id = 0x20100000000000D
    message.mode = 1
    message.value = 2

    packet = WsPacket()
    packet.module_id = protocol_pb2.ModuleId.MODULE_NOTIFY
    packet.cmd = 15264
    packet.type = TYPE_NOTIFICATION
    packet.data = message.SerializeToString()

    await session._handle_notification(packet)

    assert session.camera_state.filter_index is None
    assert session.camera_state.filter_name == ""


@pytest.mark.asyncio
async def test_focuser_move_with_wait_returns_while_still_moving():
    session = DwarfSession(Settings(force_simulation=True))
    session.focuser_state.position = 0

    await session.focuser_move(400, target=400, wait=0.05)

    assert session.focuser_state.is_moving is True
    assert session.focuser_state.position < 400
    await session._focus_move_task
    assert session.focuser_state.position == 400
    assert session.focuser_state.is_moving is False


@pytest.mark.asyncio
async def test_newer_focuser_move_replaces_running_move():
    session = DwarfSession(Settings(force_simulation=True))
    session.focuser_state.position = 0

    await session.focuser_move(2000, target=2000, wait=0.05)
    first = session._focus_move_task
    await session.focuser_move(-10, target=10)

    assert first.cancelled()
    assert session.focuser_state.position == 10
    assert session.focuser_state.is_moving is False


@pytest.mark.asyncio
async def test_focuser_halt_stops_running_move():
    session = DwarfSession(Settings(force_simulation=True))
    session.focuser_state.position = 0

    await session.focuser_move(2000, target=2000, wait=0.05)
    await session.focuser_halt()
    stopped_at = session.focuser_state.position
    await asyncio.sleep(0.05)

    assert session.focuser_state.is_moving is False
    assert 0 < stopped_at < 2000
    assert session.focuser_state.position == stopped_at


@pytest.mark.asyncio
async def test_focuser_move_keeps_reported_position_when_a_step_is_not_carried_out():
    """Answered steps that do not move the lens must not be counted as moved."""

    session = DwarfSession(Settings())
    session.focuser_state.position = 100
    sent = 0

    async def _ensure(self, *args, **kwargs):
        return None

    async def _step(self, *args, **kwargs):
        nonlocal sent
        sent += 1
        # Every second step is answered but not carried out.
        if sent % 2 == 1:
            self.focuser_state.position += 1
            self._focus_update_event.set()

    session._ensure_ws = types.MethodType(_ensure, session)
    session._send_and_check = types.MethodType(_step, session)

    real_wait = asyncio.wait_for

    async def _fast_wait(awaitable, timeout):
        return await real_wait(awaitable, timeout=min(timeout, 0.01))

    import dwarf_alpaca.dwarf.session as session_module

    original = session_module.asyncio.wait_for
    session_module.asyncio.wait_for = _fast_wait
    try:
        await session.focuser_move(4, target=104)
    finally:
        session_module.asyncio.wait_for = original

    assert session.focuser_state.position == 104
    assert sent >= 6


@pytest.mark.asyncio
async def test_focuser_move_during_capture_marks_later_frames_only():
    from dwarf_alpaca.dwarf.session import _ContinuousAstroSession

    session = DwarfSession(Settings(force_simulation=True, dwarf_device_model="dwarfmini"))
    cont = _ContinuousAstroSession(key=(), started_at=100.0, first_capture_id=None)
    session._continuous = cont

    await session.focuser_move(5, target=5)

    assert session._continuous is cont
    assert cont.valid_after > 100.0
