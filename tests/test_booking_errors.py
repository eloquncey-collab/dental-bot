from __future__ import annotations
import pytest
from bot.services.booking import (
    BookingError, BookingService, InvalidAppointmentStateError,
    PermissionDeniedError, SlotUnavailableError,
)
from bot.services.schedule import ScheduleService

@pytest.mark.asyncio
async def test_acquire_lock_unavailable_slot(db, patient_id, next_workday):
    with pytest.raises(SlotUnavailableError):
        await BookingService(db).acquire_slot_lock(patient_id, 1, 1, next_workday, "00:00")

@pytest.mark.asyncio
async def test_acquire_lock_integrity_error_race(db, patient_id, second_patient_id, next_workday, monkeypatch):
    svc = BookingService(db)
    await svc.acquire_slot_lock(patient_id, 1, 1, next_workday, "09:00")
    async def fake_slots(*a, **kw): return ["09:00", "09:30"]
    monkeypatch.setattr(ScheduleService, "get_available_slots", fake_slots)
    with pytest.raises(SlotUnavailableError, match="зарезервирован"):
        await svc.acquire_slot_lock(second_patient_id, 1, 1, next_workday, "09:00")

@pytest.mark.asyncio
async def test_create_no_lock_id_succeeds(db, patient_id, next_workday):
    appt_id = await BookingService(db).create_appointment(patient_id, 1, 1, next_workday, "09:00", "no lock")
    assert appt_id > 0

@pytest.mark.asyncio
async def test_create_busy_slot_raises(db, patient_id, second_patient_id, next_workday):
    svc = BookingService(db)
    await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "first")
    with pytest.raises(SlotUnavailableError):
        await svc.create_appointment(second_patient_id, 1, 1, next_workday, "09:00", "second")

@pytest.mark.asyncio
async def test_create_auto_confirm(db, patient_id, next_workday):
    appt_id = await BookingService(db).create_appointment(patient_id, 1, 1, next_workday, "09:00", "auto", auto_confirm=True)
    row = await db.fetchone("SELECT status FROM appointments WHERE id = ?", (appt_id,))
    assert row["status"] == "confirmed"

@pytest.mark.asyncio
async def test_confirm_not_found(db):
    with pytest.raises(BookingError):
        await BookingService(db).confirm_appointment(1, 99999)

@pytest.mark.asyncio
async def test_confirm_already_confirmed(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.confirm_appointment(1, appt_id)
    with pytest.raises(InvalidAppointmentStateError):
        await svc.confirm_appointment(1, appt_id)

@pytest.mark.asyncio
async def test_reject_not_found(db):
    with pytest.raises(BookingError):
        await BookingService(db).reject_appointment(1, 99999)

@pytest.mark.asyncio
async def test_reject_already_rejected(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.reject_appointment(1, appt_id)
    with pytest.raises(InvalidAppointmentStateError):
        await svc.reject_appointment(1, appt_id)

@pytest.mark.asyncio
async def test_reject_sets_reason(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.reject_appointment(1, appt_id, reason="Нет мест")
    row = await db.fetchone("SELECT status, cancel_reason FROM appointments WHERE id = ?", (appt_id,))
    assert row["status"] == "rejected"
    assert row["cancel_reason"] == "Нет мест"

@pytest.mark.asyncio
async def test_cancel_not_found(db, patient_id):
    with pytest.raises(BookingError):
        await BookingService(db).cancel_appointment(patient_id, 99999, "x")

@pytest.mark.asyncio
async def test_cancel_already_cancelled(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.cancel_appointment(patient_id, appt_id, "first")
    with pytest.raises(InvalidAppointmentStateError):
        await svc.cancel_appointment(patient_id, appt_id, "second")

@pytest.mark.asyncio
async def test_cancel_by_admin_ignores_ownership(db, patient_id, second_patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.cancel_appointment(second_patient_id, appt_id, "Admin", is_admin=True)
    row = await db.fetchone("SELECT status FROM appointments WHERE id = ?", (appt_id,))
    assert row["status"] == "cancelled"

@pytest.mark.asyncio
async def test_reschedule_not_found(db, patient_id, next_workday):
    with pytest.raises(BookingError):
        await BookingService(db).reschedule_appointment(patient_id, 99999, next_workday, "10:00")

@pytest.mark.asyncio
async def test_reschedule_permission_denied(db, patient_id, second_patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    with pytest.raises(PermissionDeniedError):
        await svc.reschedule_appointment(second_patient_id, appt_id, next_workday, "10:00")

@pytest.mark.asyncio
async def test_reschedule_cancelled_raises(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.cancel_appointment(patient_id, appt_id, "done")
    with pytest.raises(InvalidAppointmentStateError):
        await svc.reschedule_appointment(patient_id, appt_id, next_workday, "10:00")

@pytest.mark.asyncio
async def test_reschedule_slot_unavailable(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    with pytest.raises(SlotUnavailableError):
        await svc.reschedule_appointment(patient_id, appt_id, next_workday, "00:00")

@pytest.mark.asyncio
async def test_reschedule_new_slot_busy(db, patient_id, second_patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "first")
    await svc.create_appointment(second_patient_id, 1, 1, next_workday, "09:30", "second")
    with pytest.raises(SlotUnavailableError):
        await svc.reschedule_appointment(patient_id, appt_id, next_workday, "09:30")

@pytest.mark.asyncio
async def test_reschedule_admin_ignores_ownership(db, patient_id, second_patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.reschedule_appointment(second_patient_id, appt_id, next_workday, "10:00", is_admin=True)
    row = await db.fetchone("SELECT appointment_time FROM appointments WHERE id = ?", (appt_id,))
    assert row["appointment_time"] == "10:00"

@pytest.mark.asyncio
async def test_completed_not_found(db):
    with pytest.raises(BookingError):
        await BookingService(db).mark_completed(1, 99999)

@pytest.mark.asyncio
async def test_completed_pending_raises(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    with pytest.raises(InvalidAppointmentStateError):
        await svc.mark_completed(1, appt_id)

@pytest.mark.asyncio
async def test_noshow_not_found(db):
    with pytest.raises(BookingError):
        await BookingService(db).mark_no_show(1, 99999)

@pytest.mark.asyncio
async def test_noshow_pending_raises(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    with pytest.raises(InvalidAppointmentStateError):
        await svc.mark_no_show(1, appt_id)

@pytest.mark.asyncio
async def test_list_active_only_default(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    rows = await svc.list_user_appointments(patient_id)
    assert any(r["id"] == appt_id for r in rows)

@pytest.mark.asyncio
async def test_list_all_history(db, patient_id, next_workday):
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "test")
    await svc.cancel_appointment(patient_id, appt_id, "done")
    active = await svc.list_user_appointments(patient_id, active_only=True)
    history = await svc.list_user_appointments(patient_id, active_only=False)
    assert not any(r["id"] == appt_id for r in active)
    assert any(r["id"] == appt_id for r in history)

@pytest.mark.asyncio
async def test_reschedule_slot_busy_race(db, patient_id, second_patient_id, next_workday, monkeypatch):
    """Race condition: get_available_slots passes but transaction finds slot busy."""
    svc = BookingService(db)
    appt_id = await svc.create_appointment(patient_id, 1, 1, next_workday, "09:00", "first")
    await svc.create_appointment(second_patient_id, 1, 1, next_workday, "09:30", "second")
    async def fake_slots(*a, **kw): return ["09:00", "09:30", "10:00"]
    monkeypatch.setattr(ScheduleService, "get_available_slots", fake_slots)
    with pytest.raises(SlotUnavailableError, match="занят"):
        await svc.reschedule_appointment(patient_id, appt_id, next_workday, "09:30")

@pytest.mark.asyncio
async def test_create_integrity_error_race(db, patient_id, second_patient_id, next_workday, monkeypatch):
    """Race condition path in create_appointment: busy-check bypassed, UNIQUE INDEX fires (lines 88-89)."""
    from contextlib import asynccontextmanager
    import aiosqlite
    svc = BookingService(db)
    # Commit a confirmed appointment directly so it lands in the partial unique index
    await db.execute(
        "INSERT INTO appointments(user_id,doctor_id,service_id,appointment_date,"
        "appointment_time,duration_minutes,status) VALUES(?,?,?,?,?,?,?)",
        (patient_id, 1, 1, next_workday, "09:00", 30, "confirmed"),
    )
    # Fake the busy-SELECT inside the transaction to simulate a race
    original_tx = db.immediate_transaction
    @asynccontextmanager
    async def patched_tx():
        async with original_tx() as conn:
            orig_exec = conn.execute
            async def fake_exec(query, params=()):
                if "SELECT id FROM appointments" in query and "status IN" in query:
                    class _C:
                        async def fetchone(self): return None
                    return _C()
                return await orig_exec(query, params)
            conn.execute = fake_exec
            yield conn
    db.immediate_transaction = patched_tx
    async def fake_slots(*a, **kw): return ["09:00", "09:30"]
    monkeypatch.setattr(ScheduleService, "get_available_slots", fake_slots)
    # The INSERT must now violate the unique index -> lines 88-89
    with pytest.raises(SlotUnavailableError):
        await svc.create_appointment(second_patient_id, 1, 1, next_workday, "09:00", "race")
    # restore
    db.immediate_transaction = original_tx
