"""Tests for MOE Archive database calculations."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "custom_components" / "moe_archive"))
from database import MoeArchiveDatabase


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = MoeArchiveDatabase(str(Path(self.temp_dir.name) / "archive.db"))
        self.database.initialize()

    def tearDown(self):
        self.temp_dir.cleanup()

    def save_reading(self, meter_code, period, reading):
        self.database.save_meter_reading(
            "12345678",
            {
                "meter_code": meter_code,
                "zone_t1_last_indication": reading,
                "last_indications_date": period,
            },
            period,
        )

    def test_usage_sums_both_meters_of_each_water_type(self):
        first = {
            "180307270": 100,
            "180357814": 200,
            "180357835": 50,
            "180459285": 80,
        }
        second = {
            "180307270": 103,
            "180357814": 204,
            "180357835": 52,
            "180459285": 83,
        }
        for meter, value in first.items():
            self.save_reading(meter, "2026-01-01", value)
        for meter, value in second.items():
            self.save_reading(meter, "2026-02-01", value)

        dashboard = self.database.get_dashboard("12345678")
        february = next(item for item in dashboard["usage"] if item["period"] == "2026-02")
        self.assertEqual(february["hot_water"], 7)
        self.assertEqual(february["cold_water"], 5)

    def test_partial_pair_is_not_reported_as_total_usage(self):
        self.save_reading("180307270", "2026-01-01", 100)
        self.save_reading("180357814", "2026-01-01", 200)
        self.save_reading("180307270", "2026-02-01", 103)
        self.save_reading("180357814", "2026-02-01", 204)
        self.save_reading("180357835", "2026-01-01", 50)
        self.save_reading("180459285", "2026-01-01", 80)
        self.save_reading("180357835", "2026-02-01", 52)

        dashboard = self.database.get_dashboard("12345678")
        february = next(item for item in dashboard["usage"] if item["period"] == "2026-02")
        self.assertEqual(february["hot_water"], 7)
        self.assertNotIn("cold_water", february)

    def test_decreasing_reading_is_anomaly_not_negative_usage(self):
        self.save_reading("180307270", "2026-01-01", 100)
        self.save_reading("180307270", "2026-02-01", 90)
        dashboard = self.database.get_dashboard("12345678")
        self.assertEqual(len(dashboard["anomalies"]), 1)
        self.assertEqual(dashboard["anomalies"][0]["difference"], -10)
        self.assertEqual(dashboard["usage"], [])


if __name__ == "__main__":
    unittest.main()
