from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from bot.config import get_settings
from bot.db.queries import Database, create_user, get_or_create_patient
from bot.keyboards.inline import (
    admin_confirm_keyboard,
    appointments_keyboard,
    booking_confirm_keyboard,
    cancel_confirm_keyboard,
    consent_keyboard,
    dates_keyboard,
    main_menu_keyboard,
    purpose_keyboard,
    rows_keyboard,
    times_keyboard,
    values_keyboard,
)
from bot.keyboards.reply import contact_keyboard
from bot.services.booking import BookingError, BookingService
from bot.utils.constants import ROLE_PATIENT
from bot.services.schedule import ScheduleService
from bot.states.booking_states import BookingStates
from bot.utils.formatters import appointment_card
from bot.utils.validators import ValidationError, normalize_phone, validate_birth_date, validate_name, validate_short_text

router = Router()


def _is_callback(event: object) -> bool:
    """Returns True if event is a CallbackQuery. Extracted for testability."""
    return isinstance(event, CallbackQuery)
logger = logging.getLogger(__name__)


@router.message(Command("start"))
async def start(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    user = await get_or_create_patient(db, message.from_user.id)
    # UX: skip consent screen for already-registered users
    if user.get("consent_given"):
        await message.answer("Добро пожаловать! Выберите действие.", reply_markup=main_menu_keyboard())
        return
    await message.answer(
        "Здравствуйте! Я виртуальный администратор стоматологической клиники. Для записи нужно согласие на обработку данных.",
        reply_markup=consent_keyboard(),
    )
    await state.set_state(BookingStates.consent)


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=main_menu_keyboard())


@router.callback_query(F.data == "consent:no")
async def consent_no(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Без согласия запись через бота невозможна. Свяжитесь с клиникой по телефону.")
    await callback.answer()


@router.callback_query(F.data == "consent:yes")
async def consent_yes(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await create_user(db, callback.from_user.id, consent_given=True)
    await state.clear()
    await callback.message.answer("Спасибо. Выберите действие.", reply_markup=main_menu_keyboard())
    await callback.answer()


@router.callback_query(F.data == "menu:address")
async def address(callback: CallbackQuery) -> None:
    settings = get_settings()
    await callback.message.answer(f"📍 Адрес: {settings.clinic_address}\n☎️ Телефон: {settings.clinic_phone}\n🗺 Карта: {settings.clinic_2gis_link}")
    await callback.answer()


@router.message(Command("privacy"))
@router.callback_query(F.data == "menu:privacy")
async def privacy(event: Message | CallbackQuery) -> None:
    text = (
        "Мы храним данные для организации приема: имя, телефон, дату рождения и историю записей.\n"
        "Команды: /revoke_consent для отзыва согласия, /delete_me для удаления данных."
    )
    target = event.message if _is_callback(event) else event
    await target.answer(text)
    if _is_callback(event):
        await event.answer()


@router.message(Command("revoke_consent"))
async def revoke_consent(message: Message, state: FSMContext, db: Database) -> None:
    user = await get_or_create_patient(db, message.from_user.id)
    await state.clear()
    await db.execute("UPDATE users SET consent_given = 0, updated_at = ? WHERE id = ?", (datetime.now(timezone.utc).isoformat(), user["id"]))
    await db.audit(user["id"], ROLE_PATIENT, "consent_revoked", "user", user["id"])
    await message.answer("Согласие отозвано. Для новой записи потребуется снова дать согласие.")


@router.message(Command("delete_me"))
async def delete_me(message: Message, state: FSMContext, db: Database) -> None:
    user = await get_or_create_patient(db, message.from_user.id)
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        "UPDATE appointments SET status = 'cancelled', cancel_reason = 'Аккаунт удален, запись отменена', updated_at = ? WHERE user_id = ? AND status IN ('pending_patient_confirmation', 'confirmed')",
        (now, user["id"])
    )
    await db.execute("UPDATE users SET deleted_at = ?, updated_at = ? WHERE id = ?", (now, now, user["id"]))
    await db.audit(user["id"], ROLE_PATIENT, "user_soft_deleted", "user", user["id"])
    await state.clear()
    await message.answer("Ваши данные помечены к удалению. Для восстановления свяжитесь с клиникой.")


@router.callback_query(F.data == "menu:book")
async def book_start(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    user = await get_or_create_patient(db, callback.from_user.id)
    if not user.get("consent_given"):
        await callback.message.answer(
            "Для записи необходимо дать согласие на обработку персональных данных.",
            reply_markup=consent_keyboard(),
        )
        await state.set_state(BookingStates.consent)
        await callback.answer()
        return
    if not user.get("full_name"):
        await callback.message.answer("Введите имя и фамилию.")
        await state.set_state(BookingStates.name)
    else:
        doctors = await db.fetchall("SELECT id, name FROM doctors WHERE is_active = 1 ORDER BY name")
        await callback.message.answer("Выберите врача.", reply_markup=rows_keyboard("book:doctor", doctors))
        await state.set_state(BookingStates.doctor)
    await callback.answer()


@router.message(BookingStates.name)
async def set_name(message: Message, state: FSMContext) -> None:
    try:
        name = validate_name(message.text or "")
    except ValidationError as exc:
        await message.answer(str(exc))
        return
    await state.update_data(full_name=name)
    await message.answer("Введите дату рождения в формате ДД.ММ.ГГГГ.")
    await state.set_state(BookingStates.birth_date)


@router.message(BookingStates.birth_date)
async def set_birth_date(message: Message, state: FSMContext) -> None:
    try:
        birth_date = validate_birth_date(message.text or "")
    except ValidationError as exc:
        await message.answer(str(exc))
        return
    await state.update_data(birth_date=birth_date)
    await message.answer("Введите телефон или отправьте контакт.", reply_markup=contact_keyboard())
    await state.set_state(BookingStates.phone)


@router.message(BookingStates.phone)
async def set_phone(message: Message, state: FSMContext, db: Database) -> None:
    raw_phone = message.contact.phone_number if message.contact else (message.text or "")
    try:
        phone = normalize_phone(raw_phone)
    except ValidationError as exc:
        await message.answer(str(exc))
        return
    data = await state.get_data()
    await create_user(db, message.from_user.id, full_name=data["full_name"], birth_date=data["birth_date"], phone=raw_phone, phone_normalized=phone, consent_given=True)
    doctors = await db.fetchall("SELECT id, name FROM doctors WHERE is_active = 1 ORDER BY name")
    await message.answer("Телефон сохранён.", reply_markup=ReplyKeyboardRemove())
    await message.answer("Выберите врача.", reply_markup=rows_keyboard("book:doctor", doctors))
    await state.set_state(BookingStates.doctor)


@router.callback_query(F.data.startswith("book:doctor:"))
async def choose_doctor(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    doctor_id = int(callback.data.split(":")[-1])
    await state.update_data(doctor_id=doctor_id)
    services = await db.fetchall("SELECT s.id, s.name FROM services s JOIN doctor_services ds ON ds.service_id = s.id WHERE ds.doctor_id = ? AND s.is_active = 1", (doctor_id,))
    await callback.message.answer("Выберите услугу.", reply_markup=rows_keyboard("book:service", services, back_callback="book:back:doctor"))
    await state.set_state(BookingStates.service)
    await callback.answer()


@router.callback_query(F.data.startswith("book:service:"))
async def choose_service(callback: CallbackQuery, state: FSMContext) -> None:
    service_id = int(callback.data.split(":")[-1])
    await state.update_data(service_id=service_id)
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(1, 15)]
    await callback.message.answer("Выберите дату.", reply_markup=dates_keyboard("book:date", days, back_callback="book:back:service"))
    await state.set_state(BookingStates.date)
    await callback.answer()


@router.callback_query(F.data.startswith("book:date:"))
async def choose_date(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    appointment_date = callback.data.split(":", 2)[-1]
    data = await state.get_data()
    slots = await ScheduleService(db).get_available_slots(data["doctor_id"], appointment_date, data["service_id"])
    if not slots:
        await callback.message.answer("На эту дату нет свободных слотов. Выберите другую дату.")
        await callback.answer()
        return
    await state.update_data(appointment_date=appointment_date)
    await callback.message.answer("Выберите время.", reply_markup=times_keyboard("book:time", slots, back_callback="book:back:date"))
    await state.set_state(BookingStates.time)
    await callback.answer()


@router.callback_query(F.data.startswith("book:time:"))
async def choose_time(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    appointment_time = callback.data.split(":", 2)[-1]
    data = await state.get_data()
    user = await get_or_create_patient(db, callback.from_user.id)
    try:
        lock_id = await BookingService(db).acquire_slot_lock(user["id"], data["doctor_id"], data["service_id"], data["appointment_date"], appointment_time)
    except BookingError as exc:
        await callback.message.answer(str(exc))
        await callback.answer()
        return
    await state.update_data(appointment_time=appointment_time, lock_id=lock_id)
    await callback.message.answer("Кратко опишите цель визита.", reply_markup=purpose_keyboard())
    await state.set_state(BookingStates.purpose)
    await callback.answer()


@router.callback_query(F.data.startswith("book:purpose:"), BookingStates.purpose)
async def choose_purpose_quick(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    purpose_value = callback.data[len("book:purpose:"):]
    if purpose_value == "__text__":
        await callback.message.answer("Введите цель визита текстом.")
        await callback.answer()
        return
    try:
        purpose = validate_short_text(purpose_value)
    except ValidationError as exc:
        await callback.message.answer(str(exc))
        await callback.answer()
        return
    await state.update_data(purpose=purpose)
    data = await state.get_data()
    doctor = await db.fetchone("SELECT name FROM doctors WHERE id = ?", (data["doctor_id"],))
    service = await db.fetchone("SELECT name, price FROM services WHERE id = ?", (data["service_id"],))
    doctor_name = doctor["name"] if doctor else str(data["doctor_id"])
    service_name = f"{service['name']} ({service['price']}₸)" if service else str(data["service_id"])
    text = (
        f"Проверьте запись:\n"
        f"Дата: {data['appointment_date']}  Время: {data['appointment_time']}\n"
        f"Врач: {doctor_name}\n"
        f"Услуга: {service_name}\n"
        f"Цель визита: {purpose}"
    )
    await callback.message.answer(text, reply_markup=booking_confirm_keyboard())
    await state.set_state(BookingStates.confirm)
    await callback.answer()


@router.message(BookingStates.purpose)
async def set_purpose(message: Message, state: FSMContext, db: Database) -> None:
    try:
        purpose = validate_short_text(message.text or "")
    except ValidationError as exc:
        await message.answer(str(exc))
        return
    await state.update_data(purpose=purpose)
    data = await state.get_data()
    doctor = await db.fetchone("SELECT name FROM doctors WHERE id = ?", (data["doctor_id"],))
    service = await db.fetchone("SELECT name, price FROM services WHERE id = ?", (data["service_id"],))
    doctor_name = doctor["name"] if doctor else str(data["doctor_id"])
    service_name = f"{service['name']} ({service['price']}₸)" if service else str(data["service_id"])
    text = (
        f"Проверьте запись:\n"
        f"Дата: {data['appointment_date']}  Время: {data['appointment_time']}\n"
        f"Врач: {doctor_name}\n"
        f"Услуга: {service_name}\n"
        f"Цель визита: {purpose}"
    )
    await message.answer(text, reply_markup=booking_confirm_keyboard())
    await state.set_state(BookingStates.confirm)


async def _create_booking_from_state(message: Message, state: FSMContext, db: Database, actor_telegram_id: int) -> None:
    data = await state.get_data()
    required = {"doctor_id", "service_id", "appointment_date", "appointment_time", "purpose", "lock_id"}
    if not required.issubset(data):
        await state.clear()
        await message.answer("Сценарий устарел. Начните запись заново.", reply_markup=main_menu_keyboard())
        return
    user = await get_or_create_patient(db, actor_telegram_id)
    active_row = await db.fetchone(
        "SELECT COUNT(*) AS c FROM appointments WHERE user_id = ? AND status IN ('pending_patient_confirmation', 'confirmed')",
        (user["id"],),
    )
    if active_row and active_row["c"] >= 3:
        await state.clear()
        await message.answer("У вас уже 3 активных записи. Сначала отмените или дождитесь подтверждения имеющихся.", reply_markup=main_menu_keyboard())
        return
    try:
        appointment_id = await BookingService(db).create_appointment(user["id"], data["doctor_id"], data["service_id"], data["appointment_date"], data["appointment_time"], data["purpose"], data["lock_id"])
    except BookingError as exc:
        await message.answer(str(exc))
        return
    settings = get_settings()
    try:
        await message.bot.send_message(
            settings.admin_chat_id,
            f"📅 Новая заявка №{appointment_id}: пользователь {actor_telegram_id}, дата {data['appointment_date']} {data['appointment_time']}, цель: {data['purpose']}",
            reply_markup=admin_confirm_keyboard(appointment_id),
        )
    except TelegramAPIError as exc:
        logger.warning("admin notification failed", exc_info=exc)
    await state.clear()
    await message.answer(f"✅ Заявка создана. Номер: {appointment_id}. Администратор подтвердит запись.", reply_markup=main_menu_keyboard())


@router.message(BookingStates.confirm)
async def confirm_booking(message: Message, state: FSMContext, db: Database) -> None:
    if (message.text or "").strip().lower() not in {"да", "yes"}:
        await message.answer("Нажмите кнопку подтверждения или напишите ДА. Для отмены используйте /cancel.")
        return
    await _create_booking_from_state(message, state, db, message.from_user.id)


@router.callback_query(F.data == "book:confirm", BookingStates.confirm)
async def confirm_booking_callback(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await _create_booking_from_state(callback.message, state, db, callback.from_user.id)
    await callback.answer()


@router.callback_query(F.data == "book:abort")
async def abort_booking_callback(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.message.answer("Запись отменена.", reply_markup=main_menu_keyboard())
    await callback.answer()


@router.message(Command("myappointments"))
@router.callback_query(F.data == "menu:appointments")
async def my_appointments(event: Message | CallbackQuery, db: Database) -> None:
    user = await get_or_create_patient(db, event.from_user.id)
    rows = await BookingService(db).list_user_appointments(user["id"])
    target = event.message if _is_callback(event) else event
    if not rows:
        await target.answer("Активных записей нет.", reply_markup=main_menu_keyboard())
    else:
        # Safety: send cards individually to avoid 4096-char Telegram limit
        for row in rows:
            await target.answer(appointment_card(row), reply_markup=appointments_keyboard([row]))
    if _is_callback(event):
        await event.answer()


@router.callback_query(F.data.startswith("appt:cancel:"))
async def cancel_appointment_cb(callback: CallbackQuery, db: Database) -> None:
    appointment_id = int(callback.data.split(":")[-1])
    user = await get_or_create_patient(db, callback.from_user.id)
    appointment = await db.fetchone("SELECT * FROM appointments WHERE id = ? AND user_id = ?", (appointment_id, user["id"]))
    if not appointment:
        await callback.message.answer("Запись не найдена или уже недоступна.")
        await callback.answer()
        return
    await callback.message.answer(f"Вы точно хотите отменить запись №{appointment_id}?", reply_markup=cancel_confirm_keyboard(appointment_id))
    await callback.answer()


@router.callback_query(F.data.startswith("appt:cancel_confirm:"))
async def cancel_appointment_confirm_cb(callback: CallbackQuery, db: Database) -> None:
    appointment_id = int(callback.data.split(":")[-1])
    user = await get_or_create_patient(db, callback.from_user.id)
    appointment = await db.fetchone("SELECT * FROM appointments WHERE id = ? AND user_id = ?", (appointment_id, user["id"]))
    if not appointment:
        await callback.message.answer("Запись не найдена или уже недоступна.")
        await callback.answer()
        return
    settings = get_settings()
    appointment_dt = datetime.fromisoformat(f"{appointment['appointment_date']}T{appointment['appointment_time']}:00")
    tz = ZoneInfo(settings.clinic_timezone)
    now_local = datetime.now(tz).replace(tzinfo=None)
    if now_local > appointment_dt - timedelta(hours=settings.cancel_deadline_hours):
        await callback.message.answer(f"До приема осталось слишком мало времени. Для отмены позвоните: {settings.clinic_phone}")
        await callback.answer()
        return
    try:
        await BookingService(db).cancel_appointment(user["id"], appointment_id, "Отменено пациентом")
        await callback.message.answer("Запись отменена.", reply_markup=main_menu_keyboard())
    except BookingError as exc:
        await callback.message.answer(str(exc))
    await callback.answer()


@router.callback_query(F.data.startswith("appt:reschedule:"))
async def reschedule_start(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    appointment_id = int(callback.data.split(":")[-1])
    user = await get_or_create_patient(db, callback.from_user.id)
    appointment = await db.fetchone("SELECT * FROM appointments WHERE id = ? AND user_id = ?", (appointment_id, user["id"]))
    if not appointment:
        await callback.message.answer("Запись не найдена или уже недоступна.")
        await callback.answer()
        return
    settings = get_settings()
    appt_dt = datetime.fromisoformat(f"{appointment['appointment_date']}T{appointment['appointment_time']}:00")
    tz = ZoneInfo(settings.clinic_timezone)
    now_local = datetime.now(tz).replace(tzinfo=None)
    if now_local > appt_dt - timedelta(hours=settings.cancel_deadline_hours):
        await callback.message.answer(f"До приема осталось мало времени. Для переноса позвоните: {settings.clinic_phone}")
        await callback.answer()
        return
    await state.update_data(reschedule_appointment_id=appointment_id)
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(1, 15)]
    await callback.message.answer("Выберите новую дату.", reply_markup=dates_keyboard("reschedule:date", days))
    await state.set_state(BookingStates.reschedule_date)
    await callback.answer()


@router.callback_query(F.data.startswith("reschedule:date:"), BookingStates.reschedule_date)
async def reschedule_date(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    new_date = callback.data.split(":", 2)[-1]
    data = await state.get_data()
    appointment = await db.fetchone("SELECT * FROM appointments WHERE id = ?", (data["reschedule_appointment_id"],))
    if not appointment:
        await state.clear()
        await callback.message.answer("Запись не найдена.")
        await callback.answer()
        return
    slots = await ScheduleService(db).get_available_slots(appointment["doctor_id"], new_date, appointment["service_id"])
    if not slots:
        await callback.message.answer("На эту дату нет свободных слотов. Выберите другую дату.")
        await callback.answer()
        return
    await state.update_data(reschedule_date=new_date)
    await callback.message.answer("Выберите новое время.", reply_markup=times_keyboard("reschedule:time", slots))
    await state.set_state(BookingStates.reschedule_time)
    await callback.answer()


@router.callback_query(F.data.startswith("reschedule:time:"), BookingStates.reschedule_time)
async def reschedule_time(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    new_time = callback.data.split(":", 2)[-1]
    data = await state.get_data()
    user = await get_or_create_patient(db, callback.from_user.id)
    try:
        await BookingService(db).reschedule_appointment(user["id"], data["reschedule_appointment_id"], data["reschedule_date"], new_time, "Перенос пациентом")
        # BUG-018: notify admin about patient reschedule
        settings = get_settings()
        try:
            await callback.bot.send_message(
                settings.admin_chat_id,
                f"График №{data['reschedule_appointment_id']} изменён пациентом: {data['reschedule_date']} {new_time}",
            )
        except Exception:
            pass
        await callback.message.answer("Запись перенесена.", reply_markup=main_menu_keyboard())
    except BookingError as exc:
        await callback.message.answer(str(exc))
    await state.clear()
    await callback.answer()

# ── Back-navigation handlers for the booking flow ──────────────────────
@router.callback_query(F.data == "book:back:doctor")
async def back_to_doctor(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    """Return to doctor selection step."""
    doctors = await db.fetchall("SELECT id, name FROM doctors WHERE is_active = 1 ORDER BY name")
    await callback.message.answer("Выберите врача.", reply_markup=rows_keyboard("book:doctor", doctors))
    await state.set_state(BookingStates.doctor)
    await callback.answer()


@router.callback_query(F.data == "book:back:service")
async def back_to_service(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    """Return to service selection step."""
    data = await state.get_data()
    doctor_id = data.get("doctor_id")
    if not doctor_id:
        doctors = await db.fetchall("SELECT id, name FROM doctors WHERE is_active = 1 ORDER BY name")
        await callback.message.answer("Выберите врача.", reply_markup=rows_keyboard("book:doctor", doctors))
        await state.set_state(BookingStates.doctor)
        await callback.answer()
        return
    services = await db.fetchall(
        "SELECT s.id, s.name FROM services s JOIN doctor_services ds ON ds.service_id = s.id WHERE ds.doctor_id = ? AND s.is_active = 1",
        (doctor_id,),
    )
    await callback.message.answer("Выберите услугу.", reply_markup=rows_keyboard("book:service", services, back_callback="book:back:doctor"))
    await state.set_state(BookingStates.service)
    await callback.answer()


@router.callback_query(F.data == "book:back:date")
async def back_to_date_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Return to date selection step."""
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(1, 15)]
    await callback.message.answer("Выберите дату.", reply_markup=dates_keyboard("book:date", days, back_callback="book:back:service"))
    await state.set_state(BookingStates.date)
    await callback.answer()
