from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from bot.services.booking import BookingError


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _msg(user_id=1001):
    m = AsyncMock()
    m.from_user = MagicMock(id=user_id)
    m.bot = AsyncMock()
    return m


def _cb(data="", user_id=1001):
    c = AsyncMock()
    c.from_user = MagicMock(id=user_id)
    c.data = data
    c.message = AsyncMock()
    c.bot = AsyncMock()
    return c


# ---------------------------------------------------------------------------
# doctor_menu
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_doctor_menu_allowed(db, patient_id, next_workday):
    from bot.handlers.doctor import doctor_menu
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    # create appointment
    from bot.services.booking import BookingService
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "09:00")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "09:00", "test", lk)
    # set doctor telegram_id
    await db.execute("UPDATE doctors SET user_id = ? WHERE id = ?", (patient_id, dr["id"]))
    m = _msg(1001)
    await doctor_menu(m, db, role="doctor")
    m.answer.assert_called()


@pytest.mark.asyncio
async def test_doctor_menu_denied():
    from bot.handlers.doctor import doctor_menu
    m = _msg()
    await doctor_menu(m, db=None, role="patient")
    m.answer.assert_called_once()


# ---------------------------------------------------------------------------
# doctor_page (pagination)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_doctor_page_callback(db, patient_id, next_workday):
    from bot.handlers.doctor import doctor_page
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "09:30")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "09:30", "test", lk)
    await db.execute("UPDATE doctors SET user_id = ? WHERE id = ?", (patient_id, dr["id"]))
    c = _cb("doctor:page:0", user_id=1001)
    await doctor_page(c, db, role="doctor")
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_doctor_page_denied():
    from bot.handlers.doctor import doctor_page
    c = _cb("doctor:page:0")
    await doctor_page(c, db=None, role="patient")
    c.answer.assert_called_once()


# ---------------------------------------------------------------------------
# mark_completed
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_mark_completed_success(db, patient_id, next_workday):
    from bot.handlers.doctor import mark_completed
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "10:00")
    appt_id = await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "10:00", "t", lk)
    # confirm so we can mark complete
    await BookingService(db).confirm_appointment(dr["id"], appt_id)
    await db.execute("UPDATE doctors SET user_id = ? WHERE id = ?", (patient_id, dr["id"]))
    c = _cb(f"doctor:completed:{appt_id}", user_id=1001)
    c.bot.send_message = AsyncMock()
    await mark_completed(c, db, role="doctor")
    c.message.answer.assert_called()
    c.answer.assert_called()


@pytest.mark.asyncio
async def test_mark_completed_no_access(db):
    from bot.handlers.doctor import mark_completed
    c = _cb("doctor:completed:999", user_id=1001)
    await mark_completed(c, db, role="doctor")
    c.answer.assert_called()


@pytest.mark.asyncio
async def test_mark_completed_denied():
    from bot.handlers.doctor import mark_completed
    c = _cb("doctor:completed:1")
    await mark_completed(c, db=None, role="patient")
    c.answer.assert_called_once()


# ---------------------------------------------------------------------------
# mark_no_show
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_mark_no_show_success(db, patient_id, next_workday):
    from bot.handlers.doctor import mark_no_show
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "10:30")
    appt_id = await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "10:30", "t", lk)
    await BookingService(db).confirm_appointment(dr["id"], appt_id)
    await db.execute("UPDATE doctors SET user_id = ? WHERE id = ?", (patient_id, dr["id"]))
    c = _cb(f"doctor:noshow:{appt_id}", user_id=1001)
    await mark_no_show(c, db, role="doctor")
    c.message.answer.assert_called()


@pytest.mark.asyncio
async def test_mark_no_show_denied():
    from bot.handlers.doctor import mark_no_show
    c = _cb("doctor:noshow:1")
    await mark_no_show(c, db=None, role="patient")
    c.answer.assert_called_once()
