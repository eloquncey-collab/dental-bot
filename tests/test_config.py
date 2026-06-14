from __future__ import annotations
import pytest
from pathlib import Path
from unittest.mock import patch


def _mk(**kw):
    from bot.config import Settings
    defaults = dict(BOT_TOKEN="tok", ADMIN_CHAT_ID=1)
    defaults.update(kw)
    return Settings(**defaults)


def test_settings_basic():
    s = _mk()
    assert s.bot_token == "tok"
    assert s.admin_chat_id == 1
    assert s.log_level == "INFO"
    assert s.environment in ("development", "production", "staging")


def test_clinic_timezone_default():
    s = _mk()
    assert s.clinic_timezone == "Asia/Almaty"


def test_rate_limit_default():
    s = _mk()
    assert s.rate_limit_per_minute == 10


def test_super_admin_ids_valid():
    s = _mk(SUPER_ADMIN_IDS="11,22,33")
    assert s.super_admin_id_list == [11, 22, 33]


def test_super_admin_ids_empty():
    s = _mk(SUPER_ADMIN_IDS="")
    assert s.super_admin_id_list == []


def test_super_admin_ids_partial_invalid():
    s = _mk(SUPER_ADMIN_IDS="11,bad,33")
    assert 11 in s.super_admin_id_list
    assert 33 in s.super_admin_id_list


def test_validate_runtime_no_token():
    s = _mk(BOT_TOKEN="")
    with pytest.raises(RuntimeError, match="BOT_TOKEN"):
        s.validate_runtime()


def test_validate_runtime_no_admin_chat():
    s = _mk(ADMIN_CHAT_ID=0)
    with pytest.raises(RuntimeError, match="ADMIN_CHAT_ID"):
        s.validate_runtime()


def test_validate_runtime_creates_dirs(tmp_path):
    db_path = str(tmp_path / "data" / "bot.sqlite3")
    bk_path = str(tmp_path / "backups")
    s = _mk(DATABASE_PATH=db_path, BACKUP_DIR=bk_path)
    s.validate_runtime()
    assert (tmp_path / "data").exists()
    assert (tmp_path / "backups").exists()


def test_seed_demo_on_startup_default():
    s = _mk()
    assert s.seed_demo_on_startup is False


def test_seed_demo_on_startup_true():
    s = _mk(SEED_DEMO_ON_STARTUP="true")
    assert s.seed_demo_on_startup is True


def test_database_path_default():
    s = _mk()
    assert "sqlite3" in s.database_path or "db" in s.database_path.lower()


def test_backup_dir_default():
    s = _mk()
    assert s.backup_dir is not None


def test_cancel_deadline_hours_default():
    s = _mk()
    assert s.cancel_deadline_hours >= 1


def test_get_settings_cached():
    from bot.config import get_settings
    s1 = get_settings()
    s2 = get_settings()
    assert s1 is s2
