import pytest

from bot.services.backup import BackupService
from bot.services.export import ExportService


@pytest.mark.asyncio
async def test_csv_export(db, patient_id, next_workday):
    await db.execute(
        "INSERT INTO appointments(user_id, doctor_id, service_id, appointment_date, appointment_time, duration_minutes, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (patient_id, 1, 1, next_workday, "09:00", 30, "confirmed"),
    )
    content = await ExportService(db).appointments_csv()
    assert "appointments" not in content.lower()
    assert "Иван Петров" in content
    assert "09:00" in content


@pytest.mark.asyncio
async def test_backup_creates_file(db, tmp_path):
    backup_dir = tmp_path / "backups"
    path = await BackupService(db, db.path, str(backup_dir), 7).create_backup()
    assert path.exists()
    assert path.stat().st_size > 0
