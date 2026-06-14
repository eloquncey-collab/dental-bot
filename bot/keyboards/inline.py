from __future__ import annotations

from datetime import date

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

_WDAY = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def consent_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Даю согласие", callback_data="consent:yes")],
        [InlineKeyboardButton(text="❌ Не даю согласие", callback_data="consent:no")],
    ])


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🦷 Записаться", callback_data="menu:book"),
         InlineKeyboardButton(text="📅 Мои записи", callback_data="menu:appointments")],
        [InlineKeyboardButton(text="📍 Адрес", callback_data="menu:address"),
         InlineKeyboardButton(text="🔐 Данные", callback_data="menu:privacy")],
    ])


def rows_keyboard(prefix: str, rows: list[dict], text_key: str = "name", sub_key: str | None = None, back_callback: str | None = None) -> InlineKeyboardMarkup:
    buttons = []
    for row in rows:
        label = str(row[text_key])
        if sub_key and row.get(sub_key):
            label += f" · {row[sub_key]}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"{prefix}:{row['id']}")])
    if back_callback:
        buttons.append([InlineKeyboardButton(text="← Назад", callback_data=back_callback)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def dates_keyboard(prefix: str, days: list[str], cols: int = 3, back_callback: str | None = None) -> InlineKeyboardMarkup:
    """Grid of dates. Format: 'Завтра 14.06' / 'Пн 15.06'."""
    today = date.today()
    tomorrow = today + __import__('datetime').timedelta(days=1)
    buttons: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for iso in days:
        d = date.fromisoformat(iso)
        if d == today:
            label = f"Сегодня {d.day:02d}.{d.month:02d}"
        elif d == tomorrow:
            label = f"Завтра {d.day:02d}.{d.month:02d}"
        else:
            label = f"{_WDAY[d.weekday()]} {d.day:02d}.{d.month:02d}"
        row.append(InlineKeyboardButton(text=label, callback_data=f"{prefix}:{iso}"))
        if len(row) == cols:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    if back_callback:
        buttons.append([InlineKeyboardButton(text="← Назад", callback_data=back_callback)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def times_keyboard(prefix: str, slots: list[str], cols: int = 4, back_callback: str | None = None) -> InlineKeyboardMarkup:
    """Grid of time slots, cols per row."""
    buttons: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for slot in slots:
        row.append(InlineKeyboardButton(text=slot, callback_data=f"{prefix}:{slot}"))
        if len(row) == cols:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    if back_callback:
        buttons.append([InlineKeyboardButton(text="← Назад", callback_data=back_callback)])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def purpose_keyboard() -> InlineKeyboardMarkup:
    """Quick-pick visit purpose."""
    opts = [
        ("🔍 Осмотр", "Первичный осмотр"),
        ("🦷 Лечение", "Лечение зуба"),
        ("✨ Гигиена", "Профессиональная гигиена"),
        ("😵 Боль", "Острая боль"),
        ("💬 Консульт", "Консультация"),
        ("✏️ Другое", "__text__"),
    ]
    row1 = [InlineKeyboardButton(text=opts[0][0], callback_data=f"book:purpose:{opts[0][1]}"),
            InlineKeyboardButton(text=opts[1][0], callback_data=f"book:purpose:{opts[1][1]}")]
    row2 = [InlineKeyboardButton(text=opts[2][0], callback_data=f"book:purpose:{opts[2][1]}"),
            InlineKeyboardButton(text=opts[3][0], callback_data=f"book:purpose:{opts[3][1]}")]
    row3 = [InlineKeyboardButton(text=opts[4][0], callback_data=f"book:purpose:{opts[4][1]}"),
            InlineKeyboardButton(text=opts[5][0], callback_data="book:purpose:__text__")]
    return InlineKeyboardMarkup(inline_keyboard=[row1, row2, row3])


def values_keyboard(prefix: str, values: list[str]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=v, callback_data=f"{prefix}:{v}")] for v in values])


def appointments_keyboard(rows: list[dict]) -> InlineKeyboardMarkup:
    keyboard = []
    for row in rows:
        appt_id = row["id"]
        keyboard.append([
            InlineKeyboardButton(text="🔄 Перенести", callback_data=f"appt:reschedule:{appt_id}"),
            InlineKeyboardButton(text="❌ Отменить", callback_data=f"appt:cancel:{appt_id}"),
        ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def admin_appointment_keyboard(appointment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Выполнено", callback_data=f"doctor:completed:{appointment_id}")],
        [InlineKeyboardButton(text="👻 No-show", callback_data=f"doctor:noshow:{appointment_id}")],
    ])


def booking_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data="book:confirm"),
         InlineKeyboardButton(text="❌ Отменить", callback_data="book:abort")],
    ])


def cancel_confirm_keyboard(appointment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Да, отменить", callback_data=f"appt:cancel_confirm:{appointment_id}"),
         InlineKeyboardButton(text="← Назад", callback_data="menu:appointments")],
    ])


def admin_confirm_keyboard(appointment_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"admin:confirm:{appointment_id}"),
         InlineKeyboardButton(text="❌ Отклонить", callback_data=f"admin:reject:{appointment_id}")],
    ])


def pagination_keyboard(prev_callback: str | None, next_callback: str | None) -> InlineKeyboardMarkup | None:
    """Navigation row with optional Prev / Next buttons."""
    row = []
    if prev_callback:
        row.append(InlineKeyboardButton(text="← Назад", callback_data=prev_callback))
    if next_callback:
        row.append(InlineKeyboardButton(text="→ Далее", callback_data=next_callback))
    if not row:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[row])
