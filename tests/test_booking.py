import pytest

from bot.services.booking import BookingService, PermissionDeniedError, SlotUnavailableError
from bot.services.schedule import ScheduleService


@pytest.mark.asyncio
async def test_create_appointment_success(db, patient_id, next_workday):
    service = BookingService(db)
    slots = await service.schedule.get_available_slots(1, next_workday, 1)
    assert slots
    lock_id = await service.acquire_slot_lock(patient_id, 1, 1, next_workday, slots[0])
    appointment_id = await service.create_appointment(patient_id, 1, 1, next_workday, slots[0], "Консультация", lock_id)
    appointment = await db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
    assert appointment["status"] == "pending_patient_confirmation"
    await service.confirm_appointment(999, appointment_id)
    appointment = await db.fetchone("SELECT * FROM appointments WHERE id = ?", (appointment_id,))
    assert appointment["status"] == "confirmed"


@pytest.mark.asyncio
async def test_double_booking_rejected(db, patient_id, second_patient_id, next_workday):
    service = BookingService(db)
    slots = await service.schedule.get_available_slots(1, next_workday, 1)
    lock_id = await service.acquire_slot_lock(patient_id, 1, 1, next_workday, slots[0])
    await service.create_appointment(patient_id, 1, 1, next_workday, slots[0], "Консультация", lock_id)
    with pytest.raises(SlotUnavailableError):
        await service.acquire_slot_lock(second_patient_id, 1, 1, next_workday, slots[0])


@pytest.mark.asyncio
async def test_soft_lock_blocks_slot(db, patient_id, second_patient_id, next_workday):
    service = BookingService(db)
    slots = await service.schedule.get_available_slots(1, next_workday, 1)
    await service.acquire_slot_lock(patient_id, 1, 1, next_workday, slots[0])
    with pytest.raises(SlotUnavailableError):
        await service.acquire_slot_lock(second_patient_id, 1, 1, next_workday, slots[0])


@pytest.mark.asyncio
async def test_cannot_cancel_other_user_appointment(db, patient_id, second_patient_id, next_workday):
    service = BookingService(db)
    slots = await service.schedule.get_available_slots(1, next_workday, 1)
    appointment_id = await service.create_appointment(patient_id, 1, 1, next_workday, slots[0], "Консультация")
    with pytest.raises(PermissionDeniedError):
        await service.cancel_appointment(second_patient_id, appointment_id, "bad")


@pytest.mark.asyncio
async def test_cannot_book_day_off(db, next_workday):
    await db.execute("INSERT INTO doctor_days_off(doctor_id, day_off_date, reason) VALUES (?, ?, ?)", (1, next_workday, "Отпуск"))
    slots = await ScheduleService(db).get_available_slots(1, next_workday, 1)
    assert slots == []


@pytest.mark.asyncio
async def test_cannot_book_break_time(db, next_workday):
    slots = await ScheduleService(db).get_available_slots(1, next_workday, 1)
    assert "13:00" not in slots
