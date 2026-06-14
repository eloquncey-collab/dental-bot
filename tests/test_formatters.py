from __future__ import annotations
from datetime import date
import pytest
from bot.utils.formatters import appointment_card, format_date, today_iso

def test_format_date_basic():
    assert format_date("2026-06-15") == "15.06.2026"

def test_format_date_leading_zeros():
    assert format_date("2026-01-05") == "05.01.2026"

def test_today_iso_returns_today():
    result = today_iso()
    assert result == date.today().isoformat()
    assert len(result) == 10
    assert result[4] == "-"

def test_appointment_card_with_full_fields():
    appt = {
        "id": 42,
        "doctor_name": "Иванова А.А.",
        "service_name": "Консультация",
        "appointment_date": "2026-06-15",
        "appointment_time": "10:00",
        "status": "confirmed",
    }
    card = appointment_card(appt)
    assert "42" in card
    assert "Иванова" in card
    assert "Консультация" in card
    assert "15.06.2026" in card
    assert "10:00" in card
    assert "confirmed" in card

def test_appointment_card_fallback_to_ids():
    appt = {
        "id": 7,
        "doctor_id": 3,
        "service_id": 5,
        "appointment_date": "2026-07-01",
        "appointment_time": "09:30",
        "status": "pending_patient_confirmation",
    }
    card = appointment_card(appt)
    assert "7" in card
    assert "3" in card
    assert "5" in card
