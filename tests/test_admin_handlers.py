from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, MagicMock, patch


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _msg(text=None, user_id=1001):
    m = AsyncMock()
    m.from_user = MagicMock(id=user_id)
    m.text = text
    m.bot = AsyncMock()
    return m


def _cb(data="", user_id=1001):
    c = AsyncMock()
    c.from_user = MagicMock(id=user_id)
    c.data = data
    c.message = AsyncMock()
    c.bot = AsyncMock()
    return c


def _patch_cfg(**kw):
    defaults = dict(
        admin_chat_id=1001, super_admin_id_list=[1001],
        database_path="/tmp/bot.db", backup_dir="/tmp/backup",
        backup_retention_count=5, backup_min_age_hours=0,
    )
    defaults.update(kw)
    return patch("bot.handlers.admin.get_settings", return_value=MagicMock(**defaults))


# ===========================================================================
# admin_menu
# ===========================================================================

@pytest.mark.asyncio
async def test_admin_menu_allowed():
    from bot.handlers.admin import admin_menu
    m = _msg()
    await admin_menu(m, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_admin_menu_denied():
    from bot.handlers.admin import admin_menu
    m = _msg()
    await admin_menu(m, role="patient")
    m.answer.assert_called_once()


# ===========================================================================
# pending + pagination
# ===========================================================================

@pytest.mark.asyncio
async def test_pending_empty(db):
    from bot.handlers.admin import pending
    m = _msg()
    await pending(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_pending_with_rows(db, patient_id, next_workday):
    from bot.handlers.admin import pending
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "09:00")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "09:00", "t", lk)
    m = _msg()
    await pending(m, db, role="admin")
    assert m.answer.call_count >= 1


@pytest.mark.asyncio
async def test_pending_denied(db):
    from bot.handlers.admin import pending
    m = _msg()
    await pending(m, db, role="patient")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_pending_page_callback(db, patient_id, next_workday):
    from bot.handlers.admin import pending_page
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "09:30")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "09:30", "t", lk)
    c = _cb("admin:pending:0")
    await pending_page(c, db, role="admin")
    c.answer.assert_called_once()


# ===========================================================================
# admin_confirm / admin_reject
# ===========================================================================

@pytest.mark.asyncio
async def test_admin_confirm_success(db, patient_id, next_workday):
    from bot.handlers.admin import admin_confirm
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "10:00")
    appt_id = await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "10:00", "t", lk)
    await db.execute("UPDATE doctors SET user_id = ? WHERE id = ?", (patient_id, dr["id"]))
    c = _cb("admin:confirm:" + str(appt_id))
    c.bot.send_message = AsyncMock()
    with _patch_cfg():
        await admin_confirm(c, db, role="admin")
    c.message.answer.assert_called()
    c.answer.assert_called()


@pytest.mark.asyncio
async def test_admin_confirm_denied(db):
    from bot.handlers.admin import admin_confirm
    c = _cb("admin:confirm:1")
    await admin_confirm(c, db, role="patient")
    c.answer.assert_called_once()


@pytest.mark.asyncio
async def test_admin_reject_success(db, patient_id, next_workday):
    from bot.handlers.admin import admin_reject
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "10:30")
    appt_id = await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "10:30", "t", lk)
    c = _cb("admin:reject:" + str(appt_id))
    c.bot.send_message = AsyncMock()
    await admin_reject(c, db, role="admin")
    c.message.answer.assert_called()


# ===========================================================================
# today
# ===========================================================================

@pytest.mark.asyncio
async def test_today_empty(db):
    from bot.handlers.admin import today
    m = _msg()
    await today(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_today_with_appointments(db, patient_id):
    from bot.handlers.admin import today
    from datetime import date
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    today_iso = date.today().isoformat()
    await db.execute(
        "INSERT INTO appointments(user_id,doctor_id,service_id,appointment_date,appointment_time,duration_minutes,status)"
        " VALUES(?,?,?,?,?,30,?)",
        (patient_id, dr["id"], sv["id"], today_iso, "09:00", "confirmed"),
    )
    m = _msg()
    await today(m, db, role="admin")
    m.answer.assert_called_once()


# ===========================================================================
# stats
# ===========================================================================

@pytest.mark.asyncio
async def test_stats_no_filter(db):
    from bot.handlers.admin import stats
    m = _msg(text="/stats")
    await stats(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_stats_month_filter(db):
    from bot.handlers.admin import stats
    m = _msg(text="/stats 2024-01")
    await stats(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_stats_invalid_filter(db):
    from bot.handlers.admin import stats
    m = _msg(text="/stats bad-format")
    await stats(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_stats_denied(db):
    from bot.handlers.admin import stats
    m = _msg()
    await stats(m, db, role="patient")
    m.answer.assert_called_once()


# ===========================================================================
# doctors / services / schedule
# ===========================================================================

@pytest.mark.asyncio
async def test_list_doctors(db):
    from bot.handlers.admin import doctors
    m = _msg()
    await doctors(m, db, role="admin")
    m.answer.assert_called()


@pytest.mark.asyncio
async def test_list_services(db):
    from bot.handlers.admin import services
    m = _msg()
    await services(m, db, role="admin")
    m.answer.assert_called()


@pytest.mark.asyncio
async def test_list_schedule_empty(db):
    from bot.handlers.admin import schedule
    m = _msg(text="/schedule")
    await schedule(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_list_schedule_for_doctor(db):
    from bot.handlers.admin import schedule
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    m = _msg(text="/schedule " + str(dr["id"]))
    await schedule(m, db, role="admin")
    m.answer.assert_called()

# ===========================================================================
# add_doctor
# ===========================================================================

@pytest.mark.asyncio
async def test_add_doctor_valid(db):
    from bot.handlers.admin import add_doctor
    m = _msg(text="/add_doctor Иванов И.И.;Стоматолог")
    await add_doctor(m, db, role="admin")
    m.answer.assert_called_once()
    # Verify doctor created
    row = await db.fetchone("SELECT id FROM doctors WHERE name = ?"
                            , ("Иванов И.И.",))
    assert row is not None


@pytest.mark.asyncio
async def test_add_doctor_invalid_format(db):
    from bot.handlers.admin import add_doctor
    m = _msg(text="/add_doctor OnlyOnePart")
    await add_doctor(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_add_doctor_denied(db):
    from bot.handlers.admin import add_doctor
    m = _msg()
    await add_doctor(m, db, role="patient")
    m.answer.assert_called_once()


# ===========================================================================
# set_schedule
# ===========================================================================

@pytest.mark.asyncio
async def test_set_schedule_valid(db):
    from bot.handlers.admin import set_schedule
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    m = _msg(text="/set_schedule " + str(dr["id"]) + " 1 09:00 18:00")
    await set_schedule(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_set_schedule_invalid_time(db):
    from bot.handlers.admin import set_schedule
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    m = _msg(text="/set_schedule " + str(dr["id"]) + " 1 badtime 18:00")
    await set_schedule(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_set_schedule_invalid_args(db):
    from bot.handlers.admin import set_schedule
    m = _msg(text="/set_schedule")
    await set_schedule(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_set_schedule_denied(db):
    from bot.handlers.admin import set_schedule
    m = _msg()
    await set_schedule(m, db, role="patient")
    m.answer.assert_called_once()


# ===========================================================================
# set_doctor_user
# ===========================================================================

@pytest.mark.asyncio
async def test_set_doctor_user_not_super_admin(db):
    from bot.handlers.admin import set_doctor_user
    m = _msg()
    with patch("bot.handlers.admin.get_settings",
               return_value=MagicMock(super_admin_id_list=[])):
        await set_doctor_user(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_set_doctor_user_valid(db):
    from bot.handlers.admin import set_doctor_user
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    m = _msg(text="/set_doctor_user " + str(dr["id"]) + " 12345")
    with patch("bot.handlers.admin.get_settings",
               return_value=MagicMock(super_admin_id_list=[1001])):
        await set_doctor_user(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_set_doctor_user_invalid_args(db):
    from bot.handlers.admin import set_doctor_user
    m = _msg(text="/set_doctor_user")
    with patch("bot.handlers.admin.get_settings",
               return_value=MagicMock(super_admin_id_list=[1001])):
        await set_doctor_user(m, db, role="admin")
    m.answer.assert_called_once()


# ===========================================================================
# add_service
# ===========================================================================

@pytest.mark.asyncio
async def test_add_service_valid(db):
    from bot.handlers.admin import add_service
    m = _msg(text="/add_service Собирка | 30 | 5000")
    await add_service(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_add_service_invalid(db):
    from bot.handlers.admin import add_service
    m = _msg(text="/add_service BadFormat")
    await add_service(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_add_service_denied():
    from bot.handlers.admin import add_service
    m = _msg()
    await add_service(m, db=None, role="patient")
    m.answer.assert_called_once()


# ===========================================================================
# add_day_off
# ===========================================================================

@pytest.mark.asyncio
async def test_add_day_off_valid(db):
    from bot.handlers.admin import add_day_off
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    m = _msg(text="/add_day_off " + str(dr["id"]) + " 2030-12-31")
    await add_day_off(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_add_day_off_invalid_date(db):
    from bot.handlers.admin import add_day_off
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    m = _msg(text="/add_day_off " + str(dr["id"]) + " not-a-date")
    await add_day_off(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_add_day_off_no_args(db):
    from bot.handlers.admin import add_day_off
    m = _msg(text="/add_day_off")
    await add_day_off(m, db, role="admin")
    m.answer.assert_called_once()


# ===========================================================================
# export_csv
# ===========================================================================

@pytest.mark.asyncio
async def test_export_no_filter(db):
    from bot.handlers.admin import export_csv
    m = _msg(text="/export")
    m.answer_document = AsyncMock()
    await export_csv(m, db, role="admin")
    # Should send either file or warning
    assert m.answer.call_count + m.answer_document.call_count >= 1


@pytest.mark.asyncio
async def test_export_month_filter(db, patient_id, next_workday):
    from bot.handlers.admin import export_csv
    from bot.services.booking import BookingService
    dr = await db.fetchone("SELECT id FROM doctors LIMIT 1")
    sv = await db.fetchone("SELECT id FROM services LIMIT 1")
    lk = await BookingService(db).acquire_slot_lock(patient_id, dr["id"], sv["id"], next_workday, "14:30")
    await BookingService(db).create_appointment(patient_id, dr["id"], sv["id"], next_workday, "14:30", "t", lk)
    from datetime import date
    month_str = date.today().strftime("%Y-%m")
    m = _msg(text="/export " + month_str)
    m.answer_document = AsyncMock()
    await export_csv(m, db, role="admin")
    assert m.answer.call_count + m.answer_document.call_count >= 1


@pytest.mark.asyncio
async def test_export_invalid_filter(db):
    from bot.handlers.admin import export_csv
    m = _msg(text="/export bad-month")
    await export_csv(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_export_denied():
    from bot.handlers.admin import export_csv
    m = _msg()
    await export_csv(m, db=None, role="patient")
    m.answer.assert_called_once()


# ===========================================================================
# backup
# ===========================================================================

@pytest.mark.asyncio
async def test_backup_success(db, tmp_path):
    import sqlite3
    from bot.handlers.admin import backup
    # Create a real SQLite file for backup service to copy
    real_db = str(tmp_path / "bot.sqlite3")
    conn = sqlite3.connect(real_db)
    conn.close()
    m = _msg()
    with patch("bot.handlers.admin.get_settings") as ms:
        ms.return_value.database_path = real_db
        ms.return_value.backup_dir = str(tmp_path / "backups")
        ms.return_value.backup_retention_count = 5
        ms.return_value.backup_min_age_hours = 0
        await backup(m, db, role="admin")
    m.answer.assert_called_once()


@pytest.mark.asyncio
async def test_backup_denied():
    from bot.handlers.admin import backup
    m = _msg()
    await backup(m, db=None, role="patient")
    m.answer.assert_called_once()
