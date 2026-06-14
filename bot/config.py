from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    bot_token: str = Field(default="", alias="BOT_TOKEN")
    admin_chat_id: int = Field(default=0, alias="ADMIN_CHAT_ID")
    super_admin_ids: str = Field(default="", alias="SUPER_ADMIN_IDS")
    clinic_name: str = Field(default="Dental Clinic", alias="CLINIC_NAME")
    clinic_address: str = Field(default="Clinic address", alias="CLINIC_ADDRESS")
    clinic_phone: str = Field(default="+77000000000", alias="CLINIC_PHONE")
    clinic_2gis_link: str = Field(default="https://2gis.kz/", alias="CLINIC_2GIS_LINK")
    clinic_timezone: str = Field(default="Asia/Almaty", alias="CLINIC_TIMEZONE")
    database_path: str = Field(default="./data/dental_bot.sqlite3", alias="DATABASE_PATH")
    backup_dir: str = Field(default="./backups", alias="BACKUP_DIR")
    backup_retention_count: int = Field(default=7, alias="BACKUP_RETENTION_COUNT")
    reminder_24h_enabled: bool = Field(default=True, alias="REMINDER_24H_ENABLED")
    reminder_2h_enabled: bool = Field(default=True, alias="REMINDER_2H_ENABLED")
    return_days: int = Field(default=180, alias="RETURN_DAYS")
    cancel_deadline_hours: int = Field(default=2, alias="CANCEL_DEADLINE_HOURS")
    rate_limit_per_minute: int = Field(default=10, alias="RATE_LIMIT_PER_MINUTE")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Webhook mode (leave empty to use polling)
    webhook_url: str = Field(default="", alias="WEBHOOK_URL")
    webhook_path: str = Field(default="/webhook", alias="WEBHOOK_PATH")
    webhook_port: int = Field(default=8443, alias="WEBHOOK_PORT")
    health_check_path: str = Field(default="/health", alias="HEALTH_CHECK_PATH")

    # FSM session TTL cleanup
    fsm_session_ttl_hours: int = Field(default=24, alias="FSM_SESSION_TTL_HOURS")

    # Backup safety: minimum age (hours) before a backup file can be rotated out
    backup_min_age_hours: int = Field(default=24, alias="BACKUP_MIN_AGE_HOURS")

    # Admin notification on new bookings (default True for production)
    notify_admin_on_booking: bool = Field(default=True, alias="NOTIFY_ADMIN_ON_BOOKING")
    seed_demo_on_startup: bool = Field(default=False, alias="SEED_DEMO_ON_STARTUP")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", populate_by_name=True)

    @field_validator("database_path", "backup_dir")
    @classmethod
    def ensure_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Path setting cannot be empty")
        return value

    @property
    def super_admin_id_list(self) -> list[int]:
        result: list[int] = []
        for raw in self.super_admin_ids.split(","):
            item = raw.strip()
            if item:
                try:
                    result.append(int(item))
                except ValueError:
                    import logging as _l
                    _l.getLogger(__name__).warning("Invalid SUPER_ADMIN_IDS value: %r", item)
        return result

    def validate_runtime(self) -> None:
        if not self.bot_token:
            raise RuntimeError("BOT_TOKEN is required")
        if self.admin_chat_id == 0:
            raise RuntimeError("ADMIN_CHAT_ID is required")
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.backup_dir).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
