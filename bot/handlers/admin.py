from __future__ import annotations
import re

from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from bot.config import get_settings
from bot.db.queries import Database, create_user
from bot.services.backup import BackupService
from bot.services.booking import BookingError, BookingService
from bot.services.export import ExportService
from bot.utils.constants import ROLE_ADMIN, ROLE_DOCTOR, ROLE_SUPER_ADMIN

router = Router()


def _is_admin(role: str) -> bool:
    return role in {ROLE_ADMIN, ROLE_SUPER_ADMIN}


def _is_super_admin(role: str) -> bool:
    return role == ROLE_SUPER_ADMIN


async def _notify_patient(message: Message, db: Database, appointment_id: int, text: str) -> None:
    row = await db.fetchone(
        """
        SELECT u.telegram_id FROM appointments a JOIN users u ON u.id = a.user_id
        WHERE a.id = ?
        """,
        (appointment_id,),
    )
    if not row:
        return
    try:
        await message.bot.send_message(row["telegram_id"], text)
    except TelegramAPIError:
        pass


@router.message(Command("admin"))
async def admin_menu(message: Message, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    await message.answer(
        "Админ-команды:\n"
        "/today, /stats, /export, /backup\n"
        "/pending, /doctors, /services, /schedule\n"
        "/add_doctor ФИО;специальность\n"
        "/set_doctor_user <doctor_id> <telegram_id>\n"
        "/set_schedule <doctor_id> <weekday> <HH:MM> <HH:MM> <slot>\n"
        "/add_service Название;длительность;цена\n"
        "/add_day_off <doctor_id> <YYYY-MM-DD> <причина>"
    )


_PENDING_PAGE_SIZE = 5


async def _show_pending_page(target: Message, db: Database, offset: int = 0) -> None:
    """Send paginated pending appointments (BUG-010)."""
    from bot.keyboards.inline import admin_confirm_keyboard, pagination_keyboard
    rows = await db.fetchall(
        """
        SELECT a.*, u.full_name, u.phone_normalized, d.name AS doctor_name, s.name AS service_name
        FROM appointments a JOIN users u ON u.id = a.user_id JOIN doctors d ON d.id = a.doctor_id JOIN services s ON s.id = a.service_id
        WHERE a.status = 'pending_patient_confirmation'
        ORDER BY a.appointment_date, a.appointment_time LIMIT ? OFFSET ?
        """,
        (_PENDING_PAGE_SIZE + 1, offset),
    )
    if not rows:
        msg = "Заявок на подтверждение нет." if offset == 0 else "Больше заявок нет."
        await target.answer(msg)
        return
    has_more = len(rows) > _PENDING_PAGE_SIZE
    for row in rows[:_PENDING_PAGE_SIZE]:
        await target.answer(
            f"Заявка №{row['id']}\n"
            f"Пациент: {row['full_name']} {row['phone_normalized']}\n"
            f"Врач: {row['doctor_name']}\nУслуга: {row['service_name']}\n"
            f"Дата: {row['appointment_date']} {row['appointment_time']}",
            reply_markup=admin_confirm_keyboard(row["id"]),
        )
    nav = pagination_keyboard(
        prev_callback=f"admin:pending:page:{offset - _PENDING_PAGE_SIZE}" if offset > 0 else None,
        next_callback=f"admin:pending:page:{offset + _PENDING_PAGE_SIZE}" if has_more else None,
    )
    if nav:
        await target.answer(f"Стр. {offset // _PENDING_PAGE_SIZE + 1}. Листайте →", reply_markup=nav)


@router.message(Command("pending"))
async def pending(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    await _show_pending_page(message, db, offset=0)


@router.callback_query(F.data.startswith("admin:pending:page:"))
async def pending_page(callback: CallbackQuery, db: Database, role: str) -> None:
    if not _is_admin(role):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    offset = int(callback.data.split(":")[-1])
    await _show_pending_page(callback.message, db, offset=offset)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:confirm:"))
async def admin_confirm(callback: CallbackQuery, db: Database, role: str) -> None:
    if not _is_admin(role):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    appointment_id = int(callback.data.split(":")[-1])
    try:
        await BookingService(db).confirm_appointment(callback.from_user.id, appointment_id)
        await _notify_patient(callback.message, db, appointment_id, "✅ Ваша запись подтверждена администратором.")
        await callback.message.answer(f"Заявка №{appointment_id} подтверждена.")
    except BookingError as exc:
        await callback.message.answer(str(exc))
    await callback.answer()


@router.callback_query(F.data.startswith("admin:reject:"))
async def admin_reject(callback: CallbackQuery, db: Database, role: str) -> None:
    if not _is_admin(role):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    appointment_id = int(callback.data.split(":")[-1])
    try:
        await BookingService(db).reject_appointment(callback.from_user.id, appointment_id)
        await _notify_patient(callback.message, db, appointment_id, "❌ К сожалению, выбранное время недоступно. Администратор свяжется с вами.")
        await callback.message.answer(f"Заявка №{appointment_id} отклонена.")
    except BookingError as exc:
        await callback.message.answer(str(exc))
    await callback.answer()


@router.message(Command("today"))
async def today(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    from zoneinfo import ZoneInfo
    today_date = datetime.now(ZoneInfo(get_settings().clinic_timezone)).date().isoformat()
    # BUG-008: count only active appointments today
    rows = await db.fetchall(
        "SELECT COUNT(*) AS c FROM appointments WHERE appointment_date = ? AND status IN ('pending_patient_confirmation', 'confirmed')",
        (today_date,),
    )
    all_rows = await db.fetchall(
        "SELECT status, COUNT(*) AS c FROM appointments WHERE appointment_date = ? GROUP BY status",
        (today_date,),
    )
    breakdown = ", ".join(f"{r['status']}: {r['c']}" for r in all_rows) or "нет записей"
    await message.answer(f"Активных записей сегодня: {rows[0]['c']}\n\nПо статусам: {breakdown}")


@router.message(Command("stats"))
async def stats(message: Message, db: Database, role: str) -> None:
    """Rich statistics. Usage: /stats [YYYY-MM]"""
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return

    parts = (message.text or "").split()
    date_filter = ""
    params: list[str] = []
    date_label = " (все время)"
    if len(parts) >= 2:
        raw = parts[1]
        if re.match(r"^\d{4}-\d{2}$", raw):
            date_filter = "AND a.appointment_date LIKE ?"
            params = [f"{raw}-%"]
            date_label = f" ({raw})"
        else:
            await message.answer("Формат: /stats [YYYY-MM] например /stats 2025-06")
            return

    base_q = f"FROM appointments a WHERE 1=1 {date_filter}"

    async def _count(where: str) -> int:
        row = await db.fetchone(f"SELECT COUNT(*) AS c {base_q} AND {where}", params)
        return row["c"] if row else 0

    total    = await db.fetchone(f"SELECT COUNT(*) AS c {base_q}", params)
    total_c  = total["c"] if total else 0
    pending  = await _count("a.status = 'pending_patient_confirmation'")
    confirmed = await _count("a.status = 'confirmed'")
    completed = await _count("a.status = 'completed'")
    cancelled = await _count("a.status = 'cancelled'")
    noshow   = await _count("a.status = 'no_show'")

    rev_row = await db.fetchone(
        f"SELECT COALESCE(SUM(s.price), 0) AS r FROM appointments a "
        f"JOIN services s ON s.id = a.service_id WHERE a.status = 'completed' {date_filter}",
        params,
    )
    revenue = rev_row["r"] if rev_row else 0

    conversion = f"{completed / total_c * 100:.1f}%" if total_c else "—"

    top_doctors = await db.fetchall(
        f"SELECT d.name, COUNT(*) AS visits FROM appointments a "
        f"JOIN doctors d ON d.id = a.doctor_id WHERE a.status IN ('completed', 'confirmed') {date_filter}"
        " GROUP BY d.id ORDER BY visits DESC LIMIT 5",
        params,
    )

    lines = [
        f"📊 Статистика{date_label}",
        "",
        f"Всего записей: {total_c}",
        f"  ⏳ Заявки: {pending}",
        f"  ✅ Подтверждены: {confirmed}",
        f"  ✔️ Завершены: {completed}",
        f"  🚫 Отмены: {cancelled}",
        f"  👻 No-show: {noshow}",
        f"Конверсия: {conversion}",
        f"💰 Выручка: {revenue:,} ₸",
    ]
    if top_doctors:
        lines.append("")
        lines.append("👨‍⚕️ Топ врачей:")
        for d in top_doctors:
            lines.append(f"  {d['name']}: {d['visits']} виз")
    await message.answer("\n".join(lines))


@router.message(Command("doctors"))
async def doctors(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    rows = await db.fetchall("SELECT d.id, d.name, d.specialty, d.is_active, u.telegram_id FROM doctors d LEFT JOIN users u ON u.id = d.user_id ORDER BY d.id")
    lines = [f"#{r['id']} {r['name']} ({r['specialty']}) tg={r['telegram_id'] or '-'} active={r['is_active']}" for r in rows]
    if not lines:
        await message.answer("Врачей нет")
        return
    # BUG-017: split into chunks to stay within Telegram 4096-char limit
    chunk, chunks = [], []
    for line in lines:
        if sum(len(l) for l in chunk) + len(line) > 3800:
            chunks.append(chunk); chunk = []
        chunk.append(line)
    if chunk: chunks.append(chunk)
    for c in chunks: await message.answer("\n".join(c))


@router.message(Command("services"))
async def services(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    rows = await db.fetchall("SELECT id, name, duration_minutes, price, is_active FROM services ORDER BY id")
    lines = [f"#{r['id']} {r['name']} {r['duration_minutes']} мин {r['price']} active={r['is_active']}" for r in rows]
    if not lines:
        await message.answer("Услуг нет")
        return
    # BUG-017: split into chunks to stay within Telegram 4096-char limit
    chunk, chunks = [], []
    for line in lines:
        if sum(len(l) for l in chunk) + len(line) > 3800:
            chunks.append(chunk); chunk = []
        chunk.append(line)
    if chunk: chunks.append(chunk)
    for c in chunks: await message.answer("\n".join(c))


@router.message(Command("schedule"))
async def schedule(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    rows = await db.fetchall("SELECT s.*, d.name AS doctor_name FROM schedules s JOIN doctors d ON d.id = s.doctor_id ORDER BY s.doctor_id, s.weekday LIMIT 50")
    text = "\n".join(f"{r['doctor_name']} weekday={r['weekday']} {r['start_time']}-{r['end_time']} slot={r['slot_minutes']}" for r in rows) or "Расписания нет"
    await message.answer(text)


@router.message(Command("add_doctor"))
async def add_doctor(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    raw = (message.text or "").replace("/add_doctor", "", 1).strip()
    parts = [p.strip() for p in raw.split(";")]
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        await message.answer("Формат: /add_doctor ФИО;специальность")
        return
    cur = await db.execute("INSERT INTO doctors(name, specialty) VALUES (?, ?)", (parts[0], parts[1]))
    doctor_id = cur.lastrowid
    services = await db.fetchall("SELECT id FROM services WHERE is_active = 1")
    for service in services:
        await db.execute("INSERT OR IGNORE INTO doctor_services(doctor_id, service_id) VALUES (?, ?)", (doctor_id, service["id"]))
    await message.answer(f"Врач добавлен. ID: {doctor_id}")


@router.message(Command("set_schedule"))
async def set_schedule(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    parts = (message.text or "").split()
    if len(parts) != 6:
        await message.answer("Формат: /set_schedule <doctor_id> <weekday> <HH:MM> <HH:MM> <slot>")
        return
    try:
        doctor_id, weekday, slot = int(parts[1]), int(parts[2]), int(parts[5])
    except ValueError:
        await message.answer("Формат: /set_schedule <doctor_id> <weekday> <HH:MM> <HH:MM> <slot> (числа — целые)")
        return
    start_time, end_time = parts[3], parts[4]
    _TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    if not _TIME_RE.match(start_time) or not _TIME_RE.match(end_time):
        await message.answer("Формат времени: HH:MM (например 09:00)")
        return
    if start_time >= end_time:
        await message.answer("Начало рабочего дня должно быть раньше окончания")
        return
    if not (5 <= slot <= 240):
        await message.answer("Длительность слота должна быть от 5 до 240 минут")
        return
    if not (0 <= weekday <= 6):
        await message.answer("День недели (weekday) должен быть от 0 (Пн) до 6 (Вс)")
        return
    # BUG-019: validate doctor exists before modifying schedule
    if not await db.fetchone("SELECT id FROM doctors WHERE id = ?", (doctor_id,)):
        await message.answer(f"Врач с ID {doctor_id} не найден.")
        return
    await db.execute("DELETE FROM schedules WHERE doctor_id = ? AND weekday = ?", (doctor_id, weekday))
    await db.execute(
        "INSERT INTO schedules(doctor_id, weekday, start_time, end_time, slot_minutes) VALUES (?, ?, ?, ?, ?)",
        (doctor_id, weekday, start_time, end_time, slot),
    )
    await message.answer("Расписание обновлено.")


@router.message(Command("set_doctor_user"))
async def set_doctor_user(message: Message, db: Database, role: str) -> None:
    if not _is_super_admin(role):
        await message.answer("Только super_admin может привязать врача.")
        return
    parts = (message.text or "").split()
    if len(parts) != 3:
        await message.answer("Формат: /set_doctor_user <doctor_id> <telegram_id>")
        return
    try:
        doctor_id, telegram_id = int(parts[1]), int(parts[2])
    except ValueError:
        await message.answer("Формат: /set_doctor_user <doctor_id> <telegram_id> (оба поля — целые числа)")
        return
    user_id = await create_user(db, telegram_id, role=ROLE_DOCTOR, consent_given=True)
    await db.execute("UPDATE doctors SET user_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (user_id, doctor_id))
    await db.audit(user_id, ROLE_SUPER_ADMIN, "doctor_user_linked", "doctor", doctor_id, {"telegram_id": telegram_id})
    await message.answer("Врач привязан к Telegram и получил роль doctor.")


@router.message(Command("add_service"))
async def add_service(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    raw = (message.text or "").replace("/add_service", "", 1).strip()
    parts = [p.strip() for p in raw.split(";")]
    if len(parts) != 3:
        await message.answer("Формат: /add_service Название;длительность;цена")
        return
    try:
        duration = int(parts[1])
        price = int(parts[2])
    except ValueError:
        await message.answer("Формат: /add_service Название;длительность;цена (длительность и цена — целые числа)")
        return
    await db.execute("INSERT INTO services(name, duration_minutes, price) VALUES (?, ?, ?)", (parts[0], duration, price))
    await message.answer("Услуга добавлена.")


@router.message(Command("add_day_off"))
async def add_day_off(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    parts = (message.text or "").split(maxsplit=3)
    if len(parts) < 3:
        await message.answer("Формат: /add_day_off <doctor_id> <YYYY-MM-DD> <причина>")
        return
    reason = parts[3] if len(parts) > 3 else "Выходной"
    try:
        doctor_id_do = int(parts[1])
    except ValueError:
        await message.answer("Формат: /add_day_off <doctor_id> <YYYY-MM-DD> <причина> (doctor_id — целое число)")
        return
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', parts[2]):
        await message.answer("Формат даты: YYYY-MM-DD (например 2025-07-01)")
        return
    try:
        datetime.strptime(parts[2], "%Y-%m-%d")
    except ValueError:
        await message.answer("Неверная дата. Формат: YYYY-MM-DD")
        return
    # BUG-019: validate doctor exists before adding day off
    if not await db.fetchone("SELECT id FROM doctors WHERE id = ?", (doctor_id_do,)):
        await message.answer(f"Врач с ID {doctor_id_do} не найден.")
        return
    await db.execute("INSERT OR REPLACE INTO doctor_days_off(doctor_id, day_off_date, reason) VALUES (?, ?, ?)", (doctor_id_do, parts[2], reason))
    await message.answer("Выходной добавлен.")


@router.message(Command("export"))
async def export_csv(message: Message, db: Database, role: str) -> None:
    """Export appointments as CSV. Usage: /export or /export YYYY-MM"""
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    parts = (message.text or "").split()
    date_prefix: str | None = None
    if len(parts) >= 2:
        raw = parts[1]
        if re.match(r"^\d{4}-\d{2}$", raw):
            date_prefix = raw
        else:
            await message.answer("Формат: /export [YYYY-MM]")
            return
    await message.answer("Экспорт содержит персональные данные. Передавайте файл только уполномоченным сотрудникам.")
    import calendar
    if date_prefix:
        year, mon = int(date_prefix.split("-")[0]), int(date_prefix.split("-")[1])
        last_day = calendar.monthrange(year, mon)[1]
        date_from = f"{date_prefix}-01"
        date_to   = f"{date_prefix}-{last_day:02d}"
        content = await ExportService(db).appointments_csv(date_from=date_from, date_to=date_to)
    else:
        content = await ExportService(db).appointments_csv()
    await db.audit(message.from_user.id, role, "appointments_exported", "appointments", details={"date_prefix": date_prefix})
    filename = f"appointments_{date_prefix}.csv" if date_prefix else "appointments.csv"
    await message.answer_document(BufferedInputFile(content.encode("utf-8-sig"), filename=filename))


@router.message(Command("backup"))
async def backup(message: Message, db: Database, role: str) -> None:
    if not _is_admin(role):
        await message.answer("Недостаточно прав.")
        return
    settings = get_settings()
    path = await BackupService(db, settings.database_path, settings.backup_dir, settings.backup_retention_count, settings.backup_min_age_hours).create_backup()
    await message.answer(f"✅ Backup создан: {path.name}")
