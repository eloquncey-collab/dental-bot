from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any

import aiosqlite
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS fsm_data (
    bot_id   INTEGER NOT NULL,
    chat_id  INTEGER NOT NULL,
    user_id  INTEGER NOT NULL,
    destiny  TEXT    NOT NULL DEFAULT 'default',
    state    TEXT,
    data     TEXT    NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (bot_id, chat_id, user_id, destiny)
)
"""


_IDX = "CREATE INDEX IF NOT EXISTS idx_fsm_updated_at ON fsm_data(updated_at)"


class SqliteStorage(BaseStorage):
    """Персистентное FSM-хранилище на базе SQLite.
    
    FSM-состояния сохраняются между перезапусками бота, что предотвращает
    потерю сценария при деплоее / перезапуске после ошибки.
    """

    def __init__(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._conn: aiosqlite.Connection | None = None
        self._lock: asyncio.Lock = asyncio.Lock()

    async def _get_conn(self) -> aiosqlite.Connection:
        async with self._lock:
            if self._conn is None:
                self._conn = await aiosqlite.connect(self._path)
                await self._conn.execute("PRAGMA journal_mode = WAL")
                await self._conn.execute("PRAGMA busy_timeout = 5000")
                await self._conn.executescript(_DDL)
                await self._conn.execute(_IDX)
                await self._conn.commit()
        return self._conn

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    # ------------------------------------------------------------------ state

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        state_str: str | None = state.state if hasattr(state, "state") else state  # type: ignore[union-attr]
        conn = await self._get_conn()
        await conn.execute(
            """
            INSERT INTO fsm_data(bot_id, chat_id, user_id, destiny, state, data)
            VALUES (?, ?, ?, ?, ?, '{}' )
            ON CONFLICT(bot_id, chat_id, user_id, destiny)
            DO UPDATE SET state = excluded.state, updated_at = CURRENT_TIMESTAMP
            """,
            (key.bot_id, key.chat_id, key.user_id, key.destiny, state_str),
        )
        await conn.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        conn = await self._get_conn()
        async with conn.execute(
            "SELECT state FROM fsm_data WHERE bot_id=? AND chat_id=? AND user_id=? AND destiny=?",
            (key.bot_id, key.chat_id, key.user_id, key.destiny),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    # ------------------------------------------------------------------ data

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        conn = await self._get_conn()
        await conn.execute(
            """
            INSERT INTO fsm_data(bot_id, chat_id, user_id, destiny, state, data)
            VALUES (?, ?, ?, ?, NULL, ?)
            ON CONFLICT(bot_id, chat_id, user_id, destiny)
            DO UPDATE SET data = excluded.data, updated_at = CURRENT_TIMESTAMP
            """,
            (key.bot_id, key.chat_id, key.user_id, key.destiny, json.dumps(data, ensure_ascii=False)),
        )
        await conn.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        conn = await self._get_conn()
        async with conn.execute(
            "SELECT data FROM fsm_data WHERE bot_id=? AND chat_id=? AND user_id=? AND destiny=?",
            (key.bot_id, key.chat_id, key.user_id, key.destiny),
        ) as cur:
            row = await cur.fetchone()
        if not row or not row[0]:
            return {}
        try:
            return json.loads(row[0])
        except (json.JSONDecodeError, TypeError):
            logger.warning("fsm_data JSON decode error for key %s", key)
            return {}

    async def cleanup_stale_sessions(self, ttl_hours: int = 24) -> None:
        """Delete empty FSM sessions not updated within ttl_hours.

        Sessions without a state (state IS NULL) and no meaningful data
        (data = '{}') are safe to remove once they are stale.
        This prevents unbounded growth of the FSM database.
        """
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=ttl_hours)).isoformat()
        conn = await self._get_conn()
        cur = await conn.execute(
            "DELETE FROM fsm_data WHERE state IS NULL AND data = '{}' AND updated_at < ?",
            (cutoff,),
        )
        await conn.commit()
        if cur.rowcount:
            logger.info("fsm_cleanup removed=%d sessions (ttl_hours=%d)", cur.rowcount, ttl_hours)
