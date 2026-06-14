from __future__ import annotations
from datetime import datetime, timezone
import pytest
from bot.db.queries import Database, create_user, get_or_create_patient, get_role, get_user_by_telegram, is_admin_role, seed_super_admins
from bot.utils.constants import ROLE_ADMIN, ROLE_DOCTOR, ROLE_PATIENT, ROLE_SUPER_ADMIN

@pytest.mark.asyncio
async def test_connection_raises_when_not_connected(tmp_path):
    db = Database(str(tmp_path / "unconnected.sqlite3"))
    with pytest.raises(RuntimeError, match="not connected"):
        db.connection()

@pytest.mark.asyncio
async def test_close_twice_does_not_raise(tmp_path):
    db = Database(str(tmp_path / "test.sqlite3"))
    await db.connect()
    await db.close()
    await db.close()
    assert db.conn is None

@pytest.mark.asyncio
async def test_get_or_create_patient_creates_new(db):
    user = await get_or_create_patient(db, 9001)
    assert user["telegram_id"] == 9001
    assert user["role"] == ROLE_PATIENT

@pytest.mark.asyncio
async def test_get_or_create_patient_returns_existing(db):
    await create_user(db, 9002, full_name="Ехавший", consent_given=True)
    user = await get_or_create_patient(db, 9002)
    user2 = await get_or_create_patient(db, 9002)
    assert user2["id"] == user["id"]

@pytest.mark.asyncio
async def test_get_role_nonexistent_returns_patient(db):
    role = await get_role(db, 999999)
    assert role == ROLE_PATIENT

@pytest.mark.asyncio
async def test_get_role_super_admin(db):
    await seed_super_admins(db, [8888])
    assert await get_role(db, 8888) == ROLE_SUPER_ADMIN

@pytest.mark.asyncio
async def test_is_admin_role_true_for_admin(db):
    await create_user(db, 7001, role=ROLE_ADMIN, consent_given=True)
    assert await is_admin_role(db, 7001) is True

@pytest.mark.asyncio
async def test_is_admin_role_true_for_super_admin(db):
    await seed_super_admins(db, [7002])
    assert await is_admin_role(db, 7002) is True

@pytest.mark.asyncio
async def test_is_admin_role_false_for_patient(db):
    await create_user(db, 7003, consent_given=True)
    assert await is_admin_role(db, 7003) is False

@pytest.mark.asyncio
async def test_is_admin_role_false_for_doctor(db):
    await create_user(db, 7004, role=ROLE_DOCTOR, consent_given=True)
    assert await is_admin_role(db, 7004) is False

@pytest.mark.asyncio
async def test_role_not_downgraded_admin_to_patient(db):
    await create_user(db, 6001, role=ROLE_ADMIN, consent_given=True)
    await create_user(db, 6001, consent_given=True)
    assert await get_role(db, 6001) == ROLE_ADMIN

@pytest.mark.asyncio
async def test_role_not_downgraded_super_admin_to_admin(db):
    await seed_super_admins(db, [6002])
    await create_user(db, 6002, role=ROLE_ADMIN, consent_given=True)
    assert await get_role(db, 6002) == ROLE_SUPER_ADMIN

@pytest.mark.asyncio
async def test_role_upgrades_patient_to_doctor(db):
    await create_user(db, 6003, consent_given=True)
    await create_user(db, 6003, role=ROLE_DOCTOR)
    assert await get_role(db, 6003) == ROLE_DOCTOR

@pytest.mark.asyncio
async def test_audit_creates_row(db):
    await db.audit(1, ROLE_PATIENT, "test_action", "user", 1, {"key": "val"})
    row = await db.fetchone("SELECT * FROM audit_log WHERE action = 'test_action'")
    assert row is not None
    assert row["actor_role"] == ROLE_PATIENT

@pytest.mark.asyncio
async def test_get_user_by_telegram_missing(db):
    result = await get_user_by_telegram(db, 999888777)
    assert result is None

@pytest.mark.asyncio
async def test_soft_deleted_user_not_found(db):
    uid = await create_user(db, 5555, consent_given=True)
    now = datetime.now(timezone.utc).isoformat()
    await db.execute("UPDATE users SET deleted_at = ? WHERE id = ?", (now, uid))
    result = await get_user_by_telegram(db, 5555)
    assert result is None

@pytest.mark.asyncio
async def test_seed_demo_catalog_idempotent(db):
    from bot.db.queries import seed_demo_catalog
    # catalog was seeded in fixture; second call must be a no-op
    await seed_demo_catalog(db)
    count = await db.fetchone("SELECT COUNT(*) AS c FROM doctors")
    assert count["c"] == 3

@pytest.mark.asyncio
async def test_get_or_create_patient_runtime_error(db, monkeypatch):
    import bot.db.queries as queries_mod
    async def always_none(db_, tid):
        return None
    monkeypatch.setattr(queries_mod, "get_user_by_telegram", always_none)
    with pytest.raises(RuntimeError, match="Cannot create user"):
        await queries_mod.get_or_create_patient(db, 12345)
