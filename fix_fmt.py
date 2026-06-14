from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime


def format_date(value: str) -> str:
    return datetime.strptime(value, "%Y-%m-%d").strftime("%d.%m.%Y")


def appointment_card(appointment: Mapping[str, object]) -> str:
    return (
        f"Запись №{appointment['id']}\n"
        f"Врач: {appointment.get('doctor_name', appointment.get('doctor_id'))}\n"
        f"Услуга: {appointment.get('service_name', appointment.get('service_id'))}\n"
        f"Дата: {format_date(str(appointment['appointment_date']))}\n"
        f"Время: {appointment['appointment_time']}\n"
        f"Статус: {appointment['status']}"
    )


def today_iso() -> str:
    return date.today().isoformat()


def escape_md(text: str) -> str:
    special = r"\_*[]()~`>#+-=|{}.!"
    return "".join(f"\\{c}" if c in special else c for c in str(text))


_STATUS_LABELS: dict[str, str] = {
    "pending_patient_confirmation": "⏳ Заявка",
    "confirmed": "✅ Подтверждено",
    "completed": "✔️ Завершено",
    "cancelled": "6ab Отменено",
    "no_show": "47b No-show",
    "rejected": "❌ Отклонено",
    "expired": "⌛ Истекло",
}


def status_label(status: str) -> str:
    return _STATUS_LABELS.get(status, status)


def appointment_card_admin(appointment: Mapping[str, object]) -> str:
    lines = [
        f"Запись №{appointment.get('id')} | {status_label(str(appointment.get('status', '')))}"  ,
        f"Дата: {format_date(str(appointment['appointment_date']))} {appointment['appointment_time']}"  ,
        f"Врач: {appointment.get('doctor_name', appointment.get('doctor_id', '?'))}"  ,
        f"Услуга: {appointment.get('service_name', appointment.get('service_id', '?'))}",
    ]
    if appointment.get("full_name"):
        lines.insert(1, f"Пациент: {appointment['full_name']} {appointment.get('phone_normalized', '')}")  
    if appointment.get("purpose"):
        lines.append(f"Цель: {appointment['purpose']}")  
    return "\n".join(lines)
