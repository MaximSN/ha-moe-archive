"""SQLite storage for the MOE Archive integration."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MoeArchiveDatabase:
    """Manage the independent MOE Archive SQLite database."""

    def __init__(self, database_path: str) -> None:
        self.path = Path(database_path)

    def initialize(self) -> None:
        """Create the database and its initial schema."""
        self.path.parent.mkdir(parents=True, exist_ok=True)

        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")

            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS invoices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_code TEXT NOT NULL,
                    invoice_id TEXT NOT NULL,
                    period TEXT,
                    detected_at TEXT NOT NULL,
                    total REAL,
                    paid REAL,
                    initial_amount REAL,
                    charged REAL,
                    insurance REAL,
                    benefits REAL,
                    penalty REAL,
                    recalculations REAL,
                    raw_json TEXT NOT NULL,
                    UNIQUE(account_code, invoice_id)
                );

                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_code TEXT NOT NULL,
                    payment_key TEXT NOT NULL,
                    paid_at TEXT,
                    amount REAL,
                    status TEXT,
                    agent TEXT,
                    period TEXT,
                    detected_at TEXT NOT NULL,
                    raw_json TEXT NOT NULL,
                    UNIQUE(account_code, payment_key)
                );

                CREATE TABLE IF NOT EXISTS meter_readings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_code TEXT NOT NULL,
                    meter_code TEXT NOT NULL,
                    period TEXT NOT NULL,
                    reading REAL NOT NULL,
                    reading_date TEXT,
                    detected_at TEXT NOT NULL,
                    raw_json TEXT NOT NULL,
                    UNIQUE(account_code, meter_code, period, reading)
                );

                CREATE INDEX IF NOT EXISTS idx_invoices_period
                    ON invoices(account_code, period);
                CREATE INDEX IF NOT EXISTS idx_payments_date
                    ON payments(account_code, paid_at);
                CREATE INDEX IF NOT EXISTS idx_meter_readings_period
                    ON meter_readings(account_code, meter_code, period);
                """
            )

    def get_status(self) -> dict[str, Any]:
        """Return basic database diagnostics for internal use."""
        with sqlite3.connect(self.path) as connection:
            counts = {}
            for table in ("invoices", "payments", "meter_readings"):
                row = connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()
                counts[table] = row[0] if row else 0

        return {
            "database_path": str(self.path),
            "counts": counts,
        }

    @staticmethod
    def serialize_payload(payload: dict[str, Any]) -> str:
        """Serialize source attributes for auditability."""
        return json.dumps(payload, ensure_ascii=False, default=str, sort_keys=True)

    @staticmethod
    def utc_now() -> str:
        """Return the current UTC timestamp."""
        return datetime.now(timezone.utc).isoformat()
