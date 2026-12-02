"""Independent SQLite storage and analytics for MOE Archive."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


HOT_WATER_METERS = {"180307270", "180357814"}
COLD_WATER_METERS = {"180357835", "180459285"}


class MoeArchiveDatabase:
    """Persist snapshots independently from the source integration."""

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
    def _number(value: Any) -> float | None:
        try:
            if value is None:
                return None
            return float(value)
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

    def get_dashboard(self, account_code: str, live: dict[str, Any] | None = None) -> dict[str, Any]:
        live = live or {}
        with sqlite3.connect(self.path) as connection:
            connection.row_factory = sqlite3.Row
            invoices = [dict(row) for row in connection.execute(
                "SELECT * FROM invoices WHERE account_code=? ORDER BY period DESC, detected_at DESC",
                (account_code,),
            )]
            payments = [dict(row) for row in connection.execute(
                "SELECT * FROM payments WHERE account_code=? ORDER BY paid_at DESC, detected_at DESC",
                (account_code,),
            )]
            raw_readings = [dict(row) for row in connection.execute(
                "SELECT * FROM meter_readings WHERE account_code=? ORDER BY period ASC, detected_at ASC",
                (account_code,),
            )]

        readings_by_meter: dict[str, dict[str, dict[str, Any]]] = {}
        for row in raw_readings:
            meter = str(row["meter_code"])
            period = str(row["period"] or "")[:7]
            if not period:
                continue
            readings_by_meter.setdefault(meter, {})[period] = row

        deltas_by_period: dict[str, dict[str, float]] = {}
        anomalies: list[dict[str, Any]] = []
        meter_latest: dict[str, dict[str, Any]] = {}
        for meter, period_rows in readings_by_meter.items():
            ordered = sorted(period_rows.items())
            if ordered:
                meter_latest[meter] = ordered[-1][1]
            previous_period = None
            previous_value = None
            for period, row in ordered:
                value = float(row["reading"])
                if previous_value is not None:
                    delta = value - previous_value
                    if delta < 0:
                        anomalies.append({
                            "meter_code": meter,
                            "period": period,
                            "previous_period": previous_period,
                            "previous_reading": previous_value,
                            "reading": value,
                            "difference": delta,
                        })
                    elif meter in HOT_WATER_METERS | COLD_WATER_METERS:
                        deltas_by_period.setdefault(period, {})[meter] = delta
                previous_period = period
                previous_value = value

        usage_by_period: dict[str, dict[str, float]] = {}
        for period, meter_deltas in deltas_by_period.items():
            if HOT_WATER_METERS.issubset(meter_deltas):
                usage_by_period.setdefault(period, {})["hot_water"] = sum(
                    meter_deltas[meter] for meter in HOT_WATER_METERS
                )
            if COLD_WATER_METERS.issubset(meter_deltas):
                usage_by_period.setdefault(period, {})["cold_water"] = sum(
                    meter_deltas[meter] for meter in COLD_WATER_METERS
                )

        usage = [
            {"period": period, **values}
            for period, values in sorted(usage_by_period.items())
        ]
        latest_invoice = invoices[0] if invoices else None
        latest_payment = payments[0] if payments else None
        now = self._now()
        last_update_values = [
            item.get("detected_at") for item in (invoices + payments + raw_readings)
            if item.get("detected_at")
        ]
        last_update = max(last_update_values) if last_update_values else None

        monthly_finance: dict[str, dict[str, float]] = {}
        for invoice in invoices:
            period = str(invoice.get("period") or "")[:7]
            if period:
                monthly_finance.setdefault(period, {})["invoiced"] = (
                    monthly_finance.setdefault(period, {}).get("invoiced", 0.0)
                    + float(invoice.get("total") or 0)
                )
        for payment in payments:
            period = str(payment.get("paid_at") or "")[:7]
            if period:
                monthly_finance.setdefault(period, {})["payments"] = (
                    monthly_finance.setdefault(period, {}).get("payments", 0.0)
                    + float(payment.get("amount") or 0)
                )
        finance = [
            {"period": period, **values}
            for period, values in sorted(monthly_finance.items())
        ]

        current_year = datetime.now().year
        year_invoices = [
            item for item in invoices
            if str(item.get("period") or "")[:4] == str(current_year)
        ]
        year_payments = [
            item for item in payments
            if str(item.get("paid_at") or "")[:4] == str(current_year)
        ]
        last_6 = usage[-6:]
        last_12 = usage[-12:]
        def average(values, key):
            available = [float(item[key]) for item in values if item.get(key) is not None]
            return round(sum(available) / len(available), 3) if available else None
        invoice_amounts = [float(item.get("total") or 0) for item in invoices if item.get("total") is not None]
        latest_total = float(latest_invoice.get("total") or 0) if latest_invoice else None
        latest_paid = float(latest_invoice.get("paid") or 0) if latest_invoice else None

        live_meter_states = live.get("meter_states", {})
        meters = []
        for meter_code in sorted(set(HOT_WATER_METERS | COLD_WATER_METERS)):
            row = meter_latest.get(meter_code)
            attrs = live_meter_states.get(meter_code, {})
            meters.append({
                "meter_code": meter_code,
                "category": "ГВС" if meter_code in HOT_WATER_METERS else "ХВС",
                "reading": self._number(attrs.get("zone_t1_last_indication")) if attrs else (row.get("reading") if row else None),
                "reading_date": attrs.get("last_indications_date") if attrs else (row.get("reading_date") if row else None),
                "period": row.get("period") if row else None,
                "today_indication": attrs.get("zone_t1_today_indication") if attrs else None,
                "submission_period_start": attrs.get("submit_period_start") if attrs else None,
                "submission_period_end": attrs.get("submit_period_end") if attrs else None,
                "remaining_days": attrs.get("remaining_days") if attrs else None,
            })
        water_comparison = {}
        if len(usage) >= 2:
            current_usage, previous_usage = usage[-1], usage[-2]
            for key in ("hot_water", "cold_water"):
                current_value = current_usage.get(key)
                previous_value = previous_usage.get(key)
                water_comparison[key] = {
                    "current": current_value,
                    "previous": previous_value,
                    "difference": (
                        round(current_value - previous_value, 3)
                        if current_value is not None and previous_value is not None
                        else None
                    ),
                }
        debt_history = [
            {
                "period": str(item.get("period") or "")[:7],
                "debt": (
                    round(float(item["total"]) - float(item["paid"]), 2)
                    if item.get("total") is not None and item.get("paid") is not None
                    else None
                ),
            }
            for item in reversed(invoices)
        ]

        return {
            "account_code": account_code,
            "balance": live.get("balance"),
            "address": live.get("address"),
            "last_invoice": latest_invoice,
            "last_payment": latest_payment,
            "invoices": invoices,
            "payments": payments,
            "finance": finance,
            "usage": usage,
            "meters": meters,
            "water_comparison": water_comparison,
            "debt_history": debt_history,
            "anomalies": anomalies,
            "reminder": live.get("reminder", False),
            "submission_period_start": live.get("submission_period_start"),
            "submission_period_end": live.get("submission_period_end"),
            "unpaid_invoice": (
                latest_total is not None and latest_paid is not None
                and latest_total > latest_paid
            ),
            "year_total_invoices": round(sum(float(item.get("total") or 0) for item in year_invoices), 2),
            "year_total_payments": round(sum(float(item.get("amount") or 0) for item in year_payments), 2),
            "average_invoice": round(sum(invoice_amounts) / len(invoice_amounts), 2) if invoice_amounts else None,
            "highest_invoice": max(invoices, key=lambda item: float(item.get("total") or 0)) if invoices else None,
            "invoice_payment_difference": round(
                sum(float(item.get("total") or 0) for item in year_invoices)
                - sum(float(item.get("amount") or 0) for item in year_payments), 2
            ),
            "average_hot_water_6m": average(last_6, "hot_water"),
            "average_cold_water_6m": average(last_6, "cold_water"),
            "average_hot_water_12m": average(last_12, "hot_water"),
            "average_cold_water_12m": average(last_12, "cold_water"),
            "last_update": last_update,
            "counts": {
                "invoices": len(invoices),
                "payments": len(payments),
                "meter_readings": len(raw_readings),
            },
            "database_path": str(self.path),
            "generated_at": now,
        }
