from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bot.db.queries import Database

logger = logging.getLogger(__name__)

# Each entry: (version: int, description: str, sql: str)
# version must be strictly sequential starting from 1.
# SCHEMA_SQL in models.py already handles the initial table creation.
_MIGRATIONS: list[tuple[int, str, str]] = [
    # Example for future use:
    # (1, "add_appointment_notes", "ALTER TABLE appointments ADD COLUMN notes TEXT;"),
]


async def run_migrations(db: "Database") -> None:
    """Apply any pending schema migrations in order."""
    await db.execute(
        "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL DEFAULT 0)"
    )
    row = await db.fetchone("SELECT MAX(version) AS v FROM schema_version")
    current = int(row["v"]) if row and row["v"] is not None else 0
    pending = [(v, desc, sql) for v, desc, sql in _MIGRATIONS if v > current]
    if not pending:
        logger.debug("migrations: schema is up to date (version=%d)", current)
        return
    for version, desc, sql in sorted(pending):
        logger.info("migration: applying v%d (%s)", version, desc)
        await db.execute(sql)
        await db.execute("INSERT INTO schema_version(version) VALUES (?)", (version,))
        logger.info("migration: v%d applied", version)
    logger.info("migrations: all done, now at version %d", version)
