#!/usr/bin/env python3
"""Offline tests for update_matrix_options.py: python3 scripts/test_update_matrix_options.py"""

import datetime as dt
import hashlib
import json
import sqlite3
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import update_matrix_options as umo

TODAY = dt.date(2026, 11, 23)
LAST = dt.date(2026, 11, 20)


def make_db(sessions=80, skew=lambda n: n, iv=lambda n: 0.2 + n / 1000, last=LAST, ticker="GC", **last_row):
    """A database with `sessions` weekdays for one market; values rise unless told otherwise."""
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE daily_metrics (symbol, date, dte, atm_iv, rr_25, futures_price, "
               "flip_strike, flip_quality, pc_oi_ratio)")
    db.execute("CREATE TABLE futures_eod (symbol, date, close, volume)")
    day, days = last, []
    while len(days) < sessions:
        if day.weekday() < 5:
            days.append(day)
        day -= dt.timedelta(days=1)
    for n, day in enumerate(reversed(days)):
        row = {"dte": 30, "atm_iv": iv(n), "rr_25": skew(n), "futures_price": 100.0,
               "flip_strike": 90.0, "flip_quality": "ok", "pc_oi_ratio": 0.5}
        if n == sessions - 1:
            row.update(last_row)
        db.execute("INSERT INTO daily_metrics VALUES (?,?,?,?,?,?,?,?,?)", (
            f"{ticker}F27", day.isoformat(), row["dte"], row["atm_iv"], row["rr_25"],
            row["futures_price"], row["flip_strike"], row["flip_quality"], row["pc_oi_ratio"]))
        db.execute("INSERT INTO daily_metrics VALUES (?,?,?,?,?,?,?,?,?)", (
            f"{ticker}G27", day.isoformat(), 60, row["atm_iv"] - 0.05, 0.0, 100.0, 90.0, "ok", 1.0))
        db.execute("INSERT INTO futures_eod VALUES (?,?,?,?)",
                   (f"{ticker}F27", day.isoformat(), 100 + (n % 2), 1000))
    return db


class BuildLayers(unittest.TestCase):
    def cells(self, db, today=TODAY):
        layers = umo.build_layers(db, today)
        return {layer_id: layer["cells"].get("GC") for layer_id, layer in layers.items()}, layers

    def test_highest_skew_and_iv(self):
        cells, layers = self.cells(make_db())
        self.assertEqual(cells["options"]["signal"], 1)
        self.assertEqual(cells["options"]["metric"], "RR p100")
        self.assertEqual(cells["vol"]["level"], 2)
        self.assertEqual(cells["vol"]["metric"], "IV p100")
        self.assertIn("above the gamma flip", cells["options"]["note"]["en"])
        self.assertIn("priced above the next one", cells["vol"]["note"]["en"])
        self.assertIn("20-day realised", cells["vol"]["note"]["en"])
        self.assertEqual(layers["options"]["report_date"], LAST.isoformat())
        self.assertEqual(set(layers["options"]["cells"]), {"GC"})

    def test_lowest_and_middle_skew(self):
        cells, _ = self.cells(make_db(skew=lambda n: -n, iv=lambda n: 0.5 - n / 1000))
        self.assertEqual((cells["options"]["signal"], cells["vol"]["level"]), (-1, 0))
        cells, _ = self.cells(make_db(skew=lambda n: n % 2, rr_25=0.5, futures_price=80.0))
        self.assertEqual(cells["options"]["signal"], 0)
        self.assertIn("below the gamma flip", cells["options"]["note"]["en"])

    def test_dearer_side_follows_the_sign_not_the_rank(self):
        # Always-positive skew at its low: leans to puts versus history, yet calls are still dearer.
        cells, _ = self.cells(make_db(skew=lambda n: 1 - n / 1000))
        self.assertEqual(cells["options"]["signal"], -1)
        self.assertIn("towards puts more than usual", cells["options"]["note"]["en"])
        self.assertIn("Calls are priced above puts", cells["options"]["note"]["en"])
        cells, _ = self.cells(make_db(skew=lambda n: n / 1000 - 1))
        self.assertEqual(cells["options"]["signal"], 1)
        self.assertIn("Puts are priced above calls", cells["options"]["note"]["en"])

    def test_thresholds(self):
        for rank, signal in ((75, 1), (74, 0), (26, 0), (25, -1)):
            # 100 sessions with distinct skews 0..99: the last one sits at the given percentile.
            db = make_db(sessions=100, skew=lambda n: n if n < 99 else -1, rr_25=rank - 1.5)
            cells, _ = self.cells(db)
            self.assertEqual((cells["options"]["metric"], cells["options"]["signal"]), (f"RR p{rank}", signal))

    def test_private_values_stay_out(self):
        _, layers = self.cells(make_db(futures_price=4321.5, flip_strike=4288.25))
        text = json.dumps(layers, ensure_ascii=False)
        for secret in ("4321", "4288", "GCF27", "flip_strike", "futures_price"):
            self.assertNotIn(secret, text)
        for layer in layers.values():
            self.assertEqual(
                set(layer), {"schema", "layer", "source", "report_date", "valid_until", "cells"})
            self.assertEqual(
                layer["valid_until"],
                (dt.date.fromisoformat(layer["report_date"])
                 + dt.timedelta(days=umo.MAX_AGE_DAYS)).isoformat())
            for cell in layer["cells"].values():
                self.assertLessEqual(len(cell["metric"]), 12)
                self.assertTrue(all(0 < len(v) <= umo.NOTE_MAX for v in cell["note"].values()))

    def test_short_history_and_missing_values(self):
        self.assertEqual(umo.build_layers(make_db(sessions=umo.MIN_HISTORY - 1), TODAY), {})
        cells, _ = self.cells(make_db(rr_25=None))
        self.assertNotIn("options", cells)
        self.assertEqual(cells["vol"]["metric"], "IV p100")
        cells, _ = self.cells(make_db(flip_quality="weak", pc_oi_ratio=None))
        self.assertNotIn("gamma", cells["options"]["note"]["en"])
        self.assertNotIn("Put/call", cells["options"]["note"]["en"])

    def test_stale_and_expiry_week(self):
        self.assertEqual(umo.build_layers(make_db(), LAST + dt.timedelta(days=umo.MAX_AGE_DAYS + 1)), {})
        self.assertIn("vol", umo.build_layers(make_db(), LAST + dt.timedelta(days=umo.MAX_AGE_DAYS)))
        # In the expiry week the next contract becomes the front one.
        cells, _ = self.cells(make_db(dte=umo.MIN_DTE - 1))
        self.assertIn("ratio: 1.0", cells["options"]["note"]["en"])
        self.assertNotIn("realised", cells["vol"]["note"]["en"])
        self.assertNotIn("priced above the next one", cells["vol"]["note"]["en"])

    def test_empty_database(self):
        db = make_db(sessions=0)
        self.assertEqual(umo.build_layers(db, TODAY), {})


def eod_db(rows):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE futures_eod (symbol, date, close, volume)")
    db.executemany("INSERT INTO futures_eod VALUES (?,?,?,?)", rows)
    return db


class Moves(unittest.TestCase):
    def test_only_a_fresh_morning_close_confirms_a_provisional_move(self):
        db = eod_db([("NGF27", "2026-12-07", 100, 10), ("NGF27", "2026-12-08", 100, 10),
                     ("NGF27", "2026-12-09", 99.22, 10)])
        db.execute("CREATE TABLE publications (family, session_date, channel, status)")
        db.executemany("INSERT INTO publications VALUES (?,?,?,?)", [
            ("NG", "2026-12-08", "morning", "published"),
            ("NG", "2026-12-09", "morning", "held_oi"),
            ("NG", "2026-12-09", "evening", "published"),
            ("CL", "2026-12-09", "morning", "published"),
        ])
        today = dt.date(2026, 12, 9)
        tomorrow = today + dt.timedelta(days=1)
        moves = umo.build_moves(db, today=today)
        self.assertEqual(moves["cells"]["NG"]["2026-12-09"], -0.78)
        self.assertEqual(moves["pending"]["NG"], ["2026-12-09"])
        self.assertEqual(umo.build_moves(db, moves, today=tomorrow), moves)
        db.execute("UPDATE publications SET status='published' WHERE status='held_oi'")
        self.assertEqual(umo.build_moves(db, moves, today=today), moves)
        db.execute("DELETE FROM futures_eod WHERE date='2026-12-09'")
        self.assertEqual(umo.build_moves(db, moves, today=tomorrow), moves)
        db.execute("INSERT INTO futures_eod VALUES ('NGF27','2026-12-09',101.14,20)")
        del moves["pending"]  # upgrade a legacy file that already carries the intraday price
        final = umo.build_moves(db, moves, today=tomorrow)
        self.assertEqual(final["pending"]["NG"], [])
        self.assertEqual(final["cells"]["NG"]["2026-12-09"], 1.14)
        self.assertEqual(umo.build_moves(eod_db([]), final, today=tomorrow), final)
        db.execute("DELETE FROM publications WHERE session_date='2026-12-09'")
        db.execute("UPDATE futures_eod SET close=99.22 WHERE date='2026-12-09'")
        self.assertEqual(umo.build_moves(db, final, today=tomorrow), final)

    def test_backfill_requires_confirmation_of_the_shorter_move(self):
        db = eod_db([("NGF27", "2026-12-04", 100, 10), ("NGF27", "2026-12-07", 100, 10),
                     ("NGF27", "2026-12-08", 110, 10), ("NGF27", "2026-12-09", 121, 10)])
        db.execute("CREATE TABLE publications (family, session_date, channel, status)")
        db.execute("INSERT INTO publications VALUES ('NG','2026-12-08','morning','published')")
        old = {"layer": "moves", "cells": {"NG": {"2026-12-07": 0, "2026-12-09": 21}},
               "pending": {"NG": []}}
        today = dt.date(2026, 12, 10)
        moves = umo.build_moves(db, old, today=today)
        self.assertEqual(moves["cells"]["NG"], {"2026-12-07": 0, "2026-12-08": 10, "2026-12-09": 10})
        self.assertEqual(moves["pending"]["NG"], ["2026-12-09"])
        self.assertEqual(umo.build_moves(db, moves, today=today), moves)
        db.execute("INSERT INTO publications VALUES ('NG','2026-12-09','morning','published')")
        final = umo.build_moves(db, moves, today=today)
        self.assertEqual(final["pending"]["NG"], [])
        self.assertEqual(final["cells"], moves["cells"])

    def test_change_is_measured_on_one_contract(self):
        db = eod_db([
            ("NGZ26", "2026-11-19", 3.00, 900), ("NGF27", "2026-11-19", 4.00, 100),
            ("NGZ26", "2026-11-20", 3.30, 400), ("NGF27", "2026-11-20", 4.20, 600),  # the roll
            ("NGF27", "2026-11-23", 4.41, 700),
            ("NGF27", "2026-11-26", 4.41, 0),  # a holiday carried forward
            ("NGF27", "2026-11-27", 0, 500),
            ("NGG27", "2026-11-30", 5.00, 500),  # no contract shared with the session before
            ("GCF27", "2026-11-20", 99.0, 5),
        ])
        self.assertEqual(umo.daily_moves(db, "NG"),
                         ("2026-11-19", {"2026-11-20": 5.0, "2026-11-23": 5.0, "2026-11-30": None}))
        self.assertEqual(umo.daily_moves(db, "GC"), ("2026-11-20", {}))
        self.assertEqual(umo.daily_moves(db, "CL"), (None, {}))

    def test_file_holds_no_prices_and_keeps_older_sessions(self):
        db = eod_db([("GCF27", "2026-11-20", 4321.5, 10), ("GCF27", "2026-11-23", 4364.72, 10),
                     ("GCF27", "2026-11-24", 4364.72, 10)])
        previous = {"layer": "moves", "cells": {
            "GC": {"2026-11-19": 0.5, "2026-11-23": 9.9}, "CL": {"2026-11-19": -1.2}, "XX": {"2026-11-19": 1}}}
        moves = umo.build_moves(db, previous)
        self.assertEqual(moves["cells"], {
            "CL": {"2026-11-19": -1.2},
            "GC": {"2026-11-19": 0.5, "2026-11-23": 1.0, "2026-11-24": 0.0}})
        self.assertEqual(moves["report_date"], "2026-11-24")
        text = json.dumps(moves)
        for secret in ("4321", "4364", "GCF27"):
            self.assertNotIn(secret, text)
        self.assertIsNone(umo.build_moves(eod_db([]), {"layer": "options", "cells": {"GC": {"2026-11-19": 1}}}))
        self.assertEqual(umo.build_moves(eod_db([]), previous)["cells"]["GC"], previous["cells"]["GC"])

    def test_session_lost_by_the_database_stays_published(self):
        db = eod_db([("GCF27", "2026-11-19", 100, 1), ("GCF27", "2026-11-23", 110, 1),
                     ("GCF27", "2026-11-24", 121, 1)])
        previous = {"layer": "moves", "cells": {"GC": {"2026-11-20": 4.0, "2026-11-23": 5.77, "2026-11-24": 9.0}}}
        self.assertEqual(umo.build_moves(db, previous)["cells"]["GC"],
                         {"2026-11-20": 4.0, "2026-11-23": 5.77, "2026-11-24": 10.0})
        del previous["cells"]["GC"]["2026-11-23"]
        self.assertIsNone(umo.build_moves(db, previous)["cells"]["GC"]["2026-11-23"])
        # 20th backfilled, 23rd lost: the kept change of the 23rd ran from the 19th, over the 20th.
        db = eod_db([("GCF27", "2026-11-18", 100, 1), ("GCF27", "2026-11-19", 100, 1),
                     ("GCF27", "2026-11-20", 110, 1), ("GCF27", "2026-11-24", 121, 1)])
        previous = {"layer": "moves", "cells": {"GC": {"2026-11-19": 0.0, "2026-11-23": 15.0, "2026-11-24": 5.22}}}
        self.assertEqual(umo.build_moves(db, previous)["cells"]["GC"],
                         {"2026-11-19": 0.0, "2026-11-20": 10.0, "2026-11-23": None, "2026-11-24": 5.22})
        # The missing 23rd is still the baseline of the confirmed 24th.
        previous["pending"] = {"GC": []}
        db.execute("CREATE TABLE publications (family, session_date, channel, status)")
        db.executemany("INSERT INTO publications VALUES ('GC',?,'morning','published')",
                       [("2026-11-20",), ("2026-11-24",)])
        moves = umo.build_moves(db, previous, today=dt.date(2026, 11, 25))
        self.assertEqual(moves["cells"]["GC"]["2026-11-24"], 5.22)
        self.assertEqual(moves["pending"]["GC"], [])
        # The oldest published change keeps its value when its baseline session gains a change.
        previous = {"layer": "moves", "cells": {"GC": {"2026-11-23": 15.0, "2026-11-24": 5.22}}}
        self.assertEqual(umo.build_moves(db, previous)["cells"]["GC"],
                         {"2026-11-19": 0.0, "2026-11-20": 10.0, "2026-11-23": 15.0, "2026-11-24": 5.22})

    def test_write_and_read(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            self.assertIsNone(umo.read_moves(folder))
            umo.write_moves(None, folder)
            self.assertEqual(list(folder.iterdir()), [])
            moves = umo.build_moves(eod_db([("GCF27", "2026-11-20", 100, 1), ("GCF27", "2026-11-23", 101, 1)]))
            umo.write_moves(moves, folder)
            self.assertEqual(umo.read_moves(folder), moves)


class Files(unittest.TestCase):
    def test_prune_and_write(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "options.json").write_text(json.dumps({"report_date": "2026-11-10"}))
            (folder / "vol.json").write_text(json.dumps({"report_date": LAST.isoformat()}))
            umo.prune(TODAY, folder)
            self.assertEqual([p.name for p in folder.iterdir()], ["vol.json"])
            (folder / "options.json").write_text("not json")
            umo.prune(TODAY, folder)
            self.assertEqual([p.name for p in folder.iterdir()], ["vol.json"])
            layers = umo.build_layers(make_db(rr_25=None), TODAY)
            (folder / "options.json").write_text("{}")
            umo.write_layers(layers, folder)
            self.assertEqual([p.name for p in folder.iterdir()], ["vol.json"])
            self.assertEqual(json.loads((folder / "vol.json").read_text(encoding="utf-8"))["layer"], "vol")

    def test_signature_is_stable(self):
        request = umo.signed_request("bucket", "options_history.db", "KEY", "SECRET",
                                     dt.datetime(2026, 11, 23, 4, 40, tzinfo=dt.timezone.utc))
        self.assertEqual(request.full_url, "https://storage.yandexcloud.net/bucket/options_history.db")
        auth = request.get_header("Authorization")
        self.assertIn("Credential=KEY/20261123/ru-central1/s3/aws4_request", auth)
        self.assertNotIn("SECRET", auth)
        self.assertRegex(auth, r"Signature=[0-9a-f]{64}$")


class NgBridgeTest(unittest.TestCase):
    def test_settle_candle_window_and_dst(self):
        for date, hour in (("2026-12-18", 22), ("2026-07-17", 21)):
            with self.subTest(date=date), patch.object(umo, "moex_iss_opener") as opener:
                def bar(hour, minute, price, volume):
                    return [f"{date} {hour:02}:{minute:02}:00", price, volume]

                rows = [
                    bar(hour, 30, 4.0, 1), bar(hour, 29, 3.578, 1),
                    bar(hour, 27, 3.581, 1), bar(hour - 1, 59, 3.6, 1),
                ]
                request = opener.return_value.open
                response = request.return_value.__enter__.return_value

                def fetch():
                    response.read.return_value = json.dumps({
                        "candles": {"columns": ["begin", "close", "volume"], "data": rows}
                    }).encode()
                    return umo.fetch_moex_settle_candle("NGZ6", date)

                candle = fetch()
                self.assertEqual(candle["settle_close"], 3.578)
                self.assertEqual(candle["settle_close_time"], f"{date}T{hour}:30:00+03:00")
                self.assertEqual(candle["settle_close_time"], candle["settle_time"])
                self.assertIn(f"till={date}+{hour}%3A30%3A00", request.call_args.args[0].full_url)
                rows[1][2] = 0
                candle = fetch()
                self.assertEqual(candle["settle_close"], 3.581)
                self.assertEqual(candle["settle_close_time"], f"{date}T{hour}:28:00+03:00")
                rows[2][2] = 0
                self.assertIsNone(fetch())

    def test_bridge_settle_candle_fallback_and_history(self):
        db = make_db(sessions=5, ticker="NG", dte=10, futures_price=3.610)
        db.execute("ALTER TABLE daily_metrics ADD COLUMN settle_price REAL")
        db.execute("UPDATE daily_metrics SET settle_price = 3.571 WHERE date = ?", (LAST.isoformat(),))
        last = {"symbol": "NGZ6", "price": 3.582, "price_type": "last",
                "quote_date": TODAY.isoformat(), "quote_time": "07:01:00", "minstep": 0.001}
        with patch.object(umo, "fetch_moex_settle_candle", return_value=None) as candle_fetcher:
            fallback = umo.build_ng_bridge(db, TODAY, moex_fetcher=lambda _today: last,
                                           candle_fetcher=candle_fetcher)
            candle_fetcher.assert_called_once_with("NGZ6", LAST.isoformat())
            self.assertEqual(fallback["moex"]["price"], 3.582)
            self.assertEqual(fallback["moex"]["price_source"], "last")
            self.assertEqual(fallback["moex"]["price_time"], "2026-11-23T07:01:00+03:00")
            self.assertNotIn("settle_close", fallback["moex"])
            candle_fetcher.return_value = {
                "settle_close": 3.578, "settle_source": "settle_candle",
                "settle_close_time": "2026-11-20T22:30:00+03:00", "settle_symbol": "NGZ6",
            }
            bridge = umo.build_ng_bridge(db, TODAY, moex_fetcher=lambda _today: last,
                                         candle_fetcher=candle_fetcher)
            self.assertEqual(bridge["moex"]["price"], 3.582)
            self.assertEqual(bridge["moex"]["quote_time"], "07:01:00")
            self.assertEqual(bridge["moex"]["spread"], 0.011)
            self.assertEqual(bridge["moex"]["settle_close"], 3.578)
            self.assertEqual(bridge["moex"]["minstep"], 0.001)
            candle_fetcher.reset_mock()
            rollover = umo.build_ng_bridge(db, TODAY, moex_fetcher=lambda _today: {**last, "symbol": "NGF7"},
                                           candle_fetcher=candle_fetcher)
            self.assertEqual(rollover["moex"]["symbol"], "NGF7")
            self.assertNotIn("settle_symbol", rollover["moex"])
            self.assertEqual(rollover["moex"]["minstep"], 0.001)
            missing = umo.build_ng_bridge(db, TODAY, moex_fetcher=lambda _today: None,
                                          candle_fetcher=candle_fetcher)
            self.assertIsNone(missing["moex"])
            candle_fetcher.assert_not_called()
            candle_fetcher.return_value = None
            cached = umo.build_ng_bridge(db, TODAY, previous=bridge, moex_fetcher=lambda _today: None,
                                        candle_fetcher=candle_fetcher)
            self.assertTrue(cached["moex"]["cached"])
            self.assertEqual(cached["moex"]["price"], 3.582)
            self.assertEqual(cached["moex"]["settle_close"], 3.578)

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            path = folder / umo.NG_BASIS_HISTORY_NAME
            umo.write_ng_bridge({**fallback, "report_date": "2026-07-01"}, folder)
            umo.write_ng_bridge(fallback, folder)
            self.assertEqual(json.loads(path.read_text())[0]["source"], "last")
            original = path.read_text()
            later = {**fallback, "moex": {**fallback["moex"], "price": 3.590, "spread": 0.019,
                                          "price_time": "2026-11-23T08:01:00+03:00"}}
            umo.write_ng_bridge(later, folder)
            self.assertEqual(path.read_text(), original)
            umo.write_ng_bridge(bridge, folder)
            umo.write_ng_bridge(fallback, folder)
            revised_candle = {**bridge, "moex": {**bridge["moex"], "settle_close": 3.580}}
            umo.write_ng_bridge(revised_candle, folder)
            entries = json.loads(path.read_text())
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["date"], LAST.isoformat())
            self.assertEqual(entries[0]["source"], "settle_candle")
            self.assertEqual(entries[0]["basis"], 0.007)

    def test_bridge_preserves_best_settle_candle_for_same_report_and_pair(self):
        db = make_db(sessions=5, ticker="NG", dte=10, futures_price=3.571)
        db.execute("ALTER TABLE daily_metrics ADD COLUMN settle_price REAL")
        db.execute("UPDATE daily_metrics SET settle_price = futures_price")
        target = f"{LAST}T22:30:00+03:00"
        earlier = f"{LAST}T22:24:00+03:00"
        quote = {"symbol": "NGZ6", "price": 3.512, "price_type": "last"}
        candle = {"settle_symbol": "NGZ6", "settle_source": "settle_candle", "settle_close": 3.578,
                  "settle_time": target, "settle_close_time": earlier}

        def build(found=None, previous=None, history=(), moex=quote):
            return umo.build_ng_bridge(db, TODAY, previous=previous, history=history,
                                       moex_fetcher=lambda _: moex, candle_fetcher=lambda *_: found)

        first = build(candle)
        exact = build({**candle, "settle_close_time": target}, previous=first)
        self.assertEqual(build(previous=exact)["moex"], exact["moex"])
        different_day = {**exact, "report_date": "2026-11-19"}
        self.assertNotIn("settle_close", build(previous=different_day)["moex"])
        self.assertNotIn("settle_close", build(previous=exact, moex={**quote, "symbol": "NGF7"})["moex"])
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            umo.write_ng_bridge(first, folder)
            umo.write_ng_bridge(exact, folder)
            umo.write_ng_bridge(first, folder)
            history = umo.read_ng_basis_history(folder)
            self.assertEqual(history[0]["price_time"], target)
            restored = build(candle, history=history)
            self.assertEqual(restored["moex"], exact["moex"])
            self.assertEqual(restored["moex"]["price"], 3.512)

    def test_iss_extends_default_trust_with_verified_tls_and_no_redirects(self):
        expected = "d26d2d0231b7c39f92cc738512ba54103519e4405d68b5bd703e9788ca8ecf31"
        with patch.object(umo.urllib.request, "build_opener") as build_opener:
            umo.moex_iss_opener()
        https, redirect = build_opener.call_args.args
        context = https._context
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        certs = set(context.get_ca_certs(binary_form=True))
        self.assertTrue(set(ssl.create_default_context().get_ca_certs(binary_form=True)) <= certs)
        self.assertIn(expected, {hashlib.sha256(cert).hexdigest() for cert in certs})
        self.assertIsNone(redirect.redirect_request(None, None, 302, "", {}, "https://example.com/"))

    def test_iss_quote_labels_and_timestamp(self):
        url = "https://iss.moex.com/"
        payload = {
            "securities": {
                "columns": ["SECID", "LASTTRADEDATE", "ASSETCODE", "MINSTEP", "STEPPRICE"],
                "data": [["NGZ6", "2026-12-29", "NG", 0.001, 8.34458]],
            },
            "marketdata": {
                "columns": ["SECID", "LAST", "SETTLEPRICE", "OPENPOSITION", "TRADEDATE", "TIME", "UPDATETIME"],
                "data": [["NGZ6", 3.582, 3.6, 100, "2026-11-20", "16:20:31", "16:20:32"]],
            },
        }
        with patch.object(umo, "MOEX_NG_URL", url), patch.object(umo, "moex_iss_opener") as opener:
            request = opener.return_value.open
            response = request.return_value.__enter__.return_value
            response.read.return_value = json.dumps(payload).encode()
            last = umo.fetch_moex_ng(TODAY)
            self.assertEqual(last, {
                "symbol": "NGZ6", "price": 3.582, "price_type": "last",
                "quote_date": "2026-11-20", "quote_time": "16:20:31",
                "updated_time": "16:20:32", "last_trade_date": "2026-12-29",
                "minstep": 0.001, "stepprice": 8.34458,
            })
            payload["marketdata"]["data"][0][1] = None
            payload["securities"]["data"][0][4] = None
            response.read.return_value = json.dumps(payload).encode()
            settle = umo.fetch_moex_ng(TODAY)
            self.assertEqual(settle["price_type"], "settle_fallback")
            self.assertEqual(settle["price"], 3.6)
            self.assertIsNone(settle["quote_time"])
            self.assertEqual(settle["minstep"], 0.001)
            self.assertNotIn("stepprice", settle)

    def test_build_and_write_ng_bridge_with_moex_fallback(self):
        db = make_db(
            sessions=10,
            ticker="NG",
            dte=10,
            atm_iv=0.80,
            futures_price=3.571,
            flip_strike=3.774,
            flip_quality="ok",
        )
        db.execute("CREATE TABLE oi_history (symbol, date, option_type, strike, open_interest)")
        for opt_type, strike, oi in (
            ("Put", 3.5, 56673),
            ("P", 3.0, 52444),
            ("Put", 2.75, 45325),
            ("Call", 4.5, 38001),
            ("C", 4.0, 30314),
            ("Call", 6.0, 31367),
        ):
            db.execute("INSERT INTO oi_history VALUES (?,?,?,?,?)", ("NGF27", LAST.isoformat(), opt_type, strike, oi))

        tick = {"minstep": 0.001, "stepprice": 8.34458}
        bridge = umo.build_ng_bridge(
            db, TODAY, moex_fetcher=lambda _today: {"symbol": "NGZ6", "price": 3.582, **tick}
        )
        self.assertEqual(bridge["cme"]["symbol"], "NGF27")
        self.assertNotIn("atm_iv", bridge["cme"])
        self.assertEqual(bridge["cme"]["settle"], 3.571)
        self.assertEqual(bridge["cme"]["price_type"], "futures_fallback")
        self.assertEqual(bridge["cme"]["put_walls"], [[3.5, 56673], [3.0, 52444]])
        self.assertEqual(bridge["cme"]["call_walls"], [[4.0, 30314], [4.5, 38001]])
        self.assertEqual(bridge["cme"]["gamma_flip"], 3.774)
        self.assertAlmostEqual(bridge["cme"]["em_1s"], 0.473, places=3)
        self.assertEqual(bridge["moex"], {"symbol": "NGZ6", "price": 3.582, "spread": 0.011, **tick})

        # When MOEX ISS is unavailable, keep previous MOEX contract and recompute spread.
        kept = umo.build_ng_bridge(db, TODAY, previous=bridge, moex_fetcher=lambda _today: None)
        self.assertEqual(kept["moex"], {"symbol": "NGZ6", "price": 3.582, "spread": 0.011, "cached": True, **tick})

        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            umo.write_ng_bridge(bridge, folder)
            loaded = umo.read_ng_bridge(folder)
            self.assertEqual(loaded["layer"], "ng_bridge")
            self.assertEqual(loaded["cme"]["symbol"], "NGF27")
            self.assertEqual({key: loaded["moex"][key] for key in tick}, tick)

    def test_prefers_settle_price_over_futures_price(self):
        db = make_db(sessions=5, ticker="NG", dte=10, atm_iv=0.80, futures_price=3.610)
        db.execute("ALTER TABLE daily_metrics ADD COLUMN settle_price REAL")
        db.execute("UPDATE daily_metrics SET settle_price = 3.571 WHERE date = ?", (LAST.isoformat(),))
        bridge = umo.build_ng_bridge(db, TODAY, moex_fetcher=lambda _today: {"symbol": "NGZ6", "price": 3.582})
        self.assertEqual(bridge["cme"]["settle"], 3.571)
        self.assertEqual(bridge["cme"]["price_type"], "settle")
        self.assertEqual(bridge["moex"]["spread"], 0.011)

    def test_max_pain_comes_only_from_the_selected_daily_row(self):
        db = make_db(sessions=5, ticker="NG", dte=10, atm_iv=0.80, futures_price=3.571)
        self.assertIsNone(umo.build_ng_bridge(db, TODAY, moex_fetcher=None)["cme"]["max_pain"])
        db.execute("ALTER TABLE daily_metrics ADD COLUMN max_pain REAL")
        db.execute("UPDATE daily_metrics SET max_pain = 4.25 WHERE date <> ?", (LAST.isoformat(),))
        self.assertIsNone(umo.build_ng_bridge(db, TODAY, moex_fetcher=None)["cme"]["max_pain"])
        db.execute("UPDATE daily_metrics SET max_pain = 3.65 WHERE date = ?", (LAST.isoformat(),))
        self.assertEqual(umo.build_ng_bridge(db, TODAY, moex_fetcher=None)["cme"]["max_pain"], 3.65)

    def test_skips_held_morning_sessions(self):
        db = make_db(sessions=5, ticker="NG", dte=10, atm_iv=0.80, futures_price=3.571)
        db.execute("CREATE TABLE publications (family, channel, session_date, status)")
        db.execute(
            "INSERT INTO publications VALUES ('NG', 'morning', ?, 'held_stale_oi')",
            (LAST.isoformat(),),
        )
        bridge = umo.build_ng_bridge(db, TODAY, moex_fetcher=lambda _today: None)
        self.assertIsNotNone(bridge)
        self.assertLess(bridge["report_date"], LAST.isoformat())

    def test_removes_stale_ng_bridge_file(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            stale = folder / umo.NG_BRIDGE_NAME
            stale.write_text(json.dumps({"report_date": "2026-11-10"}), encoding="utf-8")
            umo.prune(TODAY, folder)
            self.assertFalse(stale.exists())

            stale.write_text(json.dumps({"report_date": LAST.isoformat()}), encoding="utf-8")
            umo.write_ng_bridge(None, folder)
            self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
