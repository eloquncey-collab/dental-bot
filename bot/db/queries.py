from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from bot.db.models import SCHEMA_SQL
from bot.utils.constants import ROLE_ADMIN, ROLE_DOCTOR, ROLE_PATIENT, ROLE_SUPER_ADMIN


class Database:
    def __init__(self, path: str):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA foreign_keys = ON")
        await self.conn.execute("PRAGMA journal_mode = WAL")
        await self.conn.execute("PRAGMA busy_timeout = 5000")
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()
            self.conn = None

    def connection(self) -> aiosqlite.Connection:
        if self.conn is None:
            raise RuntimeError("Database is not connected")
        return self.conn

    async def init(self) -> None:
        await self.connection().executescript(SCHEMA_SQL)
        await self.connection().commit()

    async def execute(self, query: str, params: Iterable[Any] = ()) -> aiosqlite.Cursor:
        cur = await self.connection().execute(query, tuple(params))
        await self.connection().commit()
        return cur

    async def fetchone(self, query: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
        cur = await self.connection().execute(query, tuple(params))
        row = await cur.fetchone()
        return dict(row) if row else None

    async def fetchall(self, query: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
        cur = await self.connection().execute(query, tuple(params))
        rows = await cur.fetchall()
        return [dict(row) for row in rows]

    @asynccontextmanager
    async def immediate_transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        conn = self.connection()
        await conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except Exception:
            await conn.rollback()
            raise
        else:
            await conn.commit()

    async def audit(self, actor_id: int | None, actor_role: str | None, action: str, entity_type: str | None = None, entity_id: int | None = None, details: dict[str, Any] | None = None) -> None:
        await self.execute(
            "INSERT INTO audit_log(actor_id, actor_role, action, entity_type, entity_id, details) VALUES (?, ?, ?, ?, ?, ?)",
            (actor_id, actor_role, action, entity_type, entity_id, json.dumps(details or {}, ensure_ascii=False)),
        )


async def create_user(db: Database, telegram_id: int, role: str = ROLE_PATIENT, full_name: str | None = None, phone: str | None = None, phone_normalized: str | None = None, birth_date: str | None = None, consent_given: bool = False) -> int:
    existing = await db.fetchone("SELECT id, role FROM users WHERE telegram_id = ?", (telegram_id,))
    now = datetime.now(timezone.utc).isoformat()
    if existing:
        _role_rank = {ROLE_SUPER_ADMIN: 3, ROLE_ADMIN: 2, ROLE_DOCTOR: 1, ROLE_PATIENT: 0}
        next_role = existing["role"] if _role_rank.get(existing["role"], 0) > _role_rank.get(role, 0) else role
        await db.execute(
            """
            UPDATE users SET role = ?, full_name = COALESCE(?, full_name), phone = COALESCE(?, phone),
            phone_normalized = COALESCE(?, phone_normalized), birth_date = COALESCE(?, birth_date),
            consent_given = CASE WHEN ? THEN 1 ELSE consent_given END, consent_given_at = CASE WHEN ? THEN ? ELSE consent_given_at END,
            updated_at = ? WHERE id = ?
            """,
            (next_role, full_name, phone, phone_normalized, birth_date, consent_given, consent_given, now, now, existing["id"]),
        )
        return int(existing["id"])
    cur = await db.execute(
        """
        INSERT INTO users(telegram_id, role, full_name, phone, phone_normalized, birth_date, consent_given, consent_given_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (telegram_id, role, full_name, phone, phone_normalized, birth_date, 1 if consent_given else 0, now if consent_given else None),
    )
    return int(cur.lastrowid)


async def get_user_by_telegram(db: Database, telegram_id: int) -> dict[str, Any] | None:
    return await db.fetchone("SELECT * FROM users WHERE telegram_id = ? AND deleted_at IS NULL", (telegram_id,))


async def get_or_create_patient(db: Database, telegram_id: int) -> dict[str, Any]:
    user = await get_user_by_telegram(db, telegram_id)
    if user:
        return user
    await create_user(db, telegram_id=telegram_id, role=ROLE_PATIENT)
    user = await get_user_by_telegram(db, telegram_id)
    if not user:
        raise RuntimeError("Cannot create user")
    return user


async def seed_super_admins(db: Database, ids: list[int]) -> None:
    for telegram_id in ids:
        await create_user(db, telegram_id=telegram_id, role=ROLE_SUPER_ADMIN, consent_given=True)


async def seed_demo_catalog(db: Database) -> None:
    doctors_count = await db.fetchone("SELECT COUNT(*) AS c FROM doctors")
    if doctors_count and doctors_count["c"]:
        return
    services = [("Консультация", 30, 5000), ("Гигиена", 60, 20000), ("Лечение кариеса", 60, 25000), ("Удаление", 45, 20000)]
    for item in services:
        await db.execute("INSERT OR IGNORE INTO services(name, duration_minutes, price) VALUES (?, ?, ?)", item)
    doctors = [("Иванова А.А.", "Терапевт"), ("Петров Б.Б.", "Хирург"), ("Сидорова В.В.", "Ортодонт")]
    for name, specialty in doctors:
        cur = await db.execute("INSERT INTO doctors(name, specialty) VALUES (?, ?)", (name, specialty))
        doctor_id = int(cur.lastrowid)
        all_services = await db.fetchall("SELECT id FROM services")
        for service in all_services:
            await db.execute("INSERT OR IGNORE INTO doctor_services(doctor_id, service_id) VALUES (?, ?)", (doctor_id, service["id"]))
        for weekday in range(0, 6):
            await db.execute("INSERT OR IGNORE INTO schedules(doctor_id, weekday, start_time, end_time, slot_minutes) VALUES (?, ?, ?, ?, ?)", (doctor_id, weekday, "09:00", "18:00", 30))
            await db.execute("INSERT OR IGNORE INTO schedule_breaks(doctor_id, weekday, start_time, end_time, reason) VALUES (?, ?, ?, ?, ?)", (doctor_id, weekday, "13:00", "14:00", "Обед"))


async def get_role(db: Database, telegram_id: int) -> str:
    user = await get_user_by_telegram(db, telegram_id)
    return user["role"] if user else ROLE_PATIENT


async def is_admin_role(db: Database, telegram_id: int) -> bool:
    role = await get_role(db, telegram_id)
    return role in {ROLE_ADMIN, ROLE_SUPER_ADMIN}
