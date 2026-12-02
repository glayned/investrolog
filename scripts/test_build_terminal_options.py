#!/usr/bin/env python3
"""Offline tests for build_terminal_options.py: python3 scripts/test_build_terminal_options.py"""

import datetime as dt
import io
import json
import os
import sqlite3
import unittest
import urllib.error
from unittest import mock

import build_terminal_options as bto
import update_matrix_options as umo

COLUMNS = ("symbol", "date", "dte", "expiration_date", "atm_iv", "rr_25", "futures_price", "settle_price",
           "flip_strike", "flip_quality", "pc_oi_ratio", "max_pain", "net_gex", "expected_move",
           "em_lower", "em_upper", "total_calls_oi", "total_puts_oi")


def make_db(sessions=30, ticker="NG"):
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute(f"CREATE TABLE daily_metrics ({', '.join(COLUMNS)})")
    db.execute("CREATE TABLE futures_eod (symbol, date, close, volume)")
    db.execute("CREATE TABLE oi_history (symbol, date, strike, option_type, open_interest, volume, gamma_model)")
    start = dt.date(2026, 11, 1)
    for n in range(sessions):
        date = (start + dt.timedelta(days=n)).isoformat()
        # The front contract changes for the last ten sessions.
        symbol, dte = (f"{ticker}F27", 30 - n) if n < 20 else (f"{ticker}G27", 60 - n)
        row = {"symbol": symbol, "date": date, "dte": dte, "expiration_date": "2026-12-28",
               "atm_iv": 0.4 + n / 100, "rr_25": n / 1000, "futures_price": 4.0, "settle_price": 4.5 + n / 100,
               "flip_strike": 4.6, "flip_quality": "ok" if n % 2 else "unstable", "pc_oi_ratio": 1.2,
               "max_pain": 4.5, "net_gex": -1234567.891, "expected_move": 0.5, "em_lower": 4.0, "em_upper": 5.0,
               "total_calls_oi": 2000, "total_puts_oi": 2400}
        db.execute(f"INSERT INTO daily_metrics VALUES ({','.join('?' * len(COLUMNS))})", [row[c] for c in COLUMNS])
        if n == 5:  # the next contract before it became the front one
            db.execute(f"INSERT INTO daily_metrics VALUES ({','.join('?' * len(COLUMNS))})",
                       [dict(row, symbol=f"{ticker}G27", dte=55, settle_price=5.25, max_pain=5.0)[c] for c in COLUMNS])
        # A later contract of the same session and one in its expiry week are not the front.
        db.execute(f"INSERT INTO daily_metrics VALUES ({','.join('?' * len(COLUMNS))})",
                   [dict(row, symbol=f"{ticker}H27", dte=90)[c] for c in COLUMNS])
        db.execute(f"INSERT INTO daily_metrics VALUES ({','.join('?' * len(COLUMNS))})",
                   [dict(row, symbol=f"{ticker}Z26", dte=2)[c] for c in COLUMNS])
        for symbol in (f"{ticker}F27", f"{ticker}G27"):
            db.execute("INSERT INTO futures_eod VALUES (?,?,?,?)", (symbol, date, 4 + (n % 2) / 10, 1000))
            for strike, kind, oi in ((4.5, "Call", 100 + n), (4.5, "Put", 50), (4.75, "C", 10), (4.75, "P", None)):
                db.execute("INSERT INTO oi_history VALUES (?,?,?,?,?,?,?)", (symbol, date, strike, kind, oi, 7, 0.5))
        if n >= 27:  # the contract after the front one is collected for the last sessions only
            for strike, kind, oi, volume in ((5.0, "Call", 40, 3), (5.0, "Put", 70, 0), (5.25, "Call", 0, 0)):
                db.execute("INSERT INTO oi_history VALUES (?,?,?,?,?,?,?)",
                           (f"{ticker}H27", date, strike, kind, oi, volume, 0.25))
    return db


class Build(unittest.TestCase):
    def test_front_contract_by_session(self):
        page = bto.build(make_db(), "NG")
        self.assertEqual((page["ticker"], page["sym"], page["since"]), ("NG", "NGG27", "2026-11-01"))
        self.assertEqual(len(page["days"]), 30)
        self.assertEqual([day["sym"] for day in page["days"][18:22]], ["NGF27", "NGF27", "NGG27", "NGG27"])
        first, last = page["days"][0], page["days"][-1]
        self.assertEqual((first["px"], first["mp"], first["gex"], first["pc"]), (4.5, 4.5, -1234568, 1.2))
        self.assertEqual((first["coi"], first["poi"]), (2000, 2400))
        self.assertIsNone(first["flip"])  # unreliable flip
        self.assertEqual(last["flip"], 4.6)
        self.assertIsNone(first["hv"])  # fewer than 21 closes
        self.assertIsNotNone(last["hv"])
        self.assertEqual((last["iv_pct"], last["rr_pct"]), (100, 100))
        self.assertNotIn("iv_pct", first)

    def test_profile_of_the_current_contract(self):
        page = bto.build(make_db(), "NG")
        self.assertEqual(len(page["profile"]), 30)
        last = page["profile"]["2026-11-30"]
        self.assertEqual({key: strike[:4] for key, strike in last.items()}, {"4.5": [129, 50, 7, 7], "4.75": [10, 0, 7, 7]})

    def test_gamma_by_strike_adds_up_to_net_gex(self):
        db = make_db()
        # Net GEX of the Terminal: gamma times open interest, calls less puts, times price squared and 100.
        for symbol, date, price in db.execute("SELECT symbol, date, settle_price FROM daily_metrics").fetchall():
            raw = db.execute(
                "SELECT SUM(CASE WHEN option_type LIKE 'C%' THEN 1 ELSE -1 END * gamma_model * COALESCE(open_interest, 0)) "
                "FROM oi_history WHERE symbol = ? AND date = ?", (symbol, date)).fetchone()[0]
            db.execute("UPDATE daily_metrics SET net_gex = ? WHERE symbol = ? AND date = ?",
                       (raw * price * price * 100 if raw is not None else None, symbol, date))
        page = bto.build(db, "NG")
        for contract in (page, page["next"]):
            for date in set(contract["marks"]) & set(contract["profile"]):
                strikes = contract["profile"][date]
                self.assertAlmostEqual(sum(strike[4] for strike in strikes.values()), contract["marks"][date]["gex"] / 1000, delta=1)
        self.assertEqual(page["profile"]["2026-11-30"]["4.5"][4], round(0.5 * (129 - 50) * 4.79 ** 2 * 100 / 1000))
        self.assertEqual(page["next"]["profile"]["2026-11-30"]["5"][4], round(0.25 * (40 - 70) * 4.79 ** 2 * 100 / 1000))

    def test_next_contract(self):
        page = bto.build(make_db(), "NG")
        following = page["next"]
        self.assertEqual((following["sym"], following["dte"], following["share"]), ("NGH27", 90, 0.5))
        self.assertEqual(sorted(following["profile"]), ["2026-11-28", "2026-11-29", "2026-11-30"])
        # A strike with neither open interest nor volume is not sent.
        self.assertEqual({key: strike[:4] for key, strike in following["profile"]["2026-11-30"].items()}, {"5": [40, 70, 3, 0]})
        self.assertEqual(following["marks"]["2026-11-30"]["mp"], 4.5)
        self.assertEqual(page["days"][-1]["iv2"], page["days"][-1]["iv"])

    def test_next_iv_from_the_spread_when_the_second_contract_has_no_row(self):
        db = make_db()
        db.execute("ALTER TABLE daily_metrics ADD COLUMN iv_term_front")
        db.execute("ALTER TABLE daily_metrics ADD COLUMN iv_term_next")
        db.execute("UPDATE daily_metrics SET iv_term_front = atm_iv - 0.01, iv_term_next = atm_iv + 0.02")
        db.execute("DELETE FROM daily_metrics WHERE symbol IN ('NGH27', 'NGZ26') AND date IN ('2026-11-29', '2026-11-30')")
        db.execute("DELETE FROM daily_metrics WHERE symbol = 'NGH27' AND date = '2026-11-28'")
        days = {day["d"]: day for day in bto.build(db, "NG")["days"]}
        # The front contract is the nearest one: its row carries the spread to the next.
        self.assertAlmostEqual(days["2026-11-30"]["iv2"], days["2026-11-30"]["iv"] + 0.03)
        # A nearer contract in its expiry week: the spread on the row is not the front one's.
        self.assertIsNone(days["2026-11-28"]["iv2"])
        self.assertEqual(days["2026-11-27"]["iv2"], days["2026-11-27"]["iv"])
        # With a curve of the nearest contracts the next point after the front one is taken.
        db.execute("ALTER TABLE daily_metrics ADD COLUMN iv_term_curve")
        db.execute("UPDATE daily_metrics SET iv_term_curve = ? WHERE date = '2026-11-28'", (json.dumps({"points": [
            {"symbol": "NGZ26", "iv": 0.9}, {"symbol": "NGG27", "iv": 0.5}, {"symbol": "NGH27", "iv": 0.45}]}),))
        day = bto.build(db, "NG")["days"][27]
        self.assertAlmostEqual(day["iv2"], day["iv"] - 0.05)

    def test_curve_of_three_contracts_and_volume_of_the_session(self):
        db = make_db()
        self.assertNotIn("term", bto.build(db, "NG"))
        self.assertIsNone(bto.build(db, "NG")["days"][-1]["cv"])
        for column in ("iv_term_curve", "total_calls_vol", "total_puts_vol"):
            db.execute(f"ALTER TABLE daily_metrics ADD COLUMN {column}")
        db.execute("UPDATE daily_metrics SET total_calls_vol = 300, total_puts_vol = 450")
        curve = json.dumps({"points": [{"symbol": "NGZ26", "iv": 0.9}, {"symbol": "NGG27", "iv": 0.5},
                                       {"symbol": "NGH27", "iv": 0.45}, {"symbol": "NGJ27", "iv": 0.4},
                                       {"symbol": "NGK27", "iv": 0.3}]})
        db.execute("UPDATE daily_metrics SET iv_term_curve = ?", (curve,))
        # A curve that ends on the front contract, one without it and a broken one are left out.
        db.execute("UPDATE daily_metrics SET iv_term_curve = ? WHERE date = '2026-11-29'",
                   (json.dumps({"points": [{"symbol": "NGZ26", "iv": 0.9}, {"symbol": "NGG27", "iv": 0.5}]}),))
        db.execute("UPDATE daily_metrics SET iv_term_curve = ? WHERE date = '2026-11-28'",
                   (json.dumps({"points": [{"symbol": "NGZ26", "iv": 0.9}]}),))
        db.execute("UPDATE daily_metrics SET iv_term_curve = '{' WHERE date = '2026-11-27'")
        page = bto.build(db, "NG")
        # The front contract and the two after it, for the last sessions only.
        self.assertEqual(sorted(page["term"]), ["2026-11-25", "2026-11-26", "2026-11-30"])
        self.assertEqual(page["term"]["2026-11-30"], [["NGG27", 0.5], ["NGH27", 0.45], ["NGJ27", 0.4]])
        self.assertEqual((page["days"][-1]["cv"], page["days"][-1]["pv"]), (300, 450))

    def test_smile_of_the_front_contract(self):
        db = make_db()
        self.assertNotIn("smile", bto.build(db, "NG"))  # a base without the smoothed IV
        for column in ("iv_ladder", "delta_model"):
            db.execute(f"ALTER TABLE oi_history ADD COLUMN {column}")
        wings = (("Put", 3.5, 0.62, -0.08), ("Put", 3.75, 0.58, -0.12), ("Put", 4.0, 0.52, -0.27),
                 ("Call", 5.0, 0.55, 0.24), ("Call", 5.5, 0.6, 0.11), ("Call", 6.0, None, 0.1))
        for date in ("2026-11-29", "2026-11-30"):
            for kind, strike, iv, delta in wings:
                db.execute("INSERT INTO oi_history VALUES (?,?,?,?,?,?,?,?,?)",
                           ("NGG27", date, strike, kind, 10, 0, 0.5, iv, delta))
        # A session without a strike near the 10 delta call has no smile.
        db.execute("DELETE FROM oi_history WHERE date = '2026-11-29' AND strike = 5.5")
        page = bto.build(db, "NG")
        # Put 10 and 25 delta, call 25 and 10 delta: the nearest strike that has the IV.
        self.assertEqual(page["smile"], {"2026-11-30": [[3.75, 0.58], [4.0, 0.52], [5.0, 0.55], [5.5, 0.6]]})

    def test_premium_out_of_the_money_and_share_of_the_next_contract(self):
        db = make_db()
        last = bto.build(db, "NG")["days"][-1]
        # A base without option prices has no turnover; the two contracts hold the same interest.
        self.assertEqual((last["pfc"], last["pfp"], last["nsh"]), (None, None, 0.5))
        db.execute("ALTER TABLE oi_history ADD COLUMN premium")
        db.execute("UPDATE oi_history SET premium = 0.1")
        # The price is 4.79: a call far in the money outweighs the session and is left out.
        db.executemany("INSERT INTO oi_history VALUES ('NGG27', '2026-11-30', ?, ?, 10, ?, 0.5, ?)",
                       ((5.0, "Call", 3, 0.2), (2.0, "Call", 500, 2.8), (6.0, "Put", 500, 1.2), (5.5, "Call", 0, 0.05)))
        db.execute("UPDATE daily_metrics SET total_calls_oi = 6000 WHERE symbol = 'NGH27' AND date = '2026-11-30'")
        days = bto.build(db, "NG")["days"]
        # Dollars: volume x price x 10 000 MMBtu; the puts are the two strikes below the price.
        self.assertEqual((days[-1]["pfc"], days[-1]["pfp"]), (6000, 14000))
        self.assertEqual((days[-2]["pfc"], days[-2]["pfp"]), (0, 14000))
        self.assertAlmostEqual(days[-1]["nsh"], 8400 / 12800, places=4)
        self.assertEqual(days[-1]["nsym"], "NGH27")
        db.execute("UPDATE oi_history SET volume = 0 WHERE date = '2026-11-29'")
        self.assertEqual(bto.build(db, "NG")["days"][-2]["pfc"], None)

    def test_next_contract_without_strikes_is_left_out(self):
        db = make_db()
        db.execute("DELETE FROM oi_history WHERE symbol = 'NGH27'")
        self.assertNotIn("next", bto.build(db, "NG"))

    def test_session_held_by_the_terminal_is_left_out(self):
        db = make_db()
        db.execute("CREATE TABLE publications (family, option_style, session_date, channel, status)")
        db.executemany("INSERT INTO publications VALUES (?,?,?,?,?)", (
            ("NG", "monthly", "2026-11-30", "morning", "held_ice_oi"),  # open interest not confirmed yet
            ("NG", "monthly", "2026-11-29", "morning", "published"),
            ("NGG27", "monthly", "2026-11-28", "ice_oi", "held_ice_oi"),  # not the publication itself
            ("CL", "monthly", "2026-11-27", "morning", "held_stale"),  # another market
        ))
        page = bto.build(db, "NG")
        self.assertEqual(page["days"][-1]["d"], "2026-11-29")
        self.assertEqual(len(page["days"]), 29)
        self.assertEqual(max(page["profile"]), "2026-11-29")
        self.assertEqual(max(page["marks"]), "2026-11-29")
        self.assertIn("iv_pct", page["days"][-1])
        # Published later: the session is back.
        db.execute("UPDATE publications SET status = 'published' WHERE session_date = '2026-11-30'")
        self.assertEqual(bto.build(db, "NG")["days"][-1]["d"], "2026-11-30")

    def test_too_little_or_another_market(self):
        self.assertIsNone(bto.build(make_db(sessions=1), "NG"))
        self.assertIsNone(bto.build(make_db(), "CL"))


class Overview(unittest.TestCase):
    def test_row_is_the_last_session_of_the_market(self):
        page = bto.build(make_db(), "NG")
        last, before = page["days"][-1], page["days"][-2]
        (row,) = bto.overview([page])["markets"]
        self.assertEqual((row["t"], row["d"], row["sym"], row["n"]), ("NG", last["d"], last["sym"], len(page["days"])))
        for name in ("px", "mp", "flip", "gex", "iv", "hv", "rr", "lo", "hi", "iv_pct", "rr_pct", "dte"):
            self.assertEqual(row[name], last[name])
        self.assertEqual(before["sym"], last["sym"])
        self.assertEqual(row["dcoi"], last["coi"] - before["coi"])
        self.assertEqual(row["dpoi"], last["poi"] - before["poi"])
        self.assertAlmostEqual(row["chg"], last["px"] / before["px"] - 1, places=6)
        # Nothing by strike and no history: the file stays small.
        self.assertFalse({"days", "profile", "marks", "next"} & set(row))

    def test_sessions_of_two_contracts_are_not_compared(self):
        page = bto.build(make_db(), "NG")
        page["days"][-2] = dict(page["days"][-2], sym="NGF27")
        (row,) = bto.overview([page])["markets"]
        self.assertEqual((row["chg"], row["dcoi"], row["dpoi"]), (None, None, None))


class Publish(unittest.TestCase):
    KEYS = {"TERMINAL_S3_BUCKET": "private", "TERMINAL_S3_ACCESS_KEY_ID": "KEY",
            "TERMINAL_S3_SECRET_ACCESS_KEY": "SECRET"}

    def test_upload_goes_to_the_private_bucket(self):
        sent = []

        def network(request, timeout=None):
            sent.append(request)
            return io.BytesIO(b"")

        with mock.patch.dict(os.environ, self.KEYS), mock.patch("urllib.request.urlopen", network):
            self.assertTrue(umo.publish_private(make_db()))
        request, summary = sent
        self.assertEqual((request.get_method(), request.full_url),
                         ("PUT", "https://storage.yandexcloud.net/private/terminal/options/NG.json"))
        self.assertEqual((summary.get_method(), summary.full_url),
                         ("PUT", "https://storage.yandexcloud.net/private/terminal/options/ALL.json"))
        self.assertEqual([row["t"] for row in json.loads(summary.data)["markets"]], ["NG"])
        self.assertEqual(json.loads(request.data)["sym"], "NGG27")
        self.assertNotIn("SECRET", request.get_header("Authorization"))

    def test_marks_of_the_current_contract(self):
        marks = bto.build(make_db(), "NG")["marks"]
        self.assertEqual(len(marks), 11)
        # On a day before the roll the ladder is drawn against this contract, not the front one of that day.
        self.assertEqual(marks["2026-11-06"], {"px": 5.25, "mp": 5.0, "flip": 4.6, "gex": -1234568, "lo": 4.0, "hi": 5.0})

    def test_unset_secrets_of_a_workflow_are_empty(self):
        empty = dict.fromkeys(("TERMINAL_S3_BUCKET", "TERMINAL_S3_ACCESS_KEY_ID", "TERMINAL_S3_SECRET_ACCESS_KEY"), "")
        with mock.patch.dict(os.environ, empty, clear=True), mock.patch("urllib.request.urlopen") as network:
            self.assertTrue(umo.publish_private(make_db()))
        network.assert_not_called()

    def test_broken_private_build_does_not_stop_the_run(self):
        db = make_db()
        db.execute("DROP TABLE oi_history")
        with mock.patch.dict(os.environ, self.KEYS, clear=True), mock.patch("urllib.request.urlopen") as network:
            self.assertFalse(umo.publish_private(db))
        network.assert_not_called()

    def test_public_layers_are_written_when_the_private_build_fails(self):
        db = make_db()
        db.execute("DROP TABLE oi_history")
        source = dict.fromkeys(
            ("OPTIONS_DB_S3_BUCKET", "OPTIONS_DB_S3_ACCESS_KEY_ID", "OPTIONS_DB_S3_SECRET_ACCESS_KEY"), "x")
        with mock.patch.dict(os.environ, {**self.KEYS, **source}, clear=True), \
                mock.patch.multiple(umo, prune=mock.DEFAULT, download=mock.DEFAULT, read_moves=mock.DEFAULT,
                                    build_layers=mock.DEFAULT, build_moves=mock.DEFAULT,
                                    write_layers=mock.DEFAULT, write_moves=mock.DEFAULT) as parts, \
                mock.patch("sqlite3.connect", return_value=db), mock.patch("urllib.request.urlopen") as network:
            self.assertEqual(umo.main(), 1)
        parts["write_layers"].assert_called_once_with(parts["build_layers"].return_value)
        parts["write_moves"].assert_called_once_with(parts["build_moves"].return_value)
        network.assert_not_called()

    def test_without_keys_nothing_is_sent(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("urllib.request.urlopen") as network:
            self.assertTrue(umo.publish_private(make_db()))
        network.assert_not_called()

    def test_failed_upload_is_reported(self):
        def network(request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, None)

        with mock.patch.dict(os.environ, self.KEYS), mock.patch("urllib.request.urlopen", network):
            self.assertFalse(umo.publish_private(make_db()))

    def test_signed_get_is_unchanged(self):
        request = umo.signed_request("bucket", "options_history.db", "KEY", "SECRET",
                                     dt.datetime(2026, 11, 23, 4, 40, tzinfo=dt.timezone.utc))
        self.assertEqual((request.get_method(), request.data), ("GET", None))


if __name__ == "__main__":
    unittest.main()
