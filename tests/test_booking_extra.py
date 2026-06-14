import pytest

from bot.db.queries import create_user, get_role, seed_super_admins
from bot.services.booking import BookingError, BookingService, SlotUnavailableError


@pytest.mark.asyncio
async def test_role_not_downgraded(db):
    await seed_super_admins(db, [777])
    await create_user(db, 777, consent_given=True)
    assert await get_role(db, 777) == "super_admin"


@pytest.mark.asyncio
async def test_invalid_service_rejected(db, patient_id, next_workday):
    with pytest.raises(BookingError):
        await BookingService(db).create_appointment(patient_id, 1, 9999, next_workday, "09:00")


@pytest.mark.asyncio
async def test_expired_lock_rejected(db, patient_id, next_workday):
    service = BookingService(db)
    lock_id = await service.acquire_slot_lock(patient_id, 1, 1, next_workday, "09:00", ttl_minutes=-1)
    with pytest.raises(SlotUnavailableError):
        await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация", lock_id)


@pytest.mark.asyncio
async def test_cancel_own_appointment(db, patient_id, next_workday):
    service = BookingService(db)
    appointment_id = await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация")
    await service.cancel_appointment(patient_id, appointment_id, "Планы изменились")
    appointment = await db.fetchone("SELECT status, cancel_reason FROM appointments WHERE id = ?", (appointment_id,))
    assert appointment["status"] == "cancelled"
    assert appointment["cancel_reason"] == "Планы изменились"


@pytest.mark.asyncio
async def test_reschedule_appointment(db, patient_id, next_workday):
    service = BookingService(db)
    appointment_id = await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация")
    await service.reschedule_appointment(patient_id, appointment_id, next_workday, "09:30", "Удобнее")
    appointment = await db.fetchone("SELECT appointment_time FROM appointments WHERE id = ?", (appointment_id,))
    assert appointment["appointment_time"] == "09:30"


@pytest.mark.asyncio
async def test_mark_completed_and_no_show(db, patient_id, second_patient_id, next_workday):
    service = BookingService(db)
    completed_id = await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация")
    noshow_id = await service.create_appointment(second_patient_id, 1, 1, next_workday, "09:30", "Консультация")
    await service.confirm_appointment(999, completed_id)
    await service.confirm_appointment(999, noshow_id)
    await service.mark_completed(999, completed_id)
    await service.mark_no_show(999, noshow_id)
    completed = await db.fetchone("SELECT status FROM appointments WHERE id = ?", (completed_id,))
    noshow = await db.fetchone("SELECT status FROM appointments WHERE id = ?", (noshow_id,))
    user = await db.fetchone("SELECT no_show_count FROM users WHERE id = ?", (second_patient_id,))
    assert completed["status"] == "completed"
    assert noshow["status"] == "no_show"
    assert user["no_show_count"] == 1
