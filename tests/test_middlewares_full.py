from __future__ import annotations
from unittest.mock import AsyncMock, MagicMock
import pytest
from bot.db.queries import create_user, seed_super_admins
from bot.middlewares.auth import AuthMiddleware
from bot.middlewares.logging_mw import LoggingMiddleware
from bot.middlewares.rate_limit import RateLimitMiddleware
from bot.utils.constants import ROLE_PATIENT, ROLE_SUPER_ADMIN

def _user(uid): m = MagicMock(); m.id = uid; return m

@pytest.mark.asyncio
async def test_auth_sets_role_patient(db):
    await create_user(db, 1111, consent_given=True)
    mw = AuthMiddleware(db)
    h = AsyncMock(return_value="ok")
    data = {"event_from_user": _user(1111)}
    result = await mw(h, MagicMock(), data)
    assert result == "ok"
    assert data["role"] == ROLE_PATIENT
    assert data["db"] is db

@pytest.mark.asyncio
async def test_auth_sets_role_super_admin(db):
    await seed_super_admins(db, [2222])
    mw = AuthMiddleware(db)
    data = {"event_from_user": _user(2222)}
    await mw(AsyncMock(), MagicMock(), data)
    assert data["role"] == ROLE_SUPER_ADMIN

@pytest.mark.asyncio
async def test_auth_anonymous_when_no_user(db):
    mw = AuthMiddleware(db)
    h = AsyncMock(return_value="anon")
    data = {}
    await mw(h, MagicMock(), data)
    assert data["role"] == "anonymous"

@pytest.mark.asyncio
async def test_auth_unknown_user_gets_patient_role(db):
    mw = AuthMiddleware(db)
    data = {"event_from_user": _user(99999)}
    await mw(AsyncMock(), MagicMock(), data)
    assert data["role"] == ROLE_PATIENT

@pytest.mark.asyncio
async def test_logging_calls_handler():
    mw = LoggingMiddleware()
    h = AsyncMock(return_value="res")
    event = MagicMock()
    data = {"event_from_user": _user(555)}
    result = await mw(h, event, data)
    assert result == "res"
    h.assert_called_once_with(event, data)

@pytest.mark.asyncio
async def test_logging_no_user():
    mw = LoggingMiddleware()
    h = AsyncMock(return_value=None)
    result = await mw(h, MagicMock(), {})
    assert result is None
    h.assert_called_once()

@pytest.mark.asyncio
async def test_rate_limit_allows_under_limit():
    mw = RateLimitMiddleware(limit=3)
    h = AsyncMock(return_value="ok")
    user = _user(100)
    for _ in range(3):
        assert await mw(h, MagicMock(), {"event_from_user": user}) == "ok"
    assert h.call_count == 3

@pytest.mark.asyncio
async def test_rate_limit_blocks_when_exceeded():
    mw = RateLimitMiddleware(limit=2)
    h = AsyncMock(return_value="ok")
    user = _user(200)
    await mw(h, MagicMock(), {"event_from_user": user})
    await mw(h, MagicMock(), {"event_from_user": user})
    result = await mw(h, MagicMock(), {"event_from_user": user})
    assert result is None
    assert h.call_count == 2

@pytest.mark.asyncio
async def test_rate_limit_sends_answer_when_blocked():
    mw = RateLimitMiddleware(limit=1)
    h = AsyncMock(return_value="ok")
    user = _user(300)
    await mw(h, MagicMock(), {"event_from_user": user})
    ev = MagicMock(); ev.answer = AsyncMock()
    result = await mw(h, ev, {"event_from_user": user})
    assert result is None
    ev.answer.assert_called_once()

@pytest.mark.asyncio
async def test_rate_limit_answer_exception_swallowed():
    mw = RateLimitMiddleware(limit=1)
    user = _user(400)
    await mw(AsyncMock(), MagicMock(), {"event_from_user": user})
    ev = MagicMock(); ev.answer = AsyncMock(side_effect=Exception("fail"))
    result = await mw(AsyncMock(), ev, {"event_from_user": user})
    assert result is None

@pytest.mark.asyncio
async def test_rate_limit_no_user_passes():
    mw = RateLimitMiddleware(limit=1)
    h = AsyncMock(return_value="pass")
    result = await mw(h, MagicMock(), {})
    assert result == "pass"

@pytest.mark.asyncio
async def test_rate_limit_separate_buckets():
    mw = RateLimitMiddleware(limit=1)
    h = AsyncMock(return_value="ok")
    ua, ub = _user(501), _user(502)
    assert await mw(h, MagicMock(), {"event_from_user": ua}) == "ok"
    assert await mw(h, MagicMock(), {"event_from_user": ub}) == "ok"
    assert await mw(h, MagicMock(), {"event_from_user": ua}) is None
    assert await mw(h, MagicMock(), {"event_from_user": ub}) is None

@pytest.mark.asyncio
async def test_rate_limit_window_popleft():
    """Entries older than window_seconds must be popleft-ed (covers line 25)."""
    import asyncio
    mw = RateLimitMiddleware(limit=3, window_seconds=0)
    h = AsyncMock(return_value="ok")
    user = _user(700)
    # Fill bucket
    for _ in range(3):
        await mw(h, MagicMock(), {"event_from_user": user})
    # Wait a tiny bit so window=0 expires entries
    await asyncio.sleep(0.01)
    # Next call should popleft old entries and succeed (not be rate-limited)
    result = await mw(h, MagicMock(), {"event_from_user": user})
    assert result == "ok"
