import pytest

from bot.services.booking import BookingService, InvalidAppointmentStateError


@pytest.mark.asyncio
async def test_admin_confirm_and_reject_flow(db, patient_id, second_patient_id, next_workday):
    service = BookingService(db)
    first_id = await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация")
    second_id = await service.create_appointment(second_patient_id, 1, 1, next_workday, "09:30", "Консультация")

    await service.confirm_appointment(999, first_id)
    await service.reject_appointment(999, second_id)

    first = await db.fetchone("SELECT status FROM appointments WHERE id = ?", (first_id,))
    second = await db.fetchone("SELECT status FROM appointments WHERE id = ?", (second_id,))
    assert first["status"] == "confirmed"
    assert second["status"] == "rejected"


@pytest.mark.asyncio
async def test_cannot_complete_pending_appointment(db, patient_id, next_workday):
    service = BookingService(db)
    appointment_id = await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация")
    with pytest.raises(InvalidAppointmentStateError):
        await service.mark_completed(999, appointment_id)


@pytest.mark.asyncio
async def test_cannot_confirm_twice(db, patient_id, next_workday):
    service = BookingService(db)
    appointment_id = await service.create_appointment(patient_id, 1, 1, next_workday, "09:00", "Консультация")
    await service.confirm_appointment(999, appointment_id)
    with pytest.raises(InvalidAppointmentStateError):
        await service.confirm_appointment(999, appointment_id)
