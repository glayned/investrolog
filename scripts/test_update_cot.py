import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import cot_due
import update_cot as cot
import update_matrix_cot as matrix


MONDAY = date(2026, 12, 14)
WEDNESDAY = date(2026, 12, 16)
FRIDAY = date(2026, 12, 18)


def reports(days):
    return [
        {"cftc_contract_market_code": code, "report_date_as_yyyy_mm_dd": day.isoformat(),
         "m_money_positions_long_all": str(i), "m_money_positions_short_all": "10"}
        for code, _ in matrix.CONTRACTS.values() for i, day in enumerate(days)
    ]


class ReleaseWindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.index = Path(folder.name) / "index.html"
        self.layer = Path(folder.name) / "cot.json"

    def due(self, instant, strip_date, layer_date, *, backup=False):
        self.index.write_text(cot.render_block(strip_date, dict.fromkeys(cot.CONTRACTS, 50)))
        self.layer.write_text(json.dumps({"report_date": layer_date.isoformat(),
                                          "cells": dict.fromkeys(matrix.CONTRACTS, {"signal": 0})}))
        return any(cot_due.due(instant, self.index, self.layer, backup=backup))

    def test_retry_only_the_incomplete_publication(self):
        tick = datetime(2026, 12, 18, 20, 45, tzinfo=timezone.utc)
        self.due(tick, MONDAY, WEDNESDAY)
        self.assertEqual(cot_due.due(tick, self.index, self.layer), (True, False))
        self.due(tick, WEDNESDAY, WEDNESDAY)
        incomplete = json.loads(self.layer.read_text())
        del incomplete["cells"]["NG"]
        self.layer.write_text(json.dumps(incomplete))
        self.assertEqual(cot_due.due(tick, self.index, self.layer), (False, True))
        self.assertEqual(cot_due.due(tick + timedelta(days=3), self.index, self.layer, backup=True),
                         (False, True))

    def test_backup_independent_of_sync_window_and_layer_activity(self):
        for tick in (datetime(2026, 12, 18, 20, 47, tzinfo=timezone.utc),
                     datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc),
                     datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)):
            self.assertTrue(self.due(tick, WEDNESDAY, MONDAY, backup=True))
            self.assertTrue(self.due(tick, MONDAY, WEDNESDAY, backup=True))
            self.assertFalse(self.due(tick, WEDNESDAY, WEDNESDAY, backup=True))

    def test_first_release_and_independent_sources(self):
        old = date(2026, 12, 8)
        tick = datetime(2026, 12, 16, 20, 45, tzinfo=timezone.utc)
        self.assertFalse(self.due(tick - timedelta(minutes=20), old, old))
        self.assertTrue(self.due(tick, old, old))
        self.assertTrue(self.due(tick + timedelta(minutes=20), MONDAY, old))
        self.assertTrue(self.due(tick + timedelta(minutes=40), old, MONDAY))
        self.assertFalse(self.due(tick + timedelta(hours=1), old, old))
        self.assertFalse(self.due(tick, MONDAY, MONDAY))
        self.assertFalse(self.due(tick + timedelta(days=1), MONDAY, MONDAY))
        self.assertTrue(self.due(tick + timedelta(days=2), MONDAY, MONDAY))
        self.assertFalse(self.due(tick + timedelta(days=2), WEDNESDAY, WEDNESDAY))

    def test_summer_time_and_monday_holiday(self):
        tick = datetime(2027, 7, 7, 19, 45, tzinfo=timezone.utc)
        old, holiday = date(2027, 6, 30), date(2027, 7, 2)
        self.assertTrue(self.due(tick, old, old))
        self.assertFalse(self.due(tick, holiday, holiday))
        self.assertFalse(self.due(tick + timedelta(hours=1), old, old))


class CotTests(unittest.TestCase):
    def test_old_tuesdays_and_first_two_releases(self):
        tuesdays = [date(2026, 12, 8) - timedelta(weeks=i) for i in range(260)]
        for latest, release in [(tuesdays[0], date(2026, 12, 11)),
                                (MONDAY, WEDNESDAY), (WEDNESDAY, FRIDAY)]:
            with self.subTest(latest=latest):
                days = [day for day in (WEDNESDAY, MONDAY) if day <= latest] + tuesdays
                rows = reports(days)
                day, values = cot.calculate(rows, release)
                self.assertEqual(day, latest)
                self.assertEqual(values, dict.fromkeys(cot.CONTRACTS, 0))
                with patch.object(cot, "fetch_json", return_value=rows) as fetch:
                    layer = matrix.build_layer(release)
                fetch.assert_called_once()
                self.assertEqual(layer["report_date"], latest.isoformat())
                self.assertEqual(set(layer["cells"]), set(matrix.CONTRACTS))
                self.assertEqual(layer["cells"]["NG"]["signal"], 1)

    def test_two_releases_per_week_keep_five_year_window(self):
        for latest in [MONDAY, WEDNESDAY]:
            history = {day - timedelta(weeks=i): day.weekday()
                       for day in (MONDAY, WEDNESDAY) for i in range(260)
                       if day - timedelta(weeks=i) <= latest}
            self.assertEqual(cot.weekly_history(history, latest + timedelta(days=2)),
                             [(latest - timedelta(weeks=i), latest.weekday()) for i in range(260)])

    def test_holiday_shift_and_tie_prefer_newer_report(self):
        latest = date(2026, 12, 30)
        days = [latest - timedelta(weeks=i) for i in range(260)]
        days[1] -= timedelta(days=1)
        history = dict.fromkeys(days, 0)
        history[date(2026, 12, 24)] = 1
        sampled = cot.weekly_history(history, date(2027, 1, 4))
        self.assertEqual(sampled[1], (date(2026, 12, 24), 1))

    def test_reject_duplicate_and_short_history(self):
        rows = reports([MONDAY])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            cot.calculate(rows + rows, WEDNESDAY)
        with self.assertRaisesRegex(ValueError, "260 weeks"):
            cot.calculate(rows, WEDNESDAY)

    def test_reject_stale_or_future_dates(self):
        history = {MONDAY - timedelta(weeks=i): i for i in range(260)}
        for today in (MONDAY - timedelta(days=1), MONDAY + timedelta(days=15)):
            with self.assertRaisesRegex(ValueError, "Unexpected"):
                cot.weekly_history(history, today)

    def test_lagging_market_is_not_stamped_with_new_date(self):
        rows = reports([MONDAY - timedelta(weeks=i) for i in range(261)])[1:]
        with self.assertRaisesRegex(ValueError, "differ"):
            cot.calculate(rows, WEDNESDAY)
        with patch.object(cot, "fetch_json", return_value=rows):
            layer = matrix.build_layer(WEDNESDAY)
        self.assertNotIn("NG", layer["cells"])
        self.assertEqual(len(layer["cells"]), 5)

    def test_old_api_response_cannot_overwrite_either_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cot.json"
            path.write_text(json.dumps({"report_date": WEDNESDAY.isoformat()}))
            with patch.object(matrix, "LAYER_PATH", path), \
                    patch.object(matrix, "build_layer", return_value={"report_date": MONDAY.isoformat()}):
                with self.assertRaisesRegex(ValueError, "older"):
                    matrix.main()
            path.write_text(cot.render_block(WEDNESDAY, dict.fromkeys(cot.CONTRACTS, 50)))
            with patch.object(cot, "INDEX_PATH", path), patch.object(cot, "fetch_rows"), \
                    patch.object(cot, "calculate", return_value=(MONDAY, {})):
                with self.assertRaisesRegex(ValueError, "Refusing"):
                    cot.main()


if __name__ == "__main__":
    unittest.main()
