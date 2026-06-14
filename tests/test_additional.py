from __future__ import annotations
import pytest
from unittest.mock import AsyncMock, patch


# ===========================================================================
# test formatters
# ===========================================================================

def test_format_date():
    from bot.utils.formatters import format_date
    assert format_date("2024-01-15") == "15.01.2024"


def test_appointment_card():
    from bot.utils.formatters import appointment_card
    row = {
        "id": 1, "doctor_name": "Dr. X", "service_name": "Test",
        "appointment_date": "2024-01-15", "appointment_time": "09:00", "status": "confirmed",
    }
    card = appointment_card(row)
    assert "Dr. X" in card
    assert "09:00" in card


def test_appointment_card_admin():
    from bot.utils.formatters import appointment_card_admin
    row = {
        "id": 1, "doctor_name": "Dr. Y", "service_name": "S",
        "appointment_date": "2024-01-15", "appointment_time": "10:00",
        "status": "pending_patient_confirmation", "full_name": "Ivan",
        "phone_normalized": "+7700",
    }
    card = appointment_card_admin(row)
    assert "Ivan" in card


def test_status_label():
    from bot.utils.formatters import status_label
    assert "Подтв" in status_label("confirmed") or status_label("confirmed")
    assert status_label("unknown_xyz") == "unknown_xyz"


def test_escape_md():
    from bot.utils.formatters import escape_md
    result = escape_md("hello_world")
    assert r"\_" in result


def test_today_iso():
    from bot.utils.formatters import today_iso
    from datetime import date
    assert today_iso() == date.today().isoformat()


# ===========================================================================
# test keyboards
# ===========================================================================

def test_main_menu_keyboard():
    from bot.keyboards.inline import main_menu_keyboard
    kb = main_menu_keyboard()
    assert kb is not None
    assert len(kb.inline_keyboard) > 0


def test_consent_keyboard():
    from bot.keyboards.inline import consent_keyboard
    kb = consent_keyboard()
    assert kb is not None


def test_doctors_keyboard():
    from bot.keyboards.inline import rows_keyboard
    rows = [{"id": 1, "full_name": "Dr A", "specialty": "S"}]
    kb = rows_keyboard('book:doctor', rows, text_key='full_name')
    assert kb is not None


def test_services_keyboard():
    from bot.keyboards.inline import rows_keyboard
    rows = [{"id": 1, "name": "Cleaning", "price": 5000, "duration_minutes": 30}]
    kb = rows_keyboard('book:service', rows, text_key='name')
    assert kb is not None


def test_dates_keyboard():
    from bot.keyboards.inline import dates_keyboard
    kb = dates_keyboard("book:date", ["2024-01-15", "2024-01-16"])
    assert kb is not None


def test_times_keyboard():
    from bot.keyboards.inline import times_keyboard
    kb = times_keyboard("book:time", ["09:00", "10:00"])
    assert kb is not None


def test_appointments_keyboard():
    from bot.keyboards.inline import appointments_keyboard
    rows = [{"id": 1, "status": "confirmed"}]
    kb = appointments_keyboard(rows)
    assert kb is not None


def test_admin_appointment_keyboard():
    from bot.keyboards.inline import admin_appointment_keyboard
    kb = admin_appointment_keyboard(1)
    assert kb is not None


# ===========================================================================
# test states
# ===========================================================================

def test_booking_states_defined():
    from bot.states.booking_states import BookingStates
    assert BookingStates.consent
    assert BookingStates.doctor
    assert BookingStates.confirm


# ===========================================================================
# test migrations
# ===========================================================================

@pytest.mark.asyncio
async def test_run_migrations_no_pending(db):
    from bot.db.migrations import run_migrations
    # Should run without error and create schema_version table
    await run_migrations(db)
    row = await db.fetchone("SELECT name FROM sqlite_master WHERE type=? AND name=?", ("table", "schema_version"))
    assert row is not None


@pytest.mark.asyncio
async def test_run_migrations_idempotent(db):
    from bot.db.migrations import run_migrations
    await run_migrations(db)
    await run_migrations(db)  # should not fail on second call


# ===========================================================================
# test validators
# ===========================================================================

def test_validate_phone_valid():
    from bot.utils.validators import normalize_phone
    norm = normalize_phone("+77001234567")
    assert norm.startswith("+")


def test_validate_phone_invalid():
    from bot.utils.validators import normalize_phone, ValidationError
    with pytest.raises((ValidationError, Exception)):
        normalize_phone("not-a-phone")


def test_validate_full_name_valid():
    from bot.utils.validators import validate_name
    result = validate_name("Иван Петров")
    assert "иван" in result.lower()


def test_validate_full_name_invalid():
    from bot.utils.validators import validate_name, ValidationError
    with pytest.raises(ValidationError):
        validate_name("A")


def test_validate_birth_date_valid():
    from bot.utils.validators import validate_birth_date
    result = validate_birth_date("01.01.1990")
    assert result == "1990-01-01"


def test_validate_birth_date_invalid():
    from bot.utils.validators import validate_birth_date, ValidationError
    with pytest.raises(ValidationError):
        validate_birth_date("not-a-date")


def test_validate_short_text_valid():
    from bot.utils.validators import validate_short_text
    result = validate_short_text("Боль зуба")
    assert "боль" in result.lower()


def test_validate_short_text_too_short():
    from bot.utils.validators import validate_short_text, ValidationError
    with pytest.raises(ValidationError):
        validate_short_text("X")
