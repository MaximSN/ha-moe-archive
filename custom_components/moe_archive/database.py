"""Independent SQLite storage for MOE Archive."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class MoeArchiveDatabase:
    """Persist invoice, payment and meter snapshots independently of the source."""

    def __init__(self, database_path: str) -> None:
        self.path = Path(database_path)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS invoices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_code TEXT NOT NULL,
                    invoice_id TEXT NOT NULL,
                    period TEXT,
                    detected_at TEXT NOT NULL,
                    total REAL, paid REAL, initial_amount REAL, charged REAL,
                    insurance REAL, benefits REAL, penalty REAL, recalculations REAL,
                    raw_json TEXT NOT NULL,
                    UNIQUE(account_code, invoice_id)
                );
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    account_code TEXT NOT NULL,
                    payment_key TEXT NOT NULL,
                    paid_at TEXT, amount REAL, status TEXT, agent TEXT, period TEXT,
                    detected_at TEXT NOT NULL, raw_json TEXT NOT NULL,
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
            """)

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _json(payload: dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False, default=str, sort_keys=True)

    @staticmethod
    def _number(value):
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def save_invoice(self, account_code: str, attrs: dict[str, Any]) -> None:
        invoice_id = attrs.get("invoice_id")
        if not invoice_id:
            return
        with sqlite3.connect(self.path) as connection:
            connection.execute("""
                INSERT OR IGNORE INTO invoices (
                    account_code, invoice_id, period, detected_at, total, paid,
                    initial_amount, charged, insurance, benefits, penalty,
                    recalculations, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                account_code, str(invoice_id), attrs.get("period"), self._now(),
                self._number(attrs.get("total")), self._number(attrs.get("paid")),
                self._number(attrs.get("initial")), self._number(attrs.get("charged")),
                self._number(attrs.get("insurance")), self._number(attrs.get("benefits")),
                self._number(attrs.get("penalty")), self._number(attrs.get("recalculations")),
                self._json(attrs),
            ))

    def save_payment(self, account_code: str, attrs: dict[str, Any]) -> None:
        paid_at = str(attrs.get("paid_at") or "")
        amount = self._number(attrs.get("amount"))
        key = "|".join((paid_at, str(amount), str(attrs.get("agent") or "")))
        if not paid_at or amount is None:
            return
        with sqlite3.connect(self.path) as connection:
            connection.execute("""
                INSERT OR IGNORE INTO payments (
                    account_code, payment_key, paid_at, amount, status, agent,
                    period, detected_at, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                account_code, key, paid_at, amount, attrs.get("status"),
                attrs.get("agent"), attrs.get("period"), self._now(), self._json(attrs),
            ))

    def save_meter_reading(
        self, account_code: str, attrs: dict[str, Any], invoice_period: str | None
    ) -> None:
        meter_code = attrs.get("meter_code")
        reading = self._number(attrs.get("zone_t1_last_indication"))
        period = str(invoice_period or "")
        if not meter_code or reading is None or not period:
            return
        with sqlite3.connect(self.path) as connection:
            connection.execute("""
                INSERT OR IGNORE INTO meter_readings (
                    account_code, meter_code, period, reading, reading_date,
                    detected_at, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                account_code, str(meter_code), period, reading,
                attrs.get("last_indications_date"), self._now(), self._json(attrs),
            ))

    def get_status(self) -> dict[str, Any]:
        with sqlite3.connect(self.path) as connection:
            counts = {
                table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("invoices", "payments", "meter_readings")
            }
        return {"database_path": str(self.path), "counts": counts}
