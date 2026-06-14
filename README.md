# Dental Telegram Bot

Продакшн-готовый Telegram-бот для стоматологической клиники (Python 3.11, aiogram 3.x, SQLite, APScheduler).

## Возможности

- Регистрация пациента, GDPR-согласие + отзыв + удаление данных.
- Полный Flow записи: врач → услуга → дата → время → цель визита → подтверждение администратора.
- Кнопки «Назад» во всех шагах записи (FSM back-navigation).
- Soft lock слота на 5 минут, автоматическая очистка просроченных локов каждые 15 мин.
- Отмена / перенос пациентом (с реддлином) + уведомление админа.
- Роли: patient, doctor, admin, super_admin.
- Врач: отметка completed / no-show, постраничный список записей.
- Админ: /stats [YYYY-MM] с побрейкдауном по врачам + выручка; /export [YYYY-MM].
- APScheduler: напоминания за 24 ч и 2 ч, ежедневный backup в 03:00, очистка FSM-сессий.
- Персистентное FSM-хранилище (SQLite) -- сессии переживают рестарт.
- Грациозное завершение (SIGTERM/SIGINT) + режим webhook или polling.
- Rate limiting 10 запросов / мин, Audit log, structured logging (request_id + elapsed_ms).
- Санитарные сообщения об ошибках (error_id, не раскрывают стек).
- Автоматическая отметка пользователей как do_not_disturb при TelegramForbiddenError.

## Установка локально

```bash
python -m venv .venv
.venv\Scripts\activate      # Windows
source .venv/bin/activate    # Linux/Mac
pip install -r requirements.txt
copy .env.example .env       # заполните .env
python -m bot.main
```

## Режим Webhook

Добавьте в `.env`:

```env
WEBHOOK_URL=https://your-domain.com
WEBHOOK_PATH=/webhook
WEBHOOK_PORT=8443
HEALTH_CHECK_PATH=/health
```

Бот сам зарегистрирует webhook и запускает aiohttp-сервер. Health check доступен на `GET /health`.

## Railway / Docker

1. Подключите GitHub-репозиторий.
2. Добавьте переменные из `.env.example`.
3. SQLite требует Persistent Volume (`/data`).
4. Укажите `DATABASE_PATH=/data/dental_bot.sqlite3`, `BACKUP_DIR=/data/backups`.
5. `railway.toml` Start command: `python -m bot.main`.
6. При стопе Railway отправляет SIGTERM -- бот обрабатывает его чисто.

> Для масштабирования перейдите на PostgreSQL + Redis, отдельный worker.

## Тесты

```bash
pytest tests/ -q                      # 120 тестов
pytest --cov=bot --cov-report=term-missing
ruff check .
```

## Команды

### Пациент
`/start`, `/cancel`, `/myappointments`, `/privacy`, `/revoke_consent`, `/delete_me`

### Врач
`/doctor` -- подтвержденные записи (с пагинацией), кнопки completed / no-show.

### Администратор

| Команда | Описание |
|---|---|
| `/today` | Активные записи сегодня + разбивка по статусам |
| `/stats [YYYY-MM]` | Статистика: всего, по статусам, выручка, топ-врачи |
| `/export [YYYY-MM]` | CSV экспорт (опц. фильтр по месяцу) |
| `/backup` | Ручной backup |
| `/pending` | Заявки на подтверждение (пагинация 5 шт.) |
| `/doctors` | Список врачей |
| `/services` | Список услуг |
| `/add_doctor` | Добавить врача |
| `/set_schedule` | Расписание врача |
| `/add_day_off` | Выходной день врача |

## Назначить админа

```env
SUPER_ADMIN_IDS=123456789
```

При старте бот создаст или обновит пользователя с ролью `super_admin`.

## Структура

```
dentalbot/
├── bot/
│   ├── handlers/       patient, doctor, admin, errors
│   ├── keyboards/      inline (back buttons, pagination), reply
│   ├── services/       booking, notifications, export, backup, schedule
│   ├── db/             models (schema + indexes), queries
│   ├── middlewares/    auth, rate_limit, logging (structured)
│   ├── utils/          validators, formatters (escape_md), constants
│   ├── states/         booking_states
│   ├── storage/        sqlite_storage (FSM, TTL cleanup)
│   ├── config.py       pydantic-settings
│   └── main.py         lifecycle, polling/webhook, signal handling
├── tests/
├── .env.example
├── requirements.txt
├── railway.toml
└── README.md
```
