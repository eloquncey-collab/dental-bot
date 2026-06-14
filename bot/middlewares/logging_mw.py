from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

logger = logging.getLogger(__name__)


class LoggingMiddleware(BaseMiddleware):
    """Structured per-request logging middleware.

    Emits two log lines per update:
    - on entry: event type, user id, request_id
    - on exit: same + elapsed_ms, status (ok | error)

    The ``request_id`` is also stored in ``data`` so handlers can reference
    it when raising errors or calling external services.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        request_id = uuid.uuid4().hex[:8]
        user = data.get("event_from_user")
        user_id = getattr(user, "id", None)
        event_type = event.__class__.__name__
        t0 = time.monotonic()

        logger.info(
            "request_id=%s event=%s user_id=%s",
            request_id,
            event_type,
            user_id,
        )
        data["request_id"] = request_id

        try:
            result = await handler(event, data)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            logger.info(
                "request_id=%s event=%s user_id=%s elapsed_ms=%d status=ok",
                request_id,
                event_type,
                user_id,
                elapsed_ms,
            )
            return result
        except Exception as exc:
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            logger.warning(
                "request_id=%s event=%s user_id=%s elapsed_ms=%d status=error exc=%s",
                request_id,
                event_type,
                user_id,
                elapsed_ms,
                exc.__class__.__name__,
            )
            raise
