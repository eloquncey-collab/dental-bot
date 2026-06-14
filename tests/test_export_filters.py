from __future__ import annotations
import pytest
from bot.services.export import ExportService

async def _ins(db, patient_id, date_str):
    await db.execute(
        "INSERT INTO appointments(user_id, doctor_id, service_id, appointment_date, appointment_time, duration_minutes, status) VALUES (?,?,?,?,?,?,?)",
        (patient_id, 1, 1, date_str, "10:00", 30, "confirmed"),
    )

@pytest.mark.asyncio
async def test_date_from_filters(db, patient_id):
    await _ins(db, patient_id, "2026-01-10")
    await _ins(db, patient_id, "2026-06-01")
    csv = await ExportService(db).appointments_csv(date_from="2026-03-01")
    assert "2026-06-01" in csv
    assert "2026-01-10" not in csv

@pytest.mark.asyncio
async def test_date_to_filters(db, patient_id):
    await _ins(db, patient_id, "2026-01-10")
    await _ins(db, patient_id, "2026-12-25")
    csv = await ExportService(db).appointments_csv(date_to="2026-06-30")
    assert "2026-01-10" in csv
    assert "2026-12-25" not in csv

@pytest.mark.asyncio
async def test_both_filters(db, patient_id):
    await _ins(db, patient_id, "2026-01-01")
    await _ins(db, patient_id, "2026-05-15")
    await _ins(db, patient_id, "2026-12-31")
    csv = await ExportService(db).appointments_csv(date_from="2026-03-01", date_to="2026-09-30")
    assert "2026-05-15" in csv
    assert "2026-01-01" not in csv
    assert "2026-12-31" not in csv

@pytest.mark.asyncio
async def test_no_filters_all(db, patient_id):
    await _ins(db, patient_id, "2026-01-01")
    await _ins(db, patient_id, "2026-12-31")
    csv = await ExportService(db).appointments_csv()
    assert "2026-01-01" in csv
    assert "2026-12-31" in csv

@pytest.mark.asyncio
async def test_empty_db_header_only(db):
    csv = await ExportService(db).appointments_csv()
    lines = [l for l in csv.splitlines() if l.strip()]
    assert len(lines) == 1
    assert "full_name" in lines[0]
