from __future__ import annotations

import logging
import uuid

from aiogram import Router
from aiogram.types import ErrorEvent

from bot.config import get_settings

router = Router()
logger = logging.getLogger(__name__)


@router.errors()
async def global_error_handler(event: ErrorEvent) -> bool:
    """Global error handler.

    Logs the full exception internally but never leaks raw exception text
    to users or admins to prevent accidental disclosure of sensitive data.
    An opaque error_id is generated so support can correlate logs.
    """
    error_id = uuid.uuid4().hex[:8].upper()
    exc = event.exception
    logger.exception(
        "error_id=%s exc=%s",
        error_id,
        exc.__class__.__name__,
        exc_info=exc,
    )

    settings = get_settings()
    user_text = (
        f"Произошла техническая ошибка.\n"
        f"Код: {error_id}\n"
        f"Позвоните в клинику: {settings.clinic_phone}"
    )
    update = event.update
    try:
        if update.message:
            await update.message.answer(user_text)
        elif update.callback_query and update.callback_query.message:
            await update.callback_query.message.answer(user_text)
            await update.callback_query.answer()
    except Exception:
        logger.exception("error_id=%s failed_to_notify_user", error_id)

    # Only send class name + error_id to admin, never the raw message
    admin_text = f"⚠️ Ошибка [{error_id}]: {exc.__class__.__name__}"
    try:
        if event.update.bot and settings.admin_chat_id:
            await event.update.bot.send_message(settings.admin_chat_id, admin_text)
    except Exception:
        logger.exception("error_id=%s failed_to_notify_admin", error_id)

    return True
