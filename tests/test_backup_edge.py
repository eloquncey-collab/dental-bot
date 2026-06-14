from __future__ import annotations
import os
import time
import pytest
from bot.services.backup import BackupService

@pytest.mark.asyncio
async def test_backup_missing_file_raises(db, tmp_path):
    svc = BackupService(db, str(tmp_path / "ghost.sqlite3"), str(tmp_path / "bk"), 7)
    with pytest.raises(FileNotFoundError):
        await svc.create_backup()

@pytest.mark.asyncio
async def test_backup_failure_logged(db, tmp_path):
    svc = BackupService(db, str(tmp_path / "ghost.sqlite3"), str(tmp_path / "bk"), 7)
    with pytest.raises(FileNotFoundError):
        await svc.create_backup()
    row = await db.fetchone("SELECT status, error FROM backups_log ORDER BY id DESC LIMIT 1")
    assert row["status"] == "failed"
    assert row["error"] is not None

@pytest.mark.asyncio
async def test_backup_rotation(db, tmp_path):
    """Create 3 fake backup files then call rotate_backups to remove oldest."""
    backup_dir = tmp_path / "bk"
    backup_dir.mkdir()
    svc = BackupService(db, db.path, str(backup_dir), retention_count=2)
    # Create 3 fake backup files with distinct modification times
    files = []
    for i in range(3):
        f = backup_dir / f"dental_bot_20260601_12000{i}.sqlite3"
        f.write_bytes(b"fake")
        # Set distinct mtimes so sorting is deterministic
        mtime = 1_700_000_000 + i * 100
        os.utime(f, (mtime, mtime))
        files.append(f)
    await svc.rotate_backups()
    remaining = list(backup_dir.glob("dental_bot_*.sqlite3"))
    assert len(remaining) == 2
    assert not files[0].exists()  # oldest removed
    assert files[1].exists()
    assert files[2].exists()

@pytest.mark.asyncio
async def test_backup_no_excess_no_deletion(db, tmp_path):
    backup_dir = tmp_path / "bk"
    svc = BackupService(db, db.path, str(backup_dir), retention_count=5)
    p1 = await svc.create_backup()
    time.sleep(1.1)  # ensure different filename (second-precision timestamps)
    p2 = await svc.create_backup()
    assert p1.exists()
    assert p2.exists()

@pytest.mark.asyncio
async def test_backup_logs_success(db, tmp_path):
    svc = BackupService(db, db.path, str(tmp_path / "bk"), 7)
    await svc.create_backup()
    row = await db.fetchone("SELECT status, size_bytes FROM backups_log ORDER BY id DESC LIMIT 1")
    assert row["status"] == "success"
    assert row["size_bytes"] > 0
