from __future__ import annotations

import argparse
import asyncio
import logging

from bot.config import get_settings
from bot.db.queries import Database, seed_demo_catalog, seed_super_admins


async def _seed() -> None:
    settings = get_settings()
    settings.validate_runtime()
    db = Database(settings.database_path)
    await db.connect()
    await db.init()
    await seed_super_admins(db, settings.super_admin_id_list)
    await seed_demo_catalog(db)
    await db.close()
    print("Demo catalog seeded successfully.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Dental Bot CLI")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("seed", help="Seed demo doctors, services and schedules")
    args = parser.parse_args()
    if args.command == "seed":
        asyncio.run(_seed())
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
