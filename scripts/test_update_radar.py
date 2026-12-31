import datetime as dt
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import update_gas_context as gas_context
import update_radar as radar
import update_macro as macro
import update_reactions as reactions


class RadarTest(unittest.TestCase):
    def test_ng_roll_and_close_times(self):
        at = dt.datetime(2026, 12, 31, 15, 30, tzinfo=dt.timezone.utc)
        bars = {at + dt.timedelta(minutes=i * 5 - 5): {"close": {"value": 100 + i}}
                for i in range(7)}
        with patch.object(gas_context, "candles", side_effect=[bars, {}, bars]) as fetch:
            self.assertEqual(gas_context.gas_move("test", at),
                             {"symbol": "NGG27", "moves": [1, 3, 6]})
            self.assertEqual(fetch.call_args.args[1], "NGG27@XNYM")
        with patch.object(gas_context, "candles", side_effect=[bars, {}, {}]):
            self.assertIsNone(gas_context.gas_move("test", at))

    def test_ng_forecast_zero_and_units(self):
        stamp = "2026-12-31T15:30:00+00:00"
        event = {"ticker": "ECONOMICS:USNGSC", "country": "US", "scale": "B",
                 "unit": "cf", "date": stamp, "forecast": 0}
        rows = [event, dict(event, scale="M", forecast=7)]
        with patch.object(gas_context, "fetch", return_value=json.dumps({"result": rows})):
            self.assertEqual(gas_context.forecasts([stamp]), {dt.datetime.fromisoformat(stamp): 0})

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
            <d:BC_2YEAR>3.81</d:BC_2YEAR>
            </m:properties></feed>"""
        with patch.object(radar, "fetch", return_value=xml):
            day = dt.date(2026, 4, 10)
            short = {}
            self.assertEqual(radar.yield_curve(2026, False, short)[day], 411)
            self.assertEqual(short[day], 381)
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


class ReactionTest(unittest.TestCase):
    release = dt.datetime(2026, 12, 10, 13, 30, tzinfo=dt.timezone.utc)

    def test_independent_windows_and_dollar_endpoints(self):
        def bar(close, volume):
            return {key: {"value": value} for key, value in
                    (("high", 12), ("low", 8), ("close", close), ("volume", volume))}

        bars = {self.release + i * reactions.MINUTE: bar(10, 1) for i in range(-30, 30, 5)}
        bars[self.release - 5 * reactions.MINUTE] = bar(12, 5)
        bars[self.release + 25 * reactions.MINUTE] = bar(8, 5)
        result = reactions.metal_context(bars, self.release)
        self.assertEqual(result["before"], {"vsVwap": 16.129, "flow": 50})
        self.assertEqual(result["after"], {"vsVwap": -17.2414, "flow": -50})
        self.assertEqual(reactions.dollar_move(bars, self.release), -33.3333)
        del bars[self.release]
        self.assertIsNone(reactions.metal_context(bars, self.release))
        del bars[self.release + 25 * reactions.MINUTE]
        self.assertIsNone(reactions.dollar_move(bars, self.release))
        with self.assertRaises(ValueError):
            reactions.window_stats([bar(10, 0)])

    def test_common_closed_minutes_only(self):
        gold = {self.release + i * reactions.MINUTE: 200 for i in range(-1, 30)}
        silver = dict.fromkeys(gold, 20)
        gold[self.release] = 202
        silver[self.release + 29 * reactions.MINUTE] = 25
        result = reactions.reaction(self.release, gold, silver)
        self.assertEqual(result["gc"][:2], [0, 1])
        self.assertEqual(result["si"][-1], 25)
        self.assertEqual(result["ratio"][-1], 8)
        del silver[self.release]
        silver[self.release + 30 * reactions.MINUTE] = 26
        self.assertIsNone(reactions.reaction(self.release, gold, silver))

    def test_wait_for_close_retry_and_reuse(self):
        at = self.release.isoformat()
        feed = {"cpi": {"values": [at]}}
        archive = {}
        bars = {self.release + i * reactions.MINUTE: 20 for i in range(-1, 30)}
        with patch.object(reactions, "candles", return_value={}), \
                patch.object(reactions, "login", return_value="test") as login, \
                patch.object(reactions, "prices", side_effect=[bars, {}, {}, {}, bars, bars]):
            reactions.refresh(feed, archive, self.release + 30 * reactions.MINUTE)
            login.assert_not_called()
            self.assertEqual(reactions.refresh(feed, archive, self.release + 35 * reactions.MINUTE), 1)
            self.assertEqual(reactions.refresh(feed, archive, self.release + 60 * reactions.MINUTE), 0)
            self.assertEqual(len(archive["cpi"][at]["ratio"]), 31)
            with patch.object(reactions, "candles", return_value={}) as retry:
                reactions.refresh(feed, archive, self.release + 90 * reactions.MINUTE)
                self.assertEqual(retry.call_count, 3)
            archive["cpi"][at]["context"] = {"dx": 0, "gc": {}, "si": {}}
            reactions.refresh(feed, archive, self.release + 95 * reactions.MINUTE)
            self.assertEqual(login.call_count, 3)

    def test_partial_context_survives_a_retry_for_the_pair(self):
        at = self.release.isoformat()
        feed = {"cpi": {"values": [at]}}
        archive = {"cpi": {at: None}}
        bar = {key: {"value": 10} for key in ("high", "low", "close", "volume")}
        bars = {self.release + i * reactions.MINUTE: bar for i in range(-30, 30, 5)}
        prices = dict.fromkeys(bars, 10)
        with patch.object(reactions, "candles", side_effect=[bars, {}, bars, bars]) as candles, \
                patch.object(reactions, "prices", side_effect=[{}, {}, prices, {}, {}, {}, prices, prices]):
            reactions.refresh(feed, archive, self.release + 35 * reactions.MINUTE, "test")
            point = archive["cpi"][at]
            self.assertNotIn("gc", point)
            self.assertEqual(point["context"]["dx"], 0)
            self.assertIsNotNone(point["context"]["gc"])
            self.assertIsNone(point["context"]["si"])
            reactions.refresh(feed, archive, self.release + 60 * reactions.MINUTE, "test")
            recovered = archive["cpi"][at]
            self.assertEqual(recovered["step"], 5)
            self.assertEqual(recovered["context"]["dx"], 0)
            self.assertIsNotNone(recovered["context"]["si"])
            self.assertEqual(candles.call_count, 4)

    def test_calendar_rollover_and_closed_market(self):
        sunday = dt.datetime(2026, 5, 31, 1, 30, tzinfo=dt.timezone.utc)
        prior = {"values": [sunday.isoformat()]}
        calendar = macro.calendar_snapshot([self.release], prior, self.release.date())
        archive = {}
        reactions.refresh({"pmi": calendar}, archive, self.release)
        self.assertEqual(archive["pmi"], {sunday.isoformat(): {"closed": True}})

    def test_monday_pmi_uses_paired_five_minute_fallback(self):
        monday = dt.datetime(2026, 11, 30, 1, 30, tzinfo=dt.timezone.utc)
        bars = {monday + i * reactions.MINUTE: 20 for i in range(-5, 30, 5)}
        archive = {}
        with patch.object(reactions, "prices", side_effect=[{}, {}, bars, bars]), \
                patch.object(reactions, "candles", return_value={}):
            reactions.refresh({"pmi": {"values": [monday.isoformat()]}}, archive,
                              monday + 35 * reactions.MINUTE, "test")
        point = archive["pmi"][monday.isoformat()]
        self.assertEqual(point["step"], 5)
        self.assertEqual(point["ratio"], [1] * 7)


class MacroTest(unittest.TestCase):
    def test_freeze_forecast_and_first_actual_for_the_exact_release(self):
        at = dt.datetime(2027, 1, 8, 13, 30, tzinfo=dt.timezone.utc)
        stamp = at.isoformat()
        schedule = {"values": [stamp]}
        jobs = {"referenceDate": "2026-12-31", "forecast": 67, "actual": 95, "previous": -6}
        events = {(at, "USNFP"): jobs,
                  (at, "USUR"): {"referenceDate": "2026-11-30", "forecast": 4},
                  (at + dt.timedelta(hours=1), "USAHE"): {"referenceDate": "2026-12-31", "forecast": 0.3}}
        before = macro.consensus_snapshot("nfp", schedule, events, {}, at - reactions.MINUTE)
        self.assertEqual(before[stamp]["forecast"], [67, None, None])
        self.assertIsNone(before[stamp]["actual"][0])
        jobs["forecast"] = 0
        before = macro.consensus_snapshot("nfp", schedule, events, before, at - reactions.MINUTE)
        jobs["forecast"] = 72
        after = macro.consensus_snapshot("nfp", schedule, events, before, at)
        jobs["actual"] = 103
        revised = macro.consensus_snapshot("nfp", schedule, events, after, at + reactions.MINUTE)
        self.assertEqual(revised[stamp]["forecast"][0], 0)
        self.assertEqual(revised[stamp]["actual"][0], 95)
        self.assertEqual(macro.consensus_snapshot("nfp", schedule, {}, revised, at), revised)

    def test_consensus_events_chunks_long_lookback(self):
        calls = []
        def fake_fetch(url, **kwargs):
            calls.append(url)
            return json.dumps({"result": [{
                "country": "US", "date": "2026-12-04T13:30:00Z", "ticker": "ECONOMICS:USNFP",
                "scale": "K", "referenceDate": "2026-11-30", "forecast": 90, "actual": -6
            }]}).encode()
        with patch.object(macro, "fetch", side_effect=fake_fetch):
            events = macro.consensus_events(dt.date(2026, 12, 31), lookback=200)
        self.assertGreaterEqual(len(calls), 3)
        self.assertEqual(len(events), 1)

    def test_calendar_units_and_duplicate_periods(self):
        row = {"country": "US", "date": "2027-01-08T13:30:00Z", "ticker": "ECONOMICS:USNFP",
               "scale": "K", "referenceDate": "2026-12-31", "forecast": 67}
        payload = [row, dict(row, referenceDate="2026-11-30"),
                   dict(row, ticker="ECONOMICS:USUR"), dict(row, ticker="ECONOMICS:USNPP")]
        with patch.object(macro, "fetch", return_value=json.dumps({"result": payload}).encode()):
            events = macro.consensus_events(dt.date(2026, 12, 31))
        self.assertEqual(len(events), 1)
        self.assertIsNone(next(iter(events.values())))

    def test_revision_keeps_first_observation_and_repeated_run_is_stable(self):
        today = dt.date(2027, 1, 10)
        prior = macro.series_snapshot([["2026-11-01", 110]], None, today)
        rows = [["2026-11-01", 90], ["2026-12-01", 140]]
        revised = macro.series_snapshot(rows, prior, today)
        self.assertEqual(revised["revisions"]["2026-11-01"][0]["values"], [110])
        self.assertEqual(macro.series_snapshot(rows, revised, today), revised)
        with self.assertRaisesRegex(ValueError, "backwards"):
            macro.series_snapshot(prior["values"], revised, today)

    def test_eastern_dst_and_bea_utc(self):
        calendar = b"""BEGIN:VEVENT
DTSTART;TZID=US-Eastern:20270108T083000
SUMMARY:Employment Situation
END:VEVENT
BEGIN:VEVENT
DTSTART;TZID=America/New_York:20270402T083000
SUMMARY:Employment Situation
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE-TIME:20270128T133000Z
SUMMARY:Personal Income and Outlays
END:VEVENT"""
        dates = macro.ical(calendar, "Employment Situation")
        self.assertEqual([d.astimezone(dt.timezone.utc).hour for d in dates], [13, 12])
        self.assertEqual(macro.ical(calendar, "Personal Income and Outlays"),
                         [dt.datetime(2027, 1, 28, 13, 30, tzinfo=dt.timezone.utc)])

    def test_industrial_calendar_skips_revisions(self):
        html = b"<p><strong>2027:</strong> January&nbsp;15, February 2 (annual revision), and March 15.</p>"
        dates = macro.industrial_calendar(html)
        self.assertEqual([d.month for d in dates], [1, 3])
        self.assertEqual([d.astimezone(dt.timezone.utc).hour for d in dates], [14, 13])

    def test_exact_months_and_missing_comparisons(self):
        jan = dt.date(2027, 1, 1)
        rows = {jan: {"A": "100.25", "B": "150100"},
                dt.date(2026, 12, 1): {"A": "100", "B": "150106"},
                dt.date(2026, 1, 1): {"A": "."},
                dt.date(2025, 12, 1): {"A": "95"}}
        self.assertEqual(macro.observation(rows, jan, "A", "mom"), 0.3)
        self.assertEqual(macro.observation(rows, jan, "B", "jobs"), -6)
        self.assertIsNone(macro.observation(rows, jan, "A", "yoy"))


if __name__ == "__main__":
    unittest.main()
