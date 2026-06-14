from __future__ import annotations
import pytest
from datetime import date, timedelta, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from bot.states.booking_states import BookingStates
from bot.services.booking import BookingError, SlotUnavailableError
from bot.db.queries import create_user


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _msg(text=None, user_id=10001, contact=None):
    m = AsyncMock()
    m.from_user = MagicMock(id=user_id)
    m.text = text
    m.contact = contact
    m.bot = AsyncMock()
    return m


def _cb(data="", user_id=10001):
    c = AsyncMock()
    c.from_user = MagicMock(id=user_id)
    c.data = data
    c.message = AsyncMock()
    c.bot = AsyncMock()
    return c


def _st(data=None):
    s = AsyncMock()
    s.get_data = AsyncMock(return_value=data or {})
    return s


def _patch_settings(**kw):
    defaults = dict(
        clinic_address="Addr 1", clinic_phone="+700", clinic_2gis_link="https://2gis.kz",
        privacy_policy_text="Privacy", admin_chat_id=99, notify_admin_on_booking=False,
        cancel_deadline_hours=2, clinic_timezone="Asia/Almaty"
    )
    defaults.update(kw)
    return patch("bot.handlers.patient.get_settings", return_value=MagicMock(**defaults))


# ===========================================================================
# start
# ===========================================================================

@pytest.mark.asyncio
async def test_start_new_user(db):
    from bot.handlers.patient import start
    m = _msg(user_id=9991)
    s = _st()
    await start(m, s, db)
    m.answer.assert_called_once()
    s.set_state.assert_called_with(BookingStates.consent)


@pytest.mark.asyncio
async def test_start_user_no_consent(db):
    from bot.handlers.patient import start
    uid = await create_user(db, 9992, consent_given=False)
    m = _msg(user_id=9992)
    s = _st()
    await start(m, s, db)
    m.answer.assert_called_once()
    s.set_state.assert_called_with(BookingStates.consent)


@pytest.mark.asyncio
async def test_start_user_with_consent(db, patient_id):
    from bot.handlers.patient import start
    m = _msg(user_id=1001)
    s = _st()
    await start(m, s, db)
    m.answer.assert_called_once()
    s.set_state.assert_not_called()


# ===========================================================================
# cancel
# ===========================================================================

@pytest.mark.asyncio
async def test_cancel():
    from bot.handlers.patient import cancel
    m = _msg()
    s = _st()
    await cancel(m, s)
    m.answer.assert_called_once()
    s.clear.assert_called_once()


# ===========================================================================
# consent_no / consent_yes
# ===========================================================================

@pytest.mark.asyncio
async def test_consent_no():
    from bot.handlers.patient import consent_no
    c = _cb("consent:no")
    s = _st()
    await consent_no(c, s)
    s.clear.assert_called_once()
    c.message.answer.assert_called_once()
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_consent_yes_new_user(db):
    from bot.handlers.patient import consent_yes
    c = _cb("consent:yes", user_id=8881)
    s = _st()
    await consent_yes(c, s, db)
    c.message.answer.assert_called_once()
    s.clear.assert_called_once()
    c.answer.assert_called_once()
    row = await db.fetchone("SELECT consent_given FROM users WHERE telegram_id = ?", (8881,))
    assert row and row["consent_given"] == 1


@pytest.mark.asyncio
async def test_consent_yes_existing_user(db, patient_id):
    from bot.handlers.patient import consent_yes
    c = _cb("consent:yes", user_id=1001)
    s = _st()
    await consent_yes(c, s, db)
    c.message.answer.assert_called_once()


# ===========================================================================
# address / privacy
# ===========================================================================

@pytest.mark.asyncio
async def test_address_callback():
    from bot.handlers.patient import address
    c = _cb("menu:address")
    with _patch_settings():
        await address(c)
    c.message.answer.assert_called_once()
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_privacy_message():
    from bot.handlers.patient import privacy
    m = _msg()
    with _patch_settings():
        await privacy(m)
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_privacy_callback():
    from bot.handlers.patient import privacy
    c = _cb("menu:privacy")
    # Patch _is_callback so test exercises the REAL callback branch
    with _patch_settings(), patch("bot.handlers.patient._is_callback", return_value=True):
        await privacy(c)
    c.message.answer.assert_called_once()  # text sent via target=event.message
    c.answer.assert_called_once()           # acknowledgement sent via event.answer()


# ===========================================================================
# revoke_consent / delete_me
# ===========================================================================

@pytest.mark.asyncio
async def test_revoke_consent(db, patient_id):
    from bot.handlers.patient import revoke_consent
    m = _msg(user_id=1001)
    s = _st()
    await revoke_consent(m, s, db)
    m.answer.assert_called_once()
    s.clear.assert_called_once()
    row = await db.fetchone("SELECT consent_given FROM users WHERE id = ?", (patient_id,))
    assert row["consent_given"] == 0


@pytest.mark.asyncio
async def test_delete_me(db, patient_id):
    from bot.handlers.patient import delete_me
    m = _msg(user_id=1001)
    s = _st()
    await delete_me(m, s, db)
    m.answer.assert_called_once()
    s.clear.assert_called_once()
    row = await db.fetchone("SELECT deleted_at FROM users WHERE id = ?", (patient_id,))
    assert row["deleted_at"] is not None

# ===========================================================================
# book_start
# ===========================================================================

@pytest.mark.asyncio
async def test_book_start_no_consent(db):
    from bot.handlers.patient import book_start
    c = _cb("menu:book", user_id=7771)
    s = _st()
    await book_start(c, s, db)
    s.set_state.assert_called_with(BookingStates.consent)
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_book_start_needs_name(db):
    from bot.handlers.patient import book_start
    uid = await create_user(db, 7772, consent_given=True)
    c = _cb("menu:book", user_id=7772)
    s = _st()
    await book_start(c, s, db)
    s.set_state.assert_called_with(BookingStates.name)


@pytest.mark.asyncio
async def test_book_start_has_profile(db, patient_id):
    from bot.handlers.patient import book_start
    c = _cb("menu:book", user_id=1001)
    s = _st()
    await book_start(c, s, db)
    s.set_state.assert_called_with(BookingStates.doctor)


@pytest.mark.asyncio
async def test_book_start_shows_doctors(db, patient_id, next_workday):
    from bot.handlers.patient import book_start
    # patient_id fixture has full_name set
    c = _cb("menu:book", user_id=1001)
    s = _st()
    await book_start(c, s, db)
    c.message.answer.assert_called()
    s.set_state.assert_called_with(BookingStates.doctor)


# ===========================================================================
# set_name / set_birth_date / set_phone
# ===========================================================================

@pytest.mark.asyncio
async def test_set_name_valid():
    from bot.handlers.patient import set_name
    m = _msg(text="Иван Петров")
    s = _st()
    await set_name(m, s)
    s.update_data.assert_called_once()
    s.set_state.assert_called_with(BookingStates.birth_date)


@pytest.mark.asyncio
async def test_set_name_too_short():
    from bot.handlers.patient import set_name
    m = _msg(text="A")
    s = _st()
    await set_name(m, s)
    m.answer.assert_called_once()
    s.set_state.assert_not_called()


@pytest.mark.asyncio
async def test_set_birth_date_valid():
    from bot.handlers.patient import set_birth_date
    m = _msg(text="01.01.1990")
    s = _st()
    await set_birth_date(m, s)
    s.update_data.assert_called_once()
    s.set_state.assert_called_with(BookingStates.phone)


@pytest.mark.asyncio
async def test_set_birth_date_invalid():
    from bot.handlers.patient import set_birth_date
    m = _msg(text="not-a-date")
    s = _st()
    await set_birth_date(m, s)
    m.answer.assert_called_once()
    s.set_state.assert_not_called()


@pytest.mark.asyncio
async def test_set_birth_date_future():
    from bot.handlers.patient import set_birth_date
    future = (date.today() + timedelta(days=365)).strftime("%d.%m.%Y")
    m = _msg(text=future)
    s = _st()
    await set_birth_date(m, s)
    m.answer.assert_called_once()
    s.set_state.assert_not_called()


@pytest.mark.asyncio
async def test_set_phone_text_valid(db):
    from bot.handlers.patient import set_phone
    uid = await create_user(db, 6661, consent_given=True)
    m = _msg(text="+77001234567", user_id=6661)
    s = _st(data={"full_name": "Test", "birth_date": "1990-01-01"})
    await set_phone(m, s, db)
    s.set_state.assert_called_with(BookingStates.doctor)


@pytest.mark.asyncio
async def test_set_phone_contact(db):
    from bot.handlers.patient import set_phone
    uid = await create_user(db, 6662, consent_given=True)
    contact = MagicMock(phone_number="+77001234568")
    m = _msg(user_id=6662)
    m.contact = contact
    s = _st(data={"full_name": "Test", "birth_date": "1990-01-01"})
    await set_phone(m, s, db)
    s.set_state.assert_called_with(BookingStates.doctor)


@pytest.mark.asyncio
async def test_set_phone_invalid():
    from bot.handlers.patient import set_phone
    m = _msg(text="bad")
    s = _st()
    await set_phone(m, s, db=None)
    m.answer.assert_called_once()
    s.set_state.assert_not_called()


# ===========================================================================
# choose_doctor / choose_service
# ===========================================================================

@pytest.mark.asyncio
async def test_choose_doctor(db):
    from bot.handlers.patient import choose_doctor
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    c = _cb("book:doctor:" + str(dr["id"]))
    s = _st()
    await choose_doctor(c, s, db)
    s.update_data.assert_called_once()
    s.set_state.assert_called_with(BookingStates.service)
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_choose_service(db):
    from bot.handlers.patient import choose_service
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    c = _cb("book:service:" + str(sv["id"]))
    s = _st()
    await choose_service(c, s)
    s.update_data.assert_called_once()
    s.set_state.assert_called_with(BookingStates.date)
    c.answer.assert_called_once()

# ===========================================================================
# choose_date / choose_time / purpose
# ===========================================================================

@pytest.mark.asyncio
async def test_choose_date_no_slots(db):
    from bot.handlers.patient import choose_date
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    c = _cb("book:date:2030-01-06")
    s = _st(data={"doctor_id": dr["id"], "service_id": sv["id"]})
    await choose_date(c, s, db)
    c.message.answer.assert_called_once()
    c.answer.assert_called()


@pytest.mark.asyncio
async def test_choose_date_with_slots(db, next_workday):
    from bot.handlers.patient import choose_date
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    c = _cb("book:date:" + next_workday)
    s = _st(data={"doctor_id": dr["id"], "service_id": sv["id"]})
    await choose_date(c, s, db)
    c.answer.assert_called()


@pytest.mark.asyncio
async def test_choose_time_slot_lock(db, patient_id, next_workday):
    from bot.handlers.patient import choose_time
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    c = _cb("book:time:09:00", user_id=1001)
    s = _st(data={"doctor_id": dr["id"], "service_id": sv["id"], "appointment_date": next_workday})
    await choose_time(c, s, db)
    c.answer.assert_called()


@pytest.mark.asyncio
async def test_choose_time_slot_busy(db, patient_id, next_workday):
    from bot.handlers.patient import choose_time
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "09:00")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "09:00", "t", lk)
    c = _cb("book:time:09:00", user_id=1001)
    s = _st(data={"doctor_id": dr["id"], "service_id": sv["id"], "appointment_date": next_workday})
    await choose_time(c, s, db)
    c.message.answer.assert_called_once()


@pytest.mark.asyncio
async def test_choose_purpose_quick_text():
    from bot.handlers.patient import choose_purpose_quick
    c = _cb("book:purpose:__text__")
    s = _st()
    await choose_purpose_quick(c, s, db=None)
    c.message.answer.assert_called_once()
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_choose_purpose_quick_preset(db):
    from bot.handlers.patient import choose_purpose_quick
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    data = {"doctor_id": dr["id"], "service_id": sv["id"], "appointment_date": "2030-01-01", "appointment_time": "09:00"}
    c = _cb("book:purpose:Осмотр")
    s = _st(data=data)
    await choose_purpose_quick(c, s, db)
    s.set_state.assert_called_with(BookingStates.confirm)


@pytest.mark.asyncio
async def test_set_purpose_valid(db):
    from bot.handlers.patient import set_purpose
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    data = {"doctor_id": dr["id"], "service_id": sv["id"], "appointment_date": "2030-01-01", "appointment_time": "09:00"}
    m = _msg(text="Боль зуба")
    s = _st(data=data)
    await set_purpose(m, s, db)
    s.set_state.assert_called_with(BookingStates.confirm)


@pytest.mark.asyncio
async def test_set_purpose_too_short():
    from bot.handlers.patient import set_purpose
    m = _msg(text="X")
    s = _st()
    await set_purpose(m, s, db=None)
    m.answer.assert_called_once()
    s.set_state.assert_not_called()


# ===========================================================================
# confirm / abort
# ===========================================================================

@pytest.mark.asyncio
async def test_confirm_booking_not_da():
    from bot.handlers.patient import confirm_booking
    m = _msg(text="нет")
    s = _st()
    await confirm_booking(m, s, db=None)
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_abort_booking():
    from bot.handlers.patient import abort_booking_callback
    c = _cb("book:abort")
    s = _st()
    await abort_booking_callback(c, s)
    s.clear.assert_called_once()
    c.message.answer.assert_called_once()
    c.answer.assert_called_once()


# ===========================================================================
# my_appointments
# ===========================================================================

@pytest.mark.asyncio
async def test_my_appointments_empty_msg(db):
    from bot.handlers.patient import my_appointments
    uid = await create_user(db, 5551, consent_given=True, full_name="Empty")
    m = _msg(user_id=5551)
    await my_appointments(m, db)
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_my_appointments_with_rows(db, patient_id, next_workday):
    from bot.handlers.patient import my_appointments
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "11:00")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "11:00", "t", lk)
    m = _msg(user_id=1001)
    await my_appointments(m, db)
    assert m.answer.call_count >= 1


@pytest.mark.asyncio
async def test_my_appointments_callback(db, patient_id, next_workday):
    from bot.handlers.patient import my_appointments
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "11:30")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "11:30", "t", lk)
    c = _cb("menu:appointments", user_id=1001)
    # Patch _is_callback: exercises callback branch (target=c.message, c.answer() at end)
    with patch("bot.handlers.patient._is_callback", return_value=True):
        await my_appointments(c, db)
    c.message.answer.assert_called()   # appointment cards sent via message
    c.answer.assert_called_once()       # acknowledgement sent


# ===========================================================================
# cancel_appointment_cb / cancel_appointment_confirm_cb
# ===========================================================================

@pytest.mark.asyncio
async def test_cancel_cb_not_found(db, patient_id):
    from bot.handlers.patient import cancel_appointment_cb
    c = _cb("appt:cancel:999999", user_id=1001)
    await cancel_appointment_cb(c, db)
    c.message.answer.assert_called_once()
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_cancel_cb_found(db, patient_id, next_workday):
    from bot.handlers.patient import cancel_appointment_cb
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "12:00")
    appt_id = await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "12:00", "t", lk)
    c = _cb("appt:cancel:" + str(appt_id), user_id=1001)
    await cancel_appointment_cb(c, db)
    c.message.answer.assert_called_once()


@pytest.mark.asyncio
async def test_cancel_confirm_past_deadline(db, patient_id):
    from bot.handlers.patient import cancel_appointment_confirm_cb
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    tz = ZoneInfo("Asia/Almaty")
    soon = datetime.now(tz) + timedelta(hours=1)
    await db.execute(
        "INSERT INTO appointments(user_id,doctor_id,service_id,appointment_date,appointment_time,duration_minutes,status)"
        " VALUES(?,?,?,?,?,30,?)",
        (patient_id, dr["id"], sv["id"], soon.strftime("%Y-%m-%d"), soon.strftime("%H:%M"), "confirmed"),
    )
    appt = await db.fetchone("SELECT id FROM appointments WHERE user_id=? ORDER BY id DESC LIMIT 1", (patient_id,))
    c = _cb("appt:cancel_confirm:" + str(appt["id"]), user_id=1001)
    with _patch_settings(cancel_deadline_hours=2):
        await cancel_appointment_confirm_cb(c, db)
    c.message.answer.assert_called_once()


# ===========================================================================
# reschedule_start
# ===========================================================================

@pytest.mark.asyncio
async def test_reschedule_start_not_found(db, patient_id):
    from bot.handlers.patient import reschedule_start
    c = _cb("appt:reschedule:999999", user_id=1001)
    s = _st()
    await reschedule_start(c, s, db)
    c.message.answer.assert_called_once()
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_reschedule_start_found(db, patient_id, next_workday):
    from bot.handlers.patient import reschedule_start
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    # Insert directly - bypasses slot-lock machinery completely
    cur = await db.execute(
        "INSERT INTO appointments(user_id,doctor_id,service_id,appointment_date,appointment_time,duration_minutes,status)"
        " VALUES(?,?,?,?,?,?,?)",
        (patient_id, int(dr["id"]), int(sv["id"]), next_workday, "15:00", 30, "confirmed"),
    )
    appt_id = cur.lastrowid
    c = _cb("appt:reschedule:" + str(appt_id), user_id=1001)
    s = _st()
    with _patch_settings(cancel_deadline_hours=2):
        await reschedule_start(c, s, db)
    s.update_data.assert_called()


# ===========================================================================
# back navigation
# ===========================================================================

@pytest.mark.asyncio
async def test_back_to_doctor(db):
    from bot.handlers.patient import back_to_doctor
    c = _cb("book:back:doctor")
    s = _st()
    await back_to_doctor(c, s, db)
    s.set_state.assert_called_with(BookingStates.doctor)
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_back_to_service_with_doctor(db):
    from bot.handlers.patient import back_to_service
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    c = _cb("book:back:service")
    s = _st(data={"doctor_id": dr["id"]})
    await back_to_service(c, s, db)
    s.set_state.assert_called_with(BookingStates.service)


@pytest.mark.asyncio
async def test_back_to_service_no_doctor(db):
    from bot.handlers.patient import back_to_service
    c = _cb("book:back:service")
    s = _st(data={})
    await back_to_service(c, s, db)
    s.set_state.assert_called_with(BookingStates.doctor)


@pytest.mark.asyncio
async def test_back_to_date():
    from bot.handlers.patient import back_to_date_selection
    c = _cb("book:back:date")
    s = _st()
    await back_to_date_selection(c, s)
    s.set_state.assert_called_with(BookingStates.date)
    c.answer.assert_called_once()
