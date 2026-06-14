from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from bot.db.queries import Database

logger = logging.getLogger(__name__)


class BackupService:
    """Creates and rotates SQLite backup files.

    Rotation rules (both enforced simultaneously):
    - At most ``retention_count`` files are kept.
    - Files younger than ``min_age_hours`` are never deleted, even if that
      means keeping more than ``retention_count`` backups temporarily.
    This prevents accidental deletion of the only good backup after a
    first-time deploy or after a long gap between runs.
    """

    def __init__(
        self,
        db: Database,
        database_path: str,
        backup_dir: str,
        retention_count: int = 7,
        min_age_hours: int = 24,
    ) -> None:
        self.db = db
        self.database_path = Path(database_path)
        self.backup_dir = Path(backup_dir)
        self.retention_count = retention_count
        self.min_age_hours = min_age_hours

    async def create_backup(self) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        target = self.backup_dir / f"dental_bot_{stamp}.sqlite3"
        try:
            if not self.database_path.exists():
                raise FileNotFoundError(str(self.database_path))
            async with aiosqlite.connect(target) as backup_conn:
                await self.db.connection().backup(backup_conn)
            size = target.stat().st_size
            await self.db.execute(
                "INSERT INTO backups_log(file_path, status, size_bytes) VALUES (?, ?, ?)",
                (str(target), "success", size),
            )
            logger.info("backup_created file=%s size_bytes=%d", target.name, size)
            await self.rotate_backups()
            return target
        except Exception as exc:
            await self.db.execute(
                "INSERT INTO backups_log(file_path, status, error) VALUES (?, ?, ?)",
                (str(target), "failed", str(exc)),
            )
            logger.error("backup_failed error=%s", exc)
            raise

    async def rotate_backups(self) -> None:
        """Delete old backups, respecting retention_count and min_age_hours."""
        backups = sorted(
            self.backup_dir.glob("dental_bot_*.sqlite3"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,  # newest first
        )
        to_delete = backups[self.retention_count :]
        now_ts = datetime.now(timezone.utc).timestamp()
        for old in to_delete:
            age_hours = (now_ts - old.stat().st_mtime) / 3600
            if age_hours < self.min_age_hours:
                logger.info(
                    "backup_rotation_skipped file=%s age_hours=%.1f (below min_age_hours=%d)",
                    old.name,
                    age_hours,
                    self.min_age_hours,
                )
                continue
            old.unlink(missing_ok=True)
            logger.info("backup_rotated file=%s", old.name)
