from __future__ import annotations
import sys
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bot.db.queries import Database, create_user, seed_demo_catalog


# ---------------------------------------------------------------------------
# Date helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def next_workday() -> str:
    d = date.today() + timedelta(days=1)
    while d.weekday() == 6:
        d += timedelta(days=1)
    return d.isoformat()


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

@pytest.fixture
async def db(tmp_path: Path) -> Database:
    database = Database(str(tmp_path / "test.sqlite3"))
    await database.connect()
    await database.init()
    await seed_demo_catalog(database)
    yield database
    await database.close()


# ---------------------------------------------------------------------------
# User fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
async def patient_id(db: Database) -> int:
    return await create_user(
        db, 1001,
        full_name="Иван Петров",
        phone="87001234567",
        phone_normalized="+77001234567",
        consent_given=True,
    )


@pytest.fixture
async def second_patient_id(db: Database) -> int:
    return await create_user(
        db, 1002,
        full_name="Петр Иванов",
        phone="87007654321",
        phone_normalized="+77007654321",
        consent_given=True,
    )


# ---------------------------------------------------------------------------
# Mock helpers
# ---------------------------------------------------------------------------

@pytest.fixture
def make_msg():
    """Factory: creates a mock aiogram Message."""
    def _factory(text=None, user_id=10001, contact=None, bot=None):
        m = AsyncMock()
        m.from_user = MagicMock()
        m.from_user.id = user_id
        m.text = text
        m.contact = contact
        m.bot = bot or AsyncMock()
        return m
    return _factory


@pytest.fixture
def make_cb():
    """Factory: creates a mock aiogram CallbackQuery."""
    def _factory(data="", user_id=10001, bot=None):
        c = AsyncMock()
        c.from_user = MagicMock()
        c.from_user.id = user_id
        c.data = data
        c.message = AsyncMock()
        c.bot = bot or AsyncMock()
        return c
    return _factory


@pytest.fixture
def make_state():
    """Factory: creates a mock FSMContext."""
    def _factory(data=None):
        st = AsyncMock()
        st.get_data = AsyncMock(return_value=data or {})
        return st
    return _factory
