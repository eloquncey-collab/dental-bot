from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.db.queries import Database
from bot.keyboards.inline import admin_appointment_keyboard
from bot.services.booking import BookingError, BookingService
from bot.utils.constants import ROLE_ADMIN, ROLE_DOCTOR, ROLE_SUPER_ADMIN

router = Router()


def _allowed(role: str) -> bool:
    return role in {ROLE_DOCTOR, ROLE_ADMIN, ROLE_SUPER_ADMIN}


def _is_admin(role: str) -> bool:
    return role in {ROLE_ADMIN, ROLE_SUPER_ADMIN}


async def _doctor_filter_sql(db: Database, telegram_id: int, role: str) -> tuple[str, tuple]:
    if _is_admin(role):
        return "", ()
    doctor = await db.fetchone(
        """
        SELECT d.id FROM doctors d JOIN users u ON u.id = d.user_id
        WHERE u.telegram_id = ? AND d.is_active = 1
        """,
        (telegram_id,),
    )
    if not doctor:
        return " AND 1 = 0", ()
    return " AND a.doctor_id = ?", (doctor["id"],)


async def _can_doctor_access(db: Database, telegram_id: int, role: str, appointment_id: int) -> bool:
    if _is_admin(role):
        return True
    row = await db.fetchone(
        """
        SELECT a.id FROM appointments a
        JOIN doctors d ON d.id = a.doctor_id
        JOIN users u ON u.id = d.user_id
        WHERE a.id = ? AND u.telegram_id = ?
        """,
        (appointment_id, telegram_id),
    )
    return row is not None


_DOCTOR_PAGE_SIZE = 5


async def _show_doctor_page(target: Message, db: Database, telegram_id: int, role: str, offset: int = 0) -> None:
    """Paginated confirmed appointments for doctor/admin (BUG-010)."""
    from bot.keyboards.inline import admin_appointment_keyboard, pagination_keyboard
    extra_sql, params = await _doctor_filter_sql(db, telegram_id, role)
    rows = await db.fetchall(
        f"""
        SELECT a.*, u.full_name, d.name AS doctor_name, s.name AS service_name FROM appointments a
        JOIN users u ON u.id = a.user_id JOIN doctors d ON d.id = a.doctor_id JOIN services s ON s.id = a.service_id
        WHERE a.status = 'confirmed' {extra_sql}
        ORDER BY a.appointment_date, a.appointment_time LIMIT ? OFFSET ?
        """,
        (*params, _DOCTOR_PAGE_SIZE + 1, offset),
    )
    if not rows:
        msg = "Активных записей нет или врач не привязан к Telegram." if offset == 0 else "Больше записей нет."
        await target.answer(msg)
        return
    has_more = len(rows) > _DOCTOR_PAGE_SIZE
    for row in rows[:_DOCTOR_PAGE_SIZE]:
        await target.answer(
            f"№{row['id']} {row['appointment_date']} {row['appointment_time']}\n"
            f"Пациент: {row['full_name']}\nВрач: {row['doctor_name']}\nУслуга: {row['service_name']}",
            reply_markup=admin_appointment_keyboard(row["id"]),
        )
    nav = pagination_keyboard(
        prev_callback=f"doctor:page:{offset - _DOCTOR_PAGE_SIZE}" if offset > 0 else None,
        next_callback=f"doctor:page:{offset + _DOCTOR_PAGE_SIZE}" if has_more else None,
    )
    if nav:
        await target.answer(f"Стр. {offset // _DOCTOR_PAGE_SIZE + 1}. Листайте →", reply_markup=nav)


@router.message(Command("doctor"))
async def doctor_menu(message: Message, db: Database, role: str) -> None:
    if not _allowed(role):
        await message.answer("Недостаточно прав.")
        return
    await _show_doctor_page(message, db, message.from_user.id, role, offset=0)


@router.callback_query(F.data.startswith("doctor:page:"))
async def doctor_page(callback: CallbackQuery, db: Database, role: str) -> None:
    if not _allowed(role):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    offset = int(callback.data.split(":")[-1])
    await _show_doctor_page(callback.message, db, callback.from_user.id, role, offset=offset)
    await callback.answer()


@router.callback_query(F.data.startswith("doctor:completed:"))
async def mark_completed(callback: CallbackQuery, db: Database, role: str) -> None:
    if not _allowed(role):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    appointment_id = int(callback.data.split(":")[-1])
    if not await _can_doctor_access(db, callback.from_user.id, role, appointment_id):
        await callback.answer("Нет доступа к этой записи", show_alert=True)
        return
    try:
        await BookingService(db).mark_completed(callback.from_user.id, appointment_id)
        await callback.message.answer("Прием отмечен как выполненный.")
        _pt = await db.fetchone(
            "SELECT u.telegram_id, u.do_not_disturb FROM appointments a"
            " JOIN users u ON u.id = a.user_id WHERE a.id = ?", (appointment_id,),
        )
        if _pt and not _pt["do_not_disturb"]:
            try:
                await callback.bot.send_message(
                    int(_pt["telegram_id"]),
                    "✅ Ваш приём завершён. Спасибо, что выбрали нашу клинику!",
                )
            except Exception:
                pass
    except BookingError as exc:
        await callback.message.answer(str(exc))
    await callback.answer()


@router.callback_query(F.data.startswith("doctor:noshow:"))
async def mark_no_show(callback: CallbackQuery, db: Database, role: str) -> None:
    if not _allowed(role):
        await callback.answer("Недостаточно прав", show_alert=True)
        return
    appointment_id = int(callback.data.split(":")[-1])
    if not await _can_doctor_access(db, callback.from_user.id, role, appointment_id):
        await callback.answer("Нет доступа к этой записи", show_alert=True)
        return
    try:
        await BookingService(db).mark_no_show(callback.from_user.id, appointment_id)
        await callback.message.answer("Отмечено как no-show.")
    except BookingError as exc:
        await callback.message.answer(str(exc))
    await callback.answer()
