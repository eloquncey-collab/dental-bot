from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


def _event(use_cb=False, admin_id=12345):
    ev = MagicMock()
    ev.exception = ValueError("test error")
    upd = MagicMock()
    if use_cb:
        upd.message = None
        upd.callback_query = AsyncMock()
        upd.callback_query.message = AsyncMock()
    else:
        upd.message = AsyncMock()
        upd.callback_query = None
    upd.bot = AsyncMock()
    ev.update = upd
    return ev


def _patch_cfg(admin_id=12345):
    return patch(
        "bot.handlers.errors.get_settings",
        return_value=MagicMock(clinic_phone="+7700", admin_chat_id=admin_id),
    )


@pytest.mark.asyncio
async def test_error_with_message_notifies_user_and_admin():
    from bot.handlers.errors import global_error_handler
    ev = _event()
    with _patch_cfg():
        result = await global_error_handler(ev)
    assert result is True
    ev.update.message.answer.assert_called_once()
    ev.update.bot.send_message.assert_called_once_with(12345, ev.update.bot.send_message.call_args[0][1])


@pytest.mark.asyncio
async def test_error_with_callback_notifies_user():
    from bot.handlers.errors import global_error_handler
    ev = _event(use_cb=True)
    with _patch_cfg():
        result = await global_error_handler(ev)
    assert result is True
    ev.update.callback_query.message.answer.assert_called_once()


@pytest.mark.asyncio
async def test_error_admin_chat_id_zero_no_admin_notify():
    from bot.handlers.errors import global_error_handler
    ev = _event()
    with _patch_cfg(admin_id=0):
        await global_error_handler(ev)
    ev.update.bot.send_message.assert_not_called()


@pytest.mark.asyncio
async def test_error_user_answer_raises_swallowed():
    from bot.handlers.errors import global_error_handler
    ev = _event()
    ev.update.message.answer.side_effect = Exception("telegram api down")
    with _patch_cfg():
        result = await global_error_handler(ev)
    assert result is True


@pytest.mark.asyncio
async def test_error_admin_notify_raises_swallowed():
    from bot.handlers.errors import global_error_handler
    ev = _event()
    ev.update.bot.send_message.side_effect = Exception("bot blocked")
    with _patch_cfg():
        result = await global_error_handler(ev)
    assert result is True


@pytest.mark.asyncio
async def test_error_no_update_object_handled():
    from bot.handlers.errors import global_error_handler
    ev = MagicMock()
    ev.exception = RuntimeError("boom")
    ev.update.message = None
    ev.update.callback_query = None
    ev.update.bot = None
    with _patch_cfg():
        result = await global_error_handler(ev)
    assert result is True
