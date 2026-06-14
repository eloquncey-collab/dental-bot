from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from bot.config import get_settings
from bot.db.queries import Database
from bot.utils.constants import ACTIVE_STATUSES


def _parse_time(value: str) -> datetime:
    return datetime.strptime(value, "%H:%M")


def _overlaps(start: str, end: str, block_start: str, block_end: str) -> bool:
    s, e = _parse_time(start), _parse_time(end)
    bs, be = _parse_time(block_start), _parse_time(block_end)
    return s < be and e > bs


def _add_minutes(time_value: str, minutes: int) -> str:
    return (_parse_time(time_value) + timedelta(minutes=minutes)).strftime("%H:%M")


class ScheduleService:
    def __init__(self, db: Database):
        self.db = db

    async def get_available_slots(self, doctor_id: int, appointment_date: str, service_id: int) -> list[str]:
        selected_date = datetime.strptime(appointment_date, "%Y-%m-%d").date()
        weekday = selected_date.weekday()
        if await self.db.fetchone("SELECT id FROM clinic_holidays WHERE holiday_date = ?", (appointment_date,)):
            return []
        if await self.db.fetchone("SELECT id FROM doctor_days_off WHERE doctor_id = ? AND day_off_date = ?", (doctor_id, appointment_date)):
            return []
        service = await self.db.fetchone("SELECT duration_minutes FROM services WHERE id = ? AND is_active = 1", (service_id,))
        if not service:
            return []
        duration = int(service["duration_minutes"])
        schedules = await self.db.fetchall("SELECT * FROM schedules WHERE doctor_id = ? AND weekday = ? AND is_active = 1 ORDER BY start_time", (doctor_id, weekday))
        breaks = await self.db.fetchall("SELECT * FROM schedule_breaks WHERE doctor_id = ? AND ((weekday = ?) OR (break_date = ?))", (doctor_id, weekday, appointment_date))
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        appointments = await self.db.fetchall(
            f"SELECT appointment_time, duration_minutes FROM appointments WHERE doctor_id = ? AND appointment_date = ? AND status IN ({placeholders})",
            (doctor_id, appointment_date, *ACTIVE_STATUSES),
        )
        locks = await self.db.fetchall("SELECT appointment_time FROM slot_locks WHERE doctor_id = ? AND appointment_date = ? AND expires_at > ?", (doctor_id, appointment_date, datetime.now(timezone.utc).isoformat()))
        busy = []
        for appointment in appointments:
            start = str(appointment["appointment_time"])
            busy.append((start, _add_minutes(start, int(appointment["duration_minutes"]))))
        for lock in locks:
            start = str(lock["appointment_time"])
            busy.append((start, _add_minutes(start, duration)))
        slots: list[str] = []
        for schedule in schedules:
            cursor = _parse_time(str(schedule["start_time"]))
            end = _parse_time(str(schedule["end_time"]))
            step = int(schedule["slot_minutes"])
            while cursor + timedelta(minutes=duration) <= end:
                start_s = cursor.strftime("%H:%M")
                end_s = (cursor + timedelta(minutes=duration)).strftime("%H:%M")
                has_break = any(_overlaps(start_s, end_s, str(b["start_time"]), str(b["end_time"])) for b in breaks)
                has_busy = any(_overlaps(start_s, end_s, b_start, b_end) for b_start, b_end in busy)
                if not has_break and not has_busy:
                    slots.append(start_s)
                cursor += timedelta(minutes=step)
        # Filter past slots when booking for today
        settings = get_settings()
        now_local = datetime.now(ZoneInfo(settings.clinic_timezone)).replace(tzinfo=None)
        if selected_date == now_local.date():
            now_time_str = now_local.strftime("%H:%M")
            slots = [s for s in slots if s > now_time_str]
        return slots
