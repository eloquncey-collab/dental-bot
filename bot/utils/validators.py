from __future__ import annotations

import re
from datetime import date, datetime

PHONE_RE = re.compile(r"[^0-9+]")
NAME_RE = re.compile(r"^[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі\-\s]{2,100}$")


class ValidationError(ValueError):
    pass


def normalize_phone(value: str) -> str:
    cleaned = PHONE_RE.sub("", value.strip())
    if cleaned.startswith("8") and len(cleaned) == 11:
        cleaned = "+7" + cleaned[1:]
    elif cleaned.startswith("7") and len(cleaned) == 11:
        cleaned = "+" + cleaned
    if not cleaned.startswith("+") and len(cleaned) >= 10:
        cleaned = "+" + cleaned
    digits = re.sub(r"\D", "", cleaned)
    if not (cleaned.startswith("+") and 10 <= len(digits) <= 15):
        raise ValidationError("Некорректный номер телефона")
    return "+" + digits


def validate_name(value: str) -> str:
    name = " ".join(value.strip().split())
    if not NAME_RE.match(name) or len(name.split()) < 2:
        raise ValidationError("Введите имя и фамилию")
    return name


def validate_birth_date(value: str) -> str:
    try:
        parsed = datetime.strptime(value.strip(), "%d.%m.%Y").date()
    except ValueError as exc:
        raise ValidationError("Дата должна быть в формате ДД.ММ.ГГГГ") from exc
    today = date.today()
    if parsed >= today:
        raise ValidationError("Дата рождения не может быть в будущем")
    if today.year - parsed.year > 120:
        raise ValidationError("Проверьте дату рождения")
    return parsed.isoformat()


def validate_short_text(value: str, min_len: int = 2, max_len: int = 300) -> str:
    text = " ".join(value.strip().split())
    if not (min_len <= len(text) <= max_len):
        raise ValidationError(f"Текст должен быть от {min_len} до {max_len} символов")
    return text
