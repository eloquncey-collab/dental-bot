from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

_GC_INTERVAL = 500  # сброс устаревших записей каждые N запросов


class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, limit: int = 10, window_seconds: int = 60):
        self.limit = limit
        self.window_seconds = window_seconds
        self.storage: dict[int, deque[float]] = defaultdict(deque)
        self._request_count: int = 0

    def _gc(self, now: float) -> None:
        """Удаляет пустые и устаревшие бакеты, предотвращая разрастание словаря."""
        expired = [
            uid for uid, q in self.storage.items()
            if not q or now - q[-1] > self.window_seconds
        ]
        for uid in expired:
            del self.storage[uid]

    async def __call__(self, handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]], event: TelegramObject, data: dict[str, Any]) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        now = time.time()
        self._request_count += 1
        if self._request_count % _GC_INTERVAL == 0:
            self._gc(now)
        bucket = self.storage[int(user.id)]
        while bucket and now - bucket[0] > self.window_seconds:
            bucket.popleft()
        if len(bucket) >= self.limit:
            if hasattr(event, "answer"):
                try:
                    await event.answer("Слишком много запросов. Подождите минуту и попробуйте снова.")
                except Exception:
                    pass
            return None
        bucket.append(now)
        return await handler(event, data)
