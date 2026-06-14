from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError

from bot.config import get_settings
from bot.db.queries import Database
from bot.utils.constants import (
    NOTIFICATION_2H,
    NOTIFICATION_24H,
    NOTIFICATION_RETURN,
    STATUS_CONFIRMED,
    STATUS_EXPIRED,
    STATUS_PENDING,
)

logger = logging.getLogger(__name__)


class NotificationService:
    def __init__(self, db: Database, bot: Bot):
        self.db = db
        self.bot = bot

    async def send_with_log(
        self,
        user_id: int,
        appointment_id: int | None,
        notification_type: str,
        text: str,
        attempts: int = 3,
    ) -> bool:
        user = await self.db.fetchone("SELECT telegram_id, do_not_disturb, deleted_at FROM users WHERE id = ?", (user_id,))
        if not user or user["deleted_at"]:
            return False
        # Skip users who blocked the bot or opted out of notifications
        if user["do_not_disturb"]:
            logger.debug("notification_skipped user_id=%d reason=do_not_disturb notification_type=%s", user_id, notification_type)
            return False
        for attempt in range(1, attempts + 1):
            try:
                message = await self.bot.send_message(int(user["telegram_id"]), text)
                await self.db.execute(
                    "INSERT OR REPLACE INTO notifications_log"
                    "(user_id, appointment_id, notification_type, status, attempts, telegram_message_id, sent_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        user_id,
                        appointment_id,
                        notification_type,
                        "sent",
                        attempt,
                        message.message_id,
                        datetime.now(timezone.utc).isoformat(),
                    ),
                )
                return True
            except TelegramForbiddenError:
                # User blocked the bot. Mark do_not_disturb and stop retrying.
                await self.db.execute(
                    "UPDATE users SET do_not_disturb = 1, updated_at = ? WHERE id = ?",
                    (datetime.now(timezone.utc).isoformat(), user_id),
                )
                logger.info("user_blocked_bot user_id=%d notification_type=%s", user_id, notification_type)
                await self.db.execute(
                    "INSERT OR REPLACE INTO notifications_log"
                    "(user_id, appointment_id, notification_type, status, attempts, error)"
                    " VALUES (?, ?, ?, 'blocked', 1, 'TelegramForbiddenError')",
                    (user_id, appointment_id, notification_type),
                )
                return False
            except TelegramAPIError as exc:
                logger.warning("notification failed", exc_info=exc)
                await self.db.execute(
                    "INSERT OR REPLACE INTO notifications_log"
                    "(user_id, appointment_id, notification_type, status, attempts, error)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, appointment_id, notification_type, "failed", attempt, str(exc)),
                )
        return False

    async def process_reminders(self) -> None:
        await self._process_window(NOTIFICATION_24H, hours=24, flag="reminder_24h_sent")
        await self._process_window(NOTIFICATION_2H, hours=2, flag="reminder_2h_sent")
        await self.expire_pending_appointments()
        await self.process_return_invites()

    # ------------------------------------------------------------------
    async def expire_pending_appointments(self, ttl_hours: int = 2) -> None:
        _tz = ZoneInfo(get_settings().clinic_timezone)
        now_local = datetime.now(_tz).replace(tzinfo=None)
        today_iso = now_local.date().isoformat()
        now_time = now_local.strftime("%H:%M")
        rows = await self.db.fetchall(
            "SELECT a.id, a.user_id FROM appointments a"
            " WHERE a.status = ?"
            " AND (a.appointment_date < ? OR (a.appointment_date = ? AND a.appointment_time < ?))",
            (STATUS_PENDING, today_iso, today_iso, now_time),
        )
        for row in rows:
            await self.db.execute(
                "UPDATE appointments SET status = ?, cancel_reason = ?, updated_at = ? WHERE id = ?",
                (
                    STATUS_EXPIRED,
                    "\u0417\u0430\u044f\u0432\u043a\u0430 \u043d\u0435 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u0430 \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u043e\u043c",
                    datetime.now(timezone.utc).isoformat(),
                    row["id"],
                ),
            )
            await self.send_with_log(
                row["user_id"],
                row["id"],
                "appointment_expired",
                f"\u2139\ufe0f \u0412\u0430\u0448\u0430 \u0437\u0430\u044f\u0432\u043a\u0430 \u043d\u0435 \u0431\u044b\u043b\u0430 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u0430 \u0430\u0434\u043c\u0438\u043d\u0438\u0441\u0442\u0440\u0430\u0442\u043e\u0440\u043e\u043c \u0432 \u0442\u0435\u0447\u0435\u043d\u0438\u0435 {ttl_hours}\u00a0\u0447. "
                f"\u041f\u043e\u0436\u0430\u043b\u0443\u0439\u0441\u0442\u0430, \u0437\u0430\u043f\u0438\u0448\u0438\u0442\u0435\u0441\u044c \u0437\u0430\u043d\u043e\u0432\u043e \u0438\u043b\u0438 \u0441\u0432\u044f\u0436\u0438\u0442\u0435\u0441\u044c \u0441 \u043a\u043b\u0438\u043d\u0438\u043a\u043e\u0439.",
            )
            logger.info("appointment %s expired (pending > %sh)", row["id"], ttl_hours)

    # ------------------------------------------------------------------
    async def process_return_invites(self) -> None:
        settings = get_settings()
        if not settings.return_days:
            return
        _tz = ZoneInfo(settings.clinic_timezone)
        now = datetime.now(_tz).replace(tzinfo=None)
        target_date = (now - timedelta(days=settings.return_days)).date().isoformat()
        window_start = (now - timedelta(days=settings.return_days + 1)).date().isoformat()
        rows = await self.db.fetchall(
            """
            SELECT a.user_id, a.id
            FROM appointments a
            JOIN users u ON u.id = a.user_id
            WHERE a.status = 'completed'
              AND a.appointment_date BETWEEN ? AND ?
              AND a.return_invite_sent = 0
              AND u.deleted_at IS NULL
              AND u.do_not_disturb = 0
            """,
            (window_start, target_date),
        )
        for row in rows:
            text = (
                f"\u0414\u043e\u0431\u0440\u044b\u0439 \u0434\u0435\u043d\u044c! "
                f"\u041f\u0440\u043e\u0448\u043b\u043e {settings.return_days}\u00a0\u0434\u043d\u0435\u0439 \u0441 \u0432\u0430\u0448\u0435\u0433\u043e \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0435\u0433\u043e \u0432\u0438\u0437\u0438\u0442\u0430. "
                "\u041d\u0435 \u0437\u0430\u0431\u0443\u0434\u044c\u0442\u0435 \u043e \u043f\u043b\u0430\u043d\u043e\u0432\u043e\u043c \u043e\u0441\u043c\u043e\u0442\u0440\u0435! "
                "\u0417\u0430\u043f\u0438\u0448\u0438\u0442\u0435\u0441\u044c \u0447\u0435\u0440\u0435\u0437 \u0431\u043e\u0442 \u2014 \u044d\u0442\u043e \u0437\u0430\u043d\u0438\u043c\u0430\u0435\u0442 1\u00a0\u043c\u0438\u043d\u0443\u0442\u0443."
            )
            sent = await self.send_with_log(row["user_id"], row["id"], NOTIFICATION_RETURN, text)
            if sent:
                await self.db.execute(
                    "UPDATE appointments SET return_invite_sent = 1 WHERE id = ?",
                    (row["id"],),
                )

    # ------------------------------------------------------------------
    _FLAG_COLUMNS: dict[str, str] = {
        "reminder_24h_sent": "reminder_24h_sent",
        "reminder_2h_sent": "reminder_2h_sent",
    }

    async def _process_window(self, notification_type: str, hours: int, flag: str) -> None:
        flag_col = self._FLAG_COLUMNS.get(flag)
        if not flag_col:
            import logging as _l; _l.getLogger(__name__).error("_process_window: unknown flag %r", flag)
            return
        _tz = ZoneInfo(get_settings().clinic_timezone)
        now = datetime.now(_tz).replace(tzinfo=None)
        start = now + timedelta(hours=hours, minutes=-10)
        end = now + timedelta(hours=hours, minutes=10)
        date_from = start.date().isoformat()
        date_to = end.date().isoformat()
        rows = await self.db.fetchall(
            f"""
            SELECT a.*, d.name AS doctor_name, s.name AS service_name FROM appointments a
            JOIN doctors d ON d.id = a.doctor_id JOIN services s ON s.id = a.service_id
            WHERE a.status = ? AND a.{flag_col} = 0 AND a.appointment_date BETWEEN ? AND ?
            """,
            (STATUS_CONFIRMED, date_from, date_to),
        )
        for row in rows:
            _d = row["appointment_date"]; _t = row["appointment_time"]
            appointment_dt = datetime.fromisoformat(f"{_d}T{_t}:00")
            if not (start <= appointment_dt <= end):
                continue
            exists = await self.db.fetchone(
                "SELECT id FROM notifications_log WHERE appointment_id = ? AND notification_type = ? AND status = 'sent'",
                (row["id"], notification_type),
            )
            if exists:
                continue
            text = (
                f"\u041d\u0430\u043f\u043e\u043c\u0438\u043d\u0430\u043d\u0438\u0435 \u043e \u043f\u0440\u0438\u0435\u043c\u0435."
                f" \u0412\u0440\u0430\u0447: {row['doctor_name']}."
                f" \u0414\u0430\u0442\u0430: {row['appointment_date']} {row['appointment_time']}."
                f" \u0423\u0441\u043b\u0443\u0433\u0430: {row['service_name']}"
            )
            sent = await self.send_with_log(int(row["user_id"]), int(row["id"]), notification_type, text)
            if sent:
                await self.db.execute(f"UPDATE appointments SET {flag_col} = 1 WHERE id = ?", (row["id"],))

    async def notify_admin(self, admin_chat_id: int, text: str) -> None:
        try:
            await self.bot.send_message(admin_chat_id, text)
        except TelegramAPIError as exc:
            logger.warning("admin notification failed", exc_info=exc)