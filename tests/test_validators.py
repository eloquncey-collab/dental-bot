import pytest

from bot.utils.validators import ValidationError, normalize_phone, validate_birth_date, validate_name


def test_phone_normalization():
    assert normalize_phone("8 700 123 45 67") == "+77001234567"
    assert normalize_phone("+7 700 123 45 67") == "+77001234567"


def test_bad_phone_rejected():
    with pytest.raises(ValidationError):
        normalize_phone("123")


def test_name_validation():
    assert validate_name(" Иван   Петров ") == "Иван Петров"
    with pytest.raises(ValidationError):
        validate_name("Иван")


def test_birth_date_validation():
    assert validate_birth_date("01.01.1990") == "1990-01-01"
    with pytest.raises(ValidationError):
        validate_birth_date("3000-01-01")
