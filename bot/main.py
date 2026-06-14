from __future__ import annotations

import asyncio
import logging
import os
import signal
import time
from typing import Any

from aiogram import Bot, Dispatcher
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot.config import get_settings
from bot.db.migrations import run_migrations
from bot.db.queries import Database, seed_demo_catalog, seed_super_admins
from bot.handlers import admin, doctor, errors, patient
from bot.middlewares.auth import AuthMiddleware
from bot.middlewares.logging_mw import LoggingMiddleware
from bot.middlewares.rate_limit import RateLimitMiddleware
from bot.services.backup import BackupService
from bot.services.notifications import NotificationService
from bot.storage.sqlite_storage import SqliteStorage

logger = logging.getLogger(__name__)


async def _cleanup_slot_locks(db: Database) -> None:
    """Remove expired slot locks from the database."""
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    result = await db.execute("DELETE FROM slot_locks WHERE expires_at < ?", (now,))
    if result.rowcount:
        logger.debug("slot_lock_cleanup removed=%d", result.rowcount)


async def create_app() -> tuple[Bot, Dispatcher, Database, AsyncIOScheduler, SqliteStorage]:
    settings = get_settings()
    settings.validate_runtime()

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    db = Database(settings.database_path)
    await db.connect()
    await db.init()
    await run_migrations(db)
    await seed_super_admins(db, settings.super_admin_id_list)
    if settings.seed_demo_on_startup:
        await seed_demo_catalog(db)

    bot = Bot(token=settings.bot_token)

    fsm_path = settings.database_path.replace(".sqlite3", "_fsm.sqlite3")
    storage = SqliteStorage(fsm_path)

    dp = Dispatcher(storage=storage)
    dp.update.middleware(LoggingMiddleware())
    dp.update.middleware(RateLimitMiddleware(settings.rate_limit_per_minute))
    dp.update.middleware(AuthMiddleware(db))
    dp.include_router(patient.router)
    dp.include_router(doctor.router)
    dp.include_router(admin.router)
    dp.include_router(errors.router)

    scheduler = AsyncIOScheduler(timezone=settings.clinic_timezone)
    notifications = NotificationService(db, bot)
    backup_svc = BackupService(
        db, settings.database_path, settings.backup_dir, settings.backup_retention_count,
        settings.backup_min_age_hours
    )

    scheduler.add_job(
        notifications.process_reminders, "interval", minutes=10,
        id="reminders", replace_existing=True,
    )
    scheduler.add_job(
        backup_svc.create_backup, "cron", hour=3, minute=0,
        id="daily_backup", replace_existing=True,
    )
    # Cleanup expired slot locks every 15 minutes
    scheduler.add_job(
        _cleanup_slot_locks, "interval", minutes=15,
        id="slot_lock_cleanup", replace_existing=True, args=(db,),
    )
    # Cleanup stale FSM sessions every 6 hours
    scheduler.add_job(
        storage.cleanup_stale_sessions, "interval", hours=6,
        id="fsm_cleanup", replace_existing=True,
        kwargs={"ttl_hours": settings.fsm_session_ttl_hours},
    )

    return bot, dp, db, scheduler, storage


async def _run_polling(bot: Bot, dp: Dispatcher, db: Database, storage: SqliteStorage, scheduler: AsyncIOScheduler) -> None:
    settings = get_settings()
    # In polling mode always delete webhook first
    await bot.delete_webhook(drop_pending_updates=True)
    scheduler.start()
    started_at = time.monotonic()
    logger.info("env=%s mode=polling bot_started", settings.environment)

    stop_event = asyncio.Event()

    def _request_shutdown(signum: int | None = None) -> None:
        if not stop_event.is_set():
            logger.info("signal=%s shutdown_requested", signum)
            stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda s=sig: _request_shutdown(s))
        except NotImplementedError:
            signal.signal(sig, lambda s, f: _request_shutdown(s))

    polling_task = asyncio.create_task(
        dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    )
    await stop_event.wait()
    polling_task.cancel()
    try:
        await polling_task
    except asyncio.CancelledError:
        pass
    uptime = int(time.monotonic() - started_at)
    logger.info("shutdown uptime_s=%d", uptime)

    scheduler.shutdown(wait=False)
    await storage.close()
    await db.close()
    await bot.session.close()


async def _run_webhook(bot: Bot, dp: Dispatcher, db: Database, storage: SqliteStorage, scheduler: AsyncIOScheduler) -> None:
    try:
        from aiohttp import web
        from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
    except ImportError as exc:
        raise RuntimeError("aiohttp is required for webhook mode: pip install aiohttp") from exc

    settings = get_settings()
    webhook_url = f"{settings.webhook_url.rstrip('/')}{settings.webhook_path}"
    await bot.set_webhook(webhook_url, drop_pending_updates=True)
    logger.info("env=%s mode=webhook url=%s port=%s", settings.environment, webhook_url, settings.webhook_port)
    scheduler.start()

    app = web.Application()

    async def _health(_: web.Request) -> web.Response:
        return web.json_response({"status": "ok", "env": settings.environment})

    app.router.add_get(settings.health_check_path, _health)
    handler = SimpleRequestHandler(dispatcher=dp, bot=bot)
    handler.register(app, path=settings.webhook_path)
    setup_application(app, dp, bot=bot)

    runner = web.AppRunner(app)
    await runner.setup()
    _port = int(os.environ.get("PORT", settings.webhook_port))
    site = web.TCPSite(runner, "0.0.0.0", _port)
    await site.start()

    stop_event = asyncio.Event()

    def _request_shutdown(signum: int | None = None) -> None:
        if not stop_event.is_set():
            logger.info("signal=%s shutdown_requested", signum)
            stop_event.set()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, lambda s=sig: _request_shutdown(s))
        except NotImplementedError:
            signal.signal(sig, lambda s, f: _request_shutdown(s))

    await stop_event.wait()
    await runner.cleanup()
    scheduler.shutdown(wait=False)
    await storage.close()
    await db.close()
    await bot.session.close()


async def main() -> None:
    bot, dp, db, scheduler, storage = await create_app()
    settings = get_settings()
    if settings.webhook_url:
        await _run_webhook(bot, dp, db, storage, scheduler)
    else:
        await _run_polling(bot, dp, db, storage, scheduler)


if __name__ == "__main__":
    asyncio.run(main())
