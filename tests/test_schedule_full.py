from __future__ import annotations
from datetime import date, datetime, timedelta
import pytest
from bot.services.schedule import ScheduleService

@pytest.mark.asyncio
async def test_clinic_holiday_no_slots(db, next_workday):
    await db.execute("INSERT INTO clinic_holidays(holiday_date, reason) VALUES (?, ?)", (next_workday, "Праздник"))
    assert await ScheduleService(db).get_available_slots(1, next_workday, 1) == []

@pytest.mark.asyncio
async def test_invalid_service_no_slots(db, next_workday):
    assert await ScheduleService(db).get_available_slots(1, next_workday, 99999) == []

@pytest.mark.asyncio
async def test_break_slots_excluded(db, next_workday):
    slots = await ScheduleService(db).get_available_slots(1, next_workday, 1)
    assert "13:00" not in slots
    assert "13:30" not in slots
    assert len(slots) > 0

@pytest.mark.asyncio
async def test_sunday_no_slots(db):
    d = date.today()
    while d.weekday() != 6:
        d += timedelta(days=1)
    assert await ScheduleService(db).get_available_slots(1, d.isoformat(), 1) == []

@pytest.mark.asyncio
async def test_locked_slot_not_shown(db, patient_id, next_workday):
    expires = (datetime.utcnow() + timedelta(minutes=5)).isoformat()
    await db.execute(
        "INSERT INTO slot_locks(user_id, doctor_id, service_id, appointment_date, appointment_time, expires_at) VALUES (?,?,?,?,?,?)",
        (patient_id, 1, 1, next_workday, "09:00", expires),
    )
    assert "09:00" not in await ScheduleService(db).get_available_slots(1, next_workday, 1)

@pytest.mark.asyncio
async def test_expired_lock_slot_visible(db, patient_id, next_workday):
    expires = (datetime.utcnow() - timedelta(minutes=1)).isoformat()
    await db.execute(
        "INSERT INTO slot_locks(user_id, doctor_id, service_id, appointment_date, appointment_time, expires_at) VALUES (?,?,?,?,?,?)",
        (patient_id, 1, 1, next_workday, "09:00", expires),
    )
    assert "09:00" in await ScheduleService(db).get_available_slots(1, next_workday, 1)

@pytest.mark.asyncio
async def test_slots_in_window(db, next_workday):
    slots = await ScheduleService(db).get_available_slots(1, next_workday, 1)
    for s in slots:
        t = datetime.strptime(s, "%H:%M")
        assert datetime.strptime("09:00", "%H:%M") <= t < datetime.strptime("18:00", "%H:%M")
