from __future__ import annotations

import csv
from io import StringIO

from bot.db.queries import Database


_EXPORT_ROW_LIMIT = 10_000


class ExportService:
    def __init__(self, db: Database):
        self.db = db

    async def appointments_csv(self, date_from: str | None = None, date_to: str | None = None) -> str:
        query = """
            SELECT a.id, u.full_name, u.phone_normalized, d.name AS doctor, s.name AS service,
                   a.appointment_date, a.appointment_time, a.status, a.purpose
            FROM appointments a
            JOIN users u ON u.id = a.user_id
            JOIN doctors d ON d.id = a.doctor_id
            JOIN services s ON s.id = a.service_id
            WHERE u.deleted_at IS NULL  -- BUG-006: exclude soft-deleted users from export
        """
        params: list = []
        if date_from:
            query += " AND a.appointment_date >= ?"
            params.append(date_from)
        if date_to:
            query += " AND a.appointment_date <= ?"
            params.append(date_to)
        query += " ORDER BY a.appointment_date, a.appointment_time LIMIT ?"
        params.append(_EXPORT_ROW_LIMIT + 1)
        rows = await self.db.fetchall(query, params)
        truncated = len(rows) > _EXPORT_ROW_LIMIT
        if truncated:
            rows = rows[:_EXPORT_ROW_LIMIT]
        output = StringIO()
        fields = ["id", "full_name", "phone_normalized", "doctor", "service", "appointment_date", "appointment_time", "status", "purpose"]
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
        csv_content = output.getvalue()
        if truncated:
            warning = f"# WARNING: {_EXPORT_ROW_LIMIT} rows max. Use /export YYYY-MM to filter.\r\n"
            return warning + csv_content
        return csv_content
