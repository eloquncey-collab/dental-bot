from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import aiosqlite

from bot.db.queries import Database
from bot.services.schedule import ScheduleService
from bot.utils.constants import (
    ACTIVE_STATUSES,
    DEFAULT_SLOT_LOCK_MINUTES,
    STATUS_CANCELLED,
    STATUS_COMPLETED,
    STATUS_CONFIRMED,
    STATUS_NO_SHOW,
    STATUS_PENDING,
    STATUS_REJECTED,
)


class BookingError(Exception):
    pass


class SlotUnavailableError(BookingError):
    pass


class PermissionDeniedError(BookingError):
    pass


class InvalidAppointmentStateError(BookingError):
    pass


class BookingService:
    def __init__(self, db: Database):
        self.db = db
        self.schedule = ScheduleService(db)

    async def acquire_slot_lock(self, user_id: int, doctor_id: int, service_id: int, appointment_date: str, appointment_time: str, ttl_minutes: int = DEFAULT_SLOT_LOCK_MINUTES) -> int:
        available = await self.schedule.get_available_slots(doctor_id, appointment_date, service_id)
        if appointment_time not in available:
            raise SlotUnavailableError("Слот недоступен")
        expires_at = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat()
        async with self.db.immediate_transaction() as conn:
            # Guard against race condition: check limit inside the transaction
            cur_active = await conn.execute(
                "SELECT COUNT(*) FROM appointments WHERE user_id = ? AND status IN (?, ?)",
                (user_id, STATUS_PENDING, STATUS_CONFIRMED),
            )
            active_count = (await cur_active.fetchone())[0]
            if active_count >= 3:
                raise BookingError("\u041f\u0440\u0435\u0432\u044b\u0448\u0435\u043d \u043b\u0438\u043c\u0438\u0442: \u0443 \u0432\u0430\u0441 \u0443\u0436\u0435 3 \u0430\u043a\u0442\u0438\u0432\u043d\u044b\u0445 \u0437\u0430\u043f\u0438\u0441\u0438")
            await conn.execute("DELETE FROM slot_locks WHERE expires_at <= ?", (datetime.now(timezone.utc).isoformat(),))
            try:
                cur = await conn.execute(
                    "INSERT INTO slot_locks(user_id, doctor_id, service_id, appointment_date, appointment_time, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, doctor_id, service_id, appointment_date, appointment_time, expires_at),
                )
            except aiosqlite.IntegrityError as exc:
                raise SlotUnavailableError("Слот уже зарезервирован") from exc
        return int(cur.lastrowid)

    async def create_appointment(self, user_id: int, doctor_id: int, service_id: int, appointment_date: str, appointment_time: str, purpose: str | None = None, lock_id: int | None = None, auto_confirm: bool = False) -> int:
        service = await self.db.fetchone("SELECT duration_minutes FROM services WHERE id = ? AND is_active = 1", (service_id,))
        if not service:
            raise BookingError("Услуга не найдена")
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        status = STATUS_CONFIRMED if auto_confirm else STATUS_PENDING
        async with self.db.immediate_transaction() as conn:
            await conn.execute("DELETE FROM slot_locks WHERE expires_at <= ?", (datetime.now(timezone.utc).isoformat(),))
            if lock_id is not None:
                cur_lock = await conn.execute(
                    "SELECT * FROM slot_locks WHERE id = ? AND user_id = ? AND doctor_id = ? AND service_id = ? AND appointment_date = ? AND appointment_time = ? AND expires_at > ?",
                    (lock_id, user_id, doctor_id, service_id, appointment_date, appointment_time, datetime.now(timezone.utc).isoformat()),
                )
                if not await cur_lock.fetchone():
                    raise SlotUnavailableError("Резерв слота истек")
            cur_busy = await conn.execute(
                f"SELECT id FROM appointments WHERE doctor_id = ? AND appointment_date = ? AND appointment_time = ? AND status IN ({placeholders})",
                (doctor_id, appointment_date, appointment_time, *ACTIVE_STATUSES),
            )
            if await cur_busy.fetchone():
                raise SlotUnavailableError("Слот уже занят")
            try:
                cur = await conn.execute(
                    """
                    INSERT INTO appointments(user_id, doctor_id, service_id, appointment_date, appointment_time, duration_minutes, status, purpose, patient_confirmed_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    # BUG-003: set patient_confirmed_at only when auto-confirmed
            (user_id, doctor_id, service_id, appointment_date, appointment_time, int(service["duration_minutes"]), status, purpose,
             datetime.now(timezone.utc).isoformat() if auto_confirm else None),
                )
            except aiosqlite.IntegrityError as exc:
                raise SlotUnavailableError("Слот уже занят") from exc
            await conn.execute("DELETE FROM slot_locks WHERE user_id = ? AND doctor_id = ? AND appointment_date = ? AND appointment_time = ?", (user_id, doctor_id, appointment_date, appointment_time))
        appointment_id = int(cur.lastrowid)
        await self.db.audit(user_id, "patient", "appointment_created", "appointment", appointment_id, {"date": appointment_date, "time": appointment_time, "status": status})
        return appointment_id

    async def confirm_appointment(self, actor_user_id: int, appointment_id: int) -> None:
        appointment = await self.db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
        if not appointment:
            raise BookingError("Запись не найдена")
        if appointment["status"] != STATUS_PENDING:
            raise InvalidAppointmentStateError("Запись уже обработана")
        await self.db.execute("UPDATE appointments SET status = ?, updated_at = ? WHERE id = ?", (STATUS_CONFIRMED, datetime.now(timezone.utc).isoformat(), appointment_id))
        await self.db.audit(actor_user_id, "admin", "appointment_confirmed", "appointment", appointment_id)

    async def reject_appointment(self, actor_user_id: int, appointment_id: int, reason: str = "Отклонено администратором") -> None:
        appointment = await self.db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
        if not appointment:
            raise BookingError("Запись не найдена")
        if appointment["status"] != STATUS_PENDING:
            raise InvalidAppointmentStateError("Запись уже обработана")
        await self.db.execute("UPDATE appointments SET status = ?, cancel_reason = ?, updated_at = ? WHERE id = ?", (STATUS_REJECTED, reason, datetime.now(timezone.utc).isoformat(), appointment_id))
        await self.db.audit(actor_user_id, "admin", "appointment_rejected", "appointment", appointment_id, {"reason": reason})

    async def cancel_appointment(self, actor_user_id: int, appointment_id: int, reason: str, is_admin: bool = False) -> None:
        appointment = await self.db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
        if not appointment:
            raise BookingError("Запись не найдена")
        if not is_admin and int(appointment["user_id"]) != actor_user_id:
            raise PermissionDeniedError("Нельзя отменить чужую запись")
        if appointment["status"] not in ACTIVE_STATUSES:
            raise InvalidAppointmentStateError("Эта запись уже не активна")
        await self.db.execute("UPDATE appointments SET status = ?, cancel_reason = ?, updated_at = ? WHERE id = ?", (STATUS_CANCELLED, reason, datetime.now(timezone.utc).isoformat(), appointment_id))
        await self.db.audit(actor_user_id, "admin" if is_admin else "patient", "appointment_cancelled", "appointment", appointment_id, {"reason": reason})

    async def reschedule_appointment(self, actor_user_id: int, appointment_id: int, new_date: str, new_time: str, reason: str | None = None, is_admin: bool = False) -> None:
        appointment = await self.db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
        if not appointment:
            raise BookingError("Запись не найдена")
        if not is_admin and int(appointment["user_id"]) != actor_user_id:
            raise PermissionDeniedError("Нельзя перенести чужую запись")
        if appointment["status"] not in ACTIVE_STATUSES:
            raise InvalidAppointmentStateError("Эта запись уже не активна")
        available = await self.schedule.get_available_slots(int(appointment["doctor_id"]), new_date, int(appointment["service_id"]))
        if new_time not in available:
            raise SlotUnavailableError("Новый слот недоступен")
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        async with self.db.immediate_transaction() as conn:
            cur_busy = await conn.execute(
                f"SELECT id FROM appointments WHERE doctor_id = ? AND appointment_date = ? AND appointment_time = ? AND status IN ({placeholders}) AND id != ?",
                (appointment["doctor_id"], new_date, new_time, *ACTIVE_STATUSES, appointment_id),
            )
            if await cur_busy.fetchone():
                raise SlotUnavailableError("Новый слот уже занят")
            # BUG-005: reset reminder flags so patient gets new reminders for the rescheduled slot
            await conn.execute(
                "UPDATE appointments SET appointment_date = ?, appointment_time = ?, reschedule_reason = ?,"
                " reminder_24h_sent = 0, reminder_2h_sent = 0, updated_at = ? WHERE id = ?",
                (new_date, new_time, reason, datetime.now(timezone.utc).isoformat(), appointment_id),
            )
        await self.db.audit(actor_user_id, "admin" if is_admin else "patient", "appointment_rescheduled", "appointment", appointment_id, {"new_date": new_date, "new_time": new_time})

    async def mark_completed(self, actor_user_id: int, appointment_id: int) -> None:
        appointment = await self.db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
        if not appointment:
            raise BookingError("Запись не найдена")
        if appointment["status"] != STATUS_CONFIRMED:
            raise InvalidAppointmentStateError("Завершить можно только подтвержденную запись")
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute("UPDATE appointments SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?", (STATUS_COMPLETED, now, now, appointment_id))
        await self.db.audit(actor_user_id, "doctor", "appointment_completed", "appointment", appointment_id)

    async def mark_no_show(self, actor_user_id: int, appointment_id: int) -> None:
        appointment = await self.db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
        if not appointment:
            raise BookingError("Запись не найдена")
        if appointment["status"] != STATUS_CONFIRMED:
            raise InvalidAppointmentStateError("No-show можно поставить только подтвержденной записи")
        async with self.db.immediate_transaction() as conn:
            now = datetime.now(timezone.utc).isoformat()
            await conn.execute("UPDATE appointments SET status = ?, no_show_marked_at = ?, updated_at = ? WHERE id = ?", (STATUS_NO_SHOW, now, now, appointment_id))
            await conn.execute("UPDATE users SET no_show_count = no_show_count + 1 WHERE id = ?", (appointment["user_id"],))
        await self.db.audit(actor_user_id, "doctor", "appointment_no_show", "appointment", appointment_id)

    async def list_user_appointments(self, user_id: int, active_only: bool = True) -> list[dict[str, Any]]:
        if active_only:
            return await self.db.fetchall(
                """
                SELECT a.*, d.name AS doctor_name, s.name AS service_name FROM appointments a
                JOIN doctors d ON d.id = a.doctor_id JOIN services s ON s.id = a.service_id
                WHERE a.user_id = ? AND a.status IN ('pending_patient_confirmation', 'confirmed')
                ORDER BY a.appointment_date, a.appointment_time
                """,
                (user_id,),
            )
        return await self.db.fetchall(
            """
            SELECT a.*, d.name AS doctor_name, s.name AS service_name FROM appointments a
            JOIN doctors d ON d.id = a.doctor_id JOIN services s ON s.id = a.service_id
            WHERE a.user_id = ? ORDER BY a.appointment_date DESC, a.appointment_time DESC
            """,
            (user_id,),
        )
