from __future__ import annotations
import pytest
from bot.utils.validators import ValidationError, normalize_phone, validate_birth_date, validate_name, validate_short_text

def test_phone_7xx_no_plus():
    assert normalize_phone("77001234567") == "+77001234567"

def test_phone_10digits_no_prefix():
    assert normalize_phone("7001234567") == "+7001234567"

def test_phone_spaces_dashes():
    assert normalize_phone("+7 (700) 123-45-67") == "+77001234567"

def test_phone_too_short_raises():
    with pytest.raises(ValidationError):
        normalize_phone("123")

def test_phone_empty_raises():
    with pytest.raises(ValidationError):
        normalize_phone("")

def test_name_single_word_raises():
    with pytest.raises(ValidationError):
        validate_name("Иван")

def test_name_only_spaces_raises():
    with pytest.raises(ValidationError):
        validate_name("   ")

def test_name_with_hyphen():
    assert validate_name("Иван Иванов-Петров") == "Иван Иванов-Петров"

def test_name_latin():
    assert validate_name("John Smith") == "John Smith"

def test_birth_date_invalid_format_raises():
    with pytest.raises(ValidationError):
        validate_birth_date("1990-01-01")

def test_birth_date_future_raises():
    with pytest.raises(ValidationError):
        validate_birth_date("01.01.3000")

def test_birth_date_too_old_raises():
    with pytest.raises(ValidationError):
        validate_birth_date("01.01.1800")

def test_birth_date_valid():
    assert validate_birth_date("15.06.1990") == "1990-06-15"

def test_short_text_min():
    assert validate_short_text("аб") == "аб"

def test_short_text_too_short_raises():
    with pytest.raises(ValidationError):
        validate_short_text("а")

def test_short_text_too_long_raises():
    with pytest.raises(ValidationError):
        validate_short_text("а" * 301)

def test_short_text_strips_whitespace():
    assert validate_short_text("  привет   мир  ") == "привет мир"

def test_short_text_max():
    text = "а" * 300
    assert validate_short_text(text) == text
