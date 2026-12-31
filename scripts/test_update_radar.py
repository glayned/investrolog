import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import update_radar as radar


class RadarTest(unittest.TestCase):
    def test_storage_holiday_and_seasonal_threshold(self):
        today = dt.date(2026, 12, 30)
        last = dt.date(2026, 12, 18)
        lower = {
            "series_id": "png.nw2_epg0_swo_r48_bcf.w",
            "data": [["2026-12-18", 3655], ["2026-12-11", 3756]],
            "calculated": {"5yr-avg": 3428, "net_change": -101},
        }
        report = {"current_week": last.isoformat(), "release_date": "2026-Dec-23", "series": [lower]}
        sources = {
            "wngsr.json": json.dumps(report).encode("utf-8-sig"),
            "ngs.html": b"Next Release:</strong> December 31, 2026",
            "schedule.html": b"<tr><td>December 23, 2026</td><td>12:00 p.m.</td></tr>",
        }
        def series(filename, column):
            rows = {last - dt.timedelta(weeks=i): 3500 for i in range(56)}
            if filename == "ngsstats.xls":
                rows[last + dt.timedelta(weeks=1)] = 3316
            return rows

        with patch.object(radar, "fetch", lambda url: sources[url.split("/")[-1]]), \
                patch.object(radar, "storage_series", series):
            feed = radar.gas(today)
            self.assertEqual(feed["releases"][-1], "2026-12-23T12:00:00-05:00")
            self.assertEqual(feed["next"], "2026-12-31T10:30:00-05:00")
            self.assertEqual(feed["weeks"][-1], ["2026-12-18", 3655, 3428, -101])
            self.assertEqual(feed["nextAverage"] - feed["weeks"][-1][2], -112)
            lower["calculated"]["net_change"] = -50
            sources["wngsr.json"] = json.dumps(report).encode()
            with self.assertRaisesRegex(ValueError, "Invalid change"):
                radar.gas(today)

    def test_consecutive_holidays_monday_then_wednesday(self):
        schedule = (b"<tr><td>December 29, 2025 - (Updated)</td><td>12:00 p.m.</td></tr>"
                    b"<tr><td>December 31, 2025</td><td>12:00 p.m.</td></tr>")
        for friday, publication, upcoming in [
            (12, "2025-Dec-18", "December 29, 2025"),
            (19, "2025-Dec-29", "December 31, 2025"),
            (26, "2025-Dec-31", "January 8, 2026"),
        ]:
            last = dt.date(2025, 12, friday)
            series = {last - dt.timedelta(weeks=i): 3500 for i in range(56)}
            report = {
                "current_week": last.isoformat(), "release_date": publication,
                "series": [{"series_id": "png.nw2_epg0_swo_r48_bcf.w",
                            "data": [[last.isoformat(), 3490]],
                            "calculated": {"5yr-avg": 3400, "net_change": -10}}],
            }
            with self.subTest(friday=friday), patch.object(
                radar, "storage_series", side_effect=[series.copy(), series.copy()]
            ), patch.object(radar, "fetch", side_effect=[
                json.dumps(report), ("Next Release:</strong> " + upcoming).encode(), schedule
            ]):
                feed = radar.gas(dt.date(2025, 12, 31))
                dates = feed["releases"] + [feed["next"]]
                self.assertEqual(dates[3 - (friday-12)//7], "2025-12-29T12:00:00-05:00")
                self.assertEqual(dates, sorted(set(dates)))

    def test_yields_quoted_in_basis_points(self):
        xml = b"""<feed xmlns:m="metadata" xmlns:d="data"><m:properties>
            <d:NEW_DATE>2026-04-10T00:00:00</d:NEW_DATE>
            <d:BC_10YEAR>4.11</d:BC_10YEAR><d:TC_10YEAR>1.87</d:TC_10YEAR>
            </m:properties></feed>"""
        with patch.object(radar, "fetch", return_value=xml):
            day = dt.date(2026, 4, 10)
            self.assertEqual(radar.yield_curve(2026, False)[day], 411)
            self.assertEqual(radar.yield_curve(2026, True)[day], 187)
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                radar.rates(day)

    def test_fomc_meeting_spanning_two_months(self):
        html = """2027 FOMC Meetings
        <div class="fomc-meeting__month"><strong>Apr/May</strong></div>
        <div class="fomc-meeting__date">30-1</div>"""
        self.assertEqual(radar.meetings(html), [["2027-04-30", "2027-05-01"]])

    def test_probabilities_use_yes_and_filter_low_volume(self):
        market = {
            "groupItemTitle": "No change", "outcomes": '["No","Yes"]',
            "outcomePrices": '["0.6","0.4"]', "acceptingOrders": True,
            "volume24hr": 20000, "updatedAt": "2026-12-21T01:02:03Z",
        }
        event = {
            "slug": "fed-decision-in-january", "seriesSlug": "fomc",
            "endDate": "2027-01-27T19:00:00Z",
            "markets": [market, dict(market, volume24hr=99), dict(market, closed=True)],
        }
        with patch.object(radar, "fetch", return_value=json.dumps([event])):
            quotes = radar.expectations(dt.date(2026, 12, 21))["markets"]
            self.assertEqual([quote["price"] for quote in quotes], [0.4])
            self.assertEqual(quotes[0]["meeting"], "2027-01-27")

    def test_failure_and_rollback_do_not_block_other_feeds(self):
        def gas(today):
            raise TimeoutError("offline")

        def rates(today):
            return {"date": "2026-12-10"}

        def fed(today):
            return {"date": "2026-12-30"}

        def expectations(today):
            return {"date": "2026-12-30", "price": float("nan")}

        with TemporaryDirectory() as directory, patch.multiple(
            radar, OUTPUT=Path(directory), gas=gas, rates=rates, fed=fed, expectations=expectations
        ):
            previous = '{"date":"2026-12-20"}'
            for source in ("gas", "rates", "expectations"):
                (radar.OUTPUT / f"{source}.json").write_text(previous)
            self.assertEqual(radar.main(), 1)
            for source in ("gas", "rates", "expectations"):
                self.assertEqual((radar.OUTPUT / f"{source}.json").read_text(), previous)
            self.assertEqual(json.loads((radar.OUTPUT / "fed.json").read_text())["date"], "2026-12-30")
            self.assertFalse(list(radar.OUTPUT.glob("*.tmp")))


if __name__ == "__main__":
    unittest.main()
