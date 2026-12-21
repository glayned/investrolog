import datetime as dt
import json
import pathlib
import unittest
from types import SimpleNamespace
from unittest import mock

import mcp_function as mcp
import subscribe_function as sub
import terminal_function as tf
from test_subscribe_function import FakeBucket
from test_terminal_function import ACTIVE, ENDED, SESSION, SHARED, signed_in

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOW = dt.datetime(2026, 12, 2, 19, 0, tzinfo=dt.timezone.utc)


class NgMoex(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "report_date": "2026-11-30",
            "cme": {"symbol": "NGF27", "settle": 3.571, "price_type": "settle", "dte": 20,
                    "call_walls": [[4.0, 30]], "put_walls": [[3.5, 56]], "gamma_flip": 3.774, "em_1s": 0.472},
            "moex": {"symbol": "NGZ6", "price": 3.512, "quote_date": "2026-12-02", "quote_time": "17:00:00",
                     "price_type": "last", "minstep": 0.001, "stepprice": 8.34458,
                     "settle_symbol": "NGZ6", "settle_source": "settle_candle", "settle_close": 3.578,
                     "settle_time": "2026-11-30T22:30:00+03:00", "settle_close_time": "2026-11-30T22:30:00+03:00"},
        }
        self.history = []

    def read(self, path):
        return json.dumps({mcp.NG_BRIDGE: self.snapshot, mcp.NG_HISTORY: self.history}[path])

    def run_tool(self, **args):
        return mcp.ng_moex(args, self.read, None, NOW)

    def test_snapshot_matches_calculator_and_omits_missing_max_pain(self):
        data = self.run_tool()
        self.assertTrue(data["pair"]["compatible"])
        self.assertEqual(data["conversion_spread_points"], -0.059)
        self.assertEqual(data["moex_quote"]["time"], "2026-12-02T17:00:00+03:00")
        self.assertEqual(data["cme_quote"]["time"], "2026-11-30T14:30:00-05:00")
        self.assertEqual({row["name"]: row["moex"] for row in data["levels"]},
                         {"Call wall": 3.941, "Put wall": 3.441, "Gamma flip": 3.715, "+1σ": 3.984, "−1σ": 3.04})
        self.assertEqual(data["nearest_walls"]["above"]["points"], 0.429)
        self.assertEqual(data["nearest_walls"]["below"],
                         {"name": "Put wall", "moex": 3.441, "points": 0.071, "ticks": 71, "rub_per_contract": 592.47})
        self.assertNotIn("basis_history", data)
        self.snapshot["cme"]["max_pain"] = 3.75
        self.assertIn({"name": "Max Pain", "cme": 3.75, "moex": 3.691}, self.run_tool()["levels"])

    def test_exact_wall(self):
        self.snapshot["cme"]["put_walls"][0][0] = 3.571
        self.assertEqual(self.run_tool()["nearest_walls"],
                         {"at": {"name": "Put wall", "moex": 3.512, "points": 0, "ticks": 0, "rub_per_contract": 0}})

    def test_unusable_moex_leaves_cme_levels_only(self):
        moex = self.snapshot["moex"]
        for changes, reason in (
            ({"cached": True}, "stale_moex_quote"),
            ({"quote_date": "2026-11-29"}, "stale_moex_quote"),
            ({"symbol": "NGF7"}, "incompatible_pair"),
            ({"price": None}, "missing_moex_price"),
        ):
            with self.subTest(reason=reason):
                self.snapshot["moex"] = {**moex, **changes}
                data = self.run_tool()
                self.assertEqual(data["conversion_unavailable_reason"], reason)
                self.assertIsNone(data["conversion_spread_points"])
                self.assertIsNone(data["nearest_walls"])
                self.assertTrue(data["levels"])
                self.assertTrue(all(row["moex"] is None for row in data["levels"]))
        self.snapshot["report_date"] = "2026-11-20"
        self.assertEqual(self.run_tool()["levels"], [])

    def test_settle_and_unaligned_reference_are_distinct(self):
        exact = self.run_tool()["settle_reference"]
        self.assertEqual((exact["kind"], exact["points"]), ("exact", 0.007))
        self.snapshot["moex"]["settle_close_time"] = "2026-11-30T22:28:00+03:00"
        self.assertEqual(self.run_tool()["settle_reference"]["kind"], "earlier_candle")
        del self.snapshot["moex"]["settle_source"]
        fallback = self.run_tool()["settle_reference"]
        self.assertEqual((fallback["kind"], fallback["points"]), ("unaligned", -0.059))

    def test_norm_requires_twenty_previous_exact_observations_from_same_pair(self):
        def row(offset, basis, **changes):
            day = dt.date(2026, 11, 30) - dt.timedelta(days=offset)
            stamp = f"{day}T22:30:00+03:00"
            return {"date": day.isoformat(), "cme": "NGF27", "moex": "NGZ6", "source": "settle_candle",
                    "basis": basis, "price_time": stamp, "settle_time": stamp} | changes

        self.history = [row(i, i / 1000) for i in range(1, 20)] + [
            row(0, 0.007), row(21, 2, source="last"), row(22, 2, moex="NGX6"),
            row(23, 2, price_time="2026-11-07T22:28:00+03:00"),
        ]
        self.assertEqual(self.run_tool()["settle_norm"],
                         {"observations": 19, "median_points": None, "delta_points": None})
        self.history.append(row(20, 0.020))
        self.assertEqual(self.run_tool()["settle_norm"],
                         {"observations": 20, "median_points": 0.0105, "delta_points": -0.0035})
        self.assertEqual([p["date"] for p in self.run_tool(history_days=2)["basis_history"]],
                         ["2026-11-29", "2026-11-30"])
        self.assertEqual(len(self.run_tool(history_days=120)["basis_history"]), 24)

    def test_history_days_bounds(self):
        data = self.run_tool(history_days=20.0)
        self.assertEqual(data, self.run_tool(history_days=20))
        self.assertEqual(data["basis_history"], [])
        for days in (-1, 121, True, "20", 1.5, 20.5, float("nan"), float("inf"), 121.0):
            with self.subTest(days=days), self.assertRaisesRegex(mcp.Refused, "history_days"):
                self.run_tool(history_days=days)


SNAPSHOT = {"schema": 1, "demo": False, "regime_source": "/vix.json",
            "layers": [{"id": name, "label": {"ru": name + "-ру", "en": name}, "votes": True, "source": f"/{name}.json"}
                       for name in ("a", "b", "c", "d")]
            + [{"id": "ctx", "label": "CTX", "votes": False, "source": "/ctx.json"},
               {"id": "pos", "label": "POS", "votes": False, "source": "/pos.json",
                "scale": {"ru": ["середина", "смещена", "экстремум"], "en": ["mid-range", "skewed", "extreme"]}}],
            "instruments": [{"id": "GC", "name": {"ru": "Золото", "en": "Gold"}}, {"id": "NG", "name": "Gas"}]}


def layer(name, cells, until="2026-12-05", field="signal"):
    return {"schema": 1, "layer": name, "report_date": "2026-12-02", "valid_until": until,
            "cells": {code: {field: value, "metric": "m", "note": {"ru": "почему", "en": "why"}}
                      for code, value in cells.items()}}


def site(**changed):
    files = {"/next/snapshot.json": SNAPSHOT,
             "/a.json": layer("a", {"GC": 1, "NG": -1}), "/b.json": layer("b", {"GC": 1, "NG": 0}),
             "/c.json": layer("c", {"GC": 1}), "/d.json": layer("d", {"GC": 1, "NG": 1}),
             "/ctx.json": layer("ctx", {"GC": 2}, field="level"),
             "/pos.json": layer("pos", {"GC": 0, "NG": 1}, field="level"),
             "/vix.json": {"schema": 1, "layer": "vix", "report_date": "2026-12-01", "regime": "neutral",
                           "curve": "contango", "vix_percentile": 59, "secret": 1},
             mcp.MOVES: {"cells": {"GC": {f"2026-11-{day:02d}": day / 10 for day in range(1, 29)}}},
             mcp.CALENDAR: {"schema": 1, "layer": "calendar", "report_date": "2026-12-02", "valid_until": "2026-12-10", "events": [
                 {"title": {"ru": "Было", "en": "Past"}, "asset": "NG", "at": "2026-12-02T15:30:00Z"},
                 {"title": {"ru": "Будет", "en": "Ahead"}, "asset": {"ru": "все", "en": "all"},
                  "at": "2026-12-04T13:30:00Z"}]},
             **changed}
    return lambda path: json.dumps(files[path]) if path in files else None


def archive_day(sides, consensus="bull"):
    return {"markets": {"GC": {
        "cells": {name: ({"signal": value} if name not in ("ctx", "pos") else {"level": value}) if value is not None else None
                  for name, value in sides.items()},
        "consensus": {"bull": 1, "bear": 0, "lead": 1, "total": 2, "dir": consensus, "aligned": False}}}}


DAY = {"d": "2026-12-01", "sym": "GCF27", "dte": 27, "px": 3600.0, "mp": 3800.0, "flip": 3700.123456, "gex": -5.0,
       "iv": 0.26, "iv2": 0.25, "hv": 0.34, "rr": -0.0356, "lo": 3300.0, "hi": 3900.0, "pc": 0.6, "coi": 10,
       "poi": 6, "cv": 3, "pv": 2, "pfc": 100.0, "pfp": 50.0, "nsh": 0.51, "nsym": "GCG27", "iv_pct": 94, "rr_pct": 9}
PAGE = {"ticker": "GC", "sym": "GCF27", "since": "2026-06-15",
        "days": [{**DAY, "d": f"2026-11-{day:02d}"} for day in range(1, 21)] + [DAY],
        "profile": {"2026-12-01": {"3500": [1, 9, 0, 0, -40], "3600": [5, 5, 0, 0, 3], "3800": [9, 1, 0, 0, 70]}},
        "marks": {"2026-12-01": {"px": 3600.0}},
        "term": {"2026-11-23": [["GCF27", 0.27], ["GCG27", 0.26]], "2026-12-01": [["GCF27", 0.26], ["GCG27", 0.25]]},
        "smile": {"2026-12-01": [[3255.0, 0.32], [3455.0, 0.28], [3805.0, 0.25], [3970.0, 0.253]]},
        "next": {"sym": "GCG27", "dte": 56, "share": 0.51,
                 "profile": {"2026-12-01": {"3400": [0, 5, 0, 0, -9], "3900": [5, 0, 0, 0, 8]}},
                 "marks": {"2026-12-01": {"px": 3600.0, "mp": 3900.0, "flip": 3690.5, "gex": -1.0, "lo": 3200.0,
                                          "hi": 4000.0}}}}
OVERVIEW = {"markets": [{**{name: DAY[name] for name in ("d", "sym", "dte", "px", "mp", "flip", "gex", "iv", "hv",
                                                         "rr", "lo", "hi", "iv_pct", "rr_pct")},
                         "t": "GC", "n": 114, "chg": -0.0104, "dcoi": 5, "dpoi": -2}]}


class Matrix(unittest.TestCase):
    def test_state_is_what_the_page_shows(self):
        state = mcp.market_state({}, site(), None, NOW)
        gold, gas = state["markets"]
        self.assertEqual(gold["consensus"], {"direction": "bull", "bull": 4, "bear": 0,
                                             "voting_layers_with_data": 4, "aligned": True})
        self.assertEqual(gold["layers"]["a"], {"side": "bull", "metric": "m"})
        self.assertEqual(gold["layers"]["ctx"], {"level": "extreme", "metric": "m"})
        # A layer with its own scale is told in its words, not in those of volatility.
        self.assertEqual((gold["layers"]["pos"]["level"], gas["layers"]["pos"]["level"]), ("mid-range", "skewed"))
        self.assertEqual(gold["name"], "Золото")
        # One bull, one bear, one flat and a layer without the market.
        self.assertEqual(gas["consensus"]["direction"], "flat")
        self.assertEqual(gas["consensus"]["voting_layers_with_data"], 3)
        self.assertIsNone(gas["layers"]["c"])
        self.assertEqual(state["vix_regime"], {"report_date": "2026-12-01", "regime": "neutral",
                                               "curve": "contango", "vix_percentile": 59})
        self.assertEqual(state["layer_info"][0]["name"], "a-ру")
        self.assertFalse(state["layer_info"][0]["stale"])

    def test_layer_past_its_date_is_stale_and_not_counted(self):
        state = mcp.market_state({"lang": "en"}, site(**{"/a.json": layer("a", {"GC": 1}, until="2026-12-01")}), None, NOW)
        self.assertTrue(state["layer_info"][0]["stale"])
        self.assertEqual(state["layer_info"][0]["name"], "a")
        self.assertIsNone(state["markets"][0]["layers"]["a"])
        self.assertEqual(state["markets"][0]["consensus"]["bull"], 3)
        self.assertFalse(state["markets"][0]["consensus"]["aligned"])

    def test_no_matrix_is_said_in_words(self):
        with self.assertRaises(mcp.Refused):
            mcp.market_state({}, lambda path: None, None, NOW)

    def test_market_has_notes_and_the_last_sessions_of_price(self):
        found = mcp.market({"market": "GC", "lang": "en"}, site(), None, NOW)
        self.assertEqual(found["layers"]["a"]["note"], "why")
        self.assertEqual(found["name"], "Gold")
        self.assertEqual(len(found["price_change_percent_by_day"]), mcp.SESSIONS)
        self.assertEqual(list(found["price_change_percent_by_day"])[-1], "2026-11-28")
        self.assertEqual(found["layer_info"][0]["id"], "a")
        self.assertNotIn("markets", found)
        with self.assertRaises(mcp.Refused):
            mcp.market({"market": "BT"}, site(), None, NOW)

    def test_week_is_the_last_days_and_their_changes(self):
        days = [f"2026-11-{day}" for day in range(20, 28)]
        files = {"/next/archive/index.json": {"days": days}, "/next/snapshot.json": SNAPSHOT}
        for place, name in enumerate(days):
            files[f"/next/archive/{name}.json"] = archive_day({"a": 1 if place < 6 else -1, "b": None, "ctx": 2, "pos": 1})
        read = lambda path: json.dumps(files[path]) if path in files else None
        week = mcp.week_dynamics({"market": "GC"}, read, None, NOW)
        self.assertEqual((week["first_day"], week["last_day"]), ("2026-11-22", "2026-11-27"))
        gold = week["markets"]["GC"]
        self.assertEqual(len(gold["days"]), mcp.WEEK_DAYS)
        self.assertEqual(gold["days"][0]["layers"], {"a": "bull", "b": None, "ctx": "extreme", "pos": "skewed"})
        self.assertEqual(gold["changes"], [{"date": "2026-11-26", "layer": "a", "was": "bull", "now": "bear"}])
        self.assertEqual(set(mcp.week_dynamics({}, read, None, NOW)["markets"]), set(tf.OPTIONS_MARKETS))

    def test_calendar_is_what_is_ahead(self):
        events = mcp.calendar({"lang": "en"}, site(), None, NOW)["events"]
        self.assertEqual(events, [{"at": "2026-12-04T13:30:00Z", "title": "Ahead", "concerns": "all"}])

    def test_no_calendar_is_not_an_empty_one(self):
        old = {"schema": 1, "layer": "calendar", "valid_until": "2026-12-01",
               "events": [{"title": "x", "asset": "NG", "at": "2026-12-04T13:30:00Z"}]}
        for read in (lambda path: None, site(**{mcp.CALENDAR: old})):
            with self.assertRaises(mcp.Refused):
                mcp.calendar({}, read, None, NOW)


class Options(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.bucket.put("terminal/options/GC.json", PAGE)
        self.bucket.put("terminal/options/ALL.json", OVERVIEW)

    def test_market_without_the_strikes(self):
        found = mcp.options_market({"market": "GC"}, None, self.bucket, NOW)
        last = found["last"]
        self.assertEqual((last["call_wall"], last["put_wall"]), (3800.0, 3500.0))
        self.assertEqual(last["gamma_regime"], "short gamma (price below the flip)")
        self.assertEqual(last["atm_iv_percent"], 26.0)
        self.assertEqual(last["risk_reversal_25d_points"], -3.56)
        self.assertEqual(last["price_vs_max_pain_percent"], -5.26)
        self.assertEqual(found["next_contract"]["call_wall"], 3900.0)
        self.assertEqual(found["iv_smile_percent"]["put_10_delta"], {"strike": 3255.0, "iv": 32.0})
        self.assertEqual(list(found["iv_curve_by_contract_percent"]), ["2026-11-23", "2026-12-01"])
        self.assertEqual(len(found["history"]), mcp.SESSIONS)
        text = json.dumps(found)
        self.assertNotIn("profile", text)
        # A strike of the ladder that is not a level.
        self.assertNotIn("3600.0\"", text.replace('"price": 3600.0', ""))

    def test_old_file_without_the_new_fields(self):
        page = {"ticker": "GC", "sym": "GCF27", "since": "2026-06-15", "profile": {}, "marks": {},
                "days": [{name: DAY[name] for name in ("d", "sym", "dte", "px", "mp", "flip", "gex", "iv", "rr")}]}
        self.bucket.put("terminal/options/GC.json", page)
        found = mcp.options_market({"market": "GC"}, None, self.bucket, NOW)
        self.assertIsNone(found["last"]["call_wall"])
        self.assertNotIn("next_contract", found)
        self.assertNotIn("iv_smile_percent", found)

    def test_overview(self):
        row = mcp.options_overview({}, None, self.bucket, NOW)["markets"][0]
        self.assertEqual((row["market"], row["iv_percentile"], row["price_change_percent"]), ("GC", 94, -1.04))
        self.assertNotIn("put_call_open_interest", row)

    def test_before_the_first_upload(self):
        with self.assertRaises(mcp.Refused):
            mcp.options_market({"market": "NG"}, None, self.bucket, NOW)


class Call(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.bucket.put("terminal/options/ALL.json", OVERVIEW)
        self.answer = ACTIVE

    def call(self, name, args=None, read=None):
        return mcp.call(name, args or {}, 42, "203.0.113.7", NOW, self.bucket, lambda user_id: self.answer,
                        SESSION, read or site())

    def used(self):
        return (self.bucket.get(f"usage/2026-12-02/agent-{tf._owner(SESSION, 42)}.json") or {}).get("count", 0)

    def test_data_is_json_text_and_is_counted(self):
        result = self.call("calendar")
        self.assertFalse(result["isError"])
        self.assertIn("events", json.loads(result["content"][0]["text"]))
        self.assertEqual(self.used(), 1)
        # The pages' count is another one.
        self.assertIsNone(self.bucket.get(f"usage/2026-12-02/{tf._owner(SESSION, 42)}.json"))

    def test_ended_subscription_gets_no_data(self):
        self.answer = ENDED
        result = self.call("options_overview")
        self.assertTrue(result["isError"])
        self.assertNotIn("GCF27", json.dumps(result))
        self.assertEqual(self.used(), 0)

    def test_what_cannot_be_answered_is_not_counted(self):
        for name, args in (("market", {"market": "BT"}), ("options_market", {"market": "NG"}), ("orders", {}),
                           ("calendar", "all")):
            self.assertTrue(self.call(name, args)["isError"], name)
        self.assertTrue(self.call("market_state", read=lambda path: None)["isError"])
        self.assertEqual(self.used(), 0)

    def test_limit_of_the_day(self):
        key = f"usage/2026-12-02/agent-{tf._owner(SESSION, 42)}.json"
        self.bucket.put(key, {"count": mcp.DAILY_CALLS - 1})
        self.assertFalse(self.call("calendar")["isError"])
        result = self.call("options_overview")
        self.assertTrue(result["isError"])
        self.assertNotIn("GCF27", json.dumps(result))
        self.assertIn(str(mcp.DAILY_CALLS), result["content"][0]["text"])


class Protocol(unittest.TestCase):
    def ask(self, method, params=None):
        return mcp.answer({"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                          lambda name, args: {"called": name, "with": args})

    def test_initialize(self):
        found = self.ask("initialize", {"protocolVersion": "2025-03-26"})["result"]
        self.assertEqual(found["protocolVersion"], "2025-03-26")
        self.assertEqual(found["capabilities"], {"tools": {}, "prompts": {}})
        self.assertIn("not a trading signal", found["instructions"])
        self.assertEqual(self.ask("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"],
                         mcp.PROTOCOLS[0])

    def test_tools_are_the_ones_that_run(self):
        tools = self.ask("tools/list")["result"]["tools"]
        self.assertEqual({tool["name"] for tool in tools}, set(mcp.RUN))
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertLessEqual(set(tool["inputSchema"]["required"]), set(tool["inputSchema"]["properties"]))
        self.assertEqual(self.ask("tools/call", {"name": "market", "arguments": {"market": "GC"}})["result"],
                         {"called": "market", "with": {"market": "GC"}})

    def test_prompt(self):
        self.assertEqual(self.ask("prompts/list")["result"]["prompts"][0]["name"], "market_briefing")
        text = self.ask("prompts/get", {"name": "market_briefing", "arguments": {"market": "KC"}})
        self.assertIn("options_market for KC", text["result"]["messages"][0]["content"]["text"])
        self.assertEqual(self.ask("prompts/get", {"name": "market_briefing", "arguments": {"market": "x"}})
                         ["error"]["code"], -32602)

    def test_other_methods(self):
        self.assertEqual(self.ask("ping"), {"result": {}})
        self.assertEqual(self.ask("resources/list")["error"]["code"], -32601)


class Handler(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.bucket.put("terminal/options/ALL.json", OVERVIEW)
        session = signed_in(self.bucket, now=NOW)
        self.key = tf.agent(session, "create", NOW, self.bucket, lambda user_id: ACTIVE, SESSION)["key"]
        env = {"SUBSCRIBERS_BUCKET": "bucket", "SITE_SHARED_SECRET": SHARED, "SESSION_SECRET": SESSION,
               "BOT_API_URL": "https://bot.example", "TOKEN_SECRET": "t"}
        for patch in (mock.patch.dict("os.environ", env), mock.patch.object(sub, "Bucket", lambda *a: self.bucket),
                      mock.patch.object(tf, "ask_bot", lambda *a: ACTIVE), mock.patch.object(mcp, "fetch", site())):
            patch.start()
            self.addCleanup(patch.stop)

    def post(self, message, key=None, header=True, http="POST"):
        key = self.key if key is None else key
        event = {"httpMethod": http, "queryStringParameters": {"action": "mcp"}, "body": json.dumps(message),
                 "headers": {"Authorization": "Bearer " + key} if header else {},
                 "requestContext": {"identity": {"sourceIp": "203.0.113.7"}}}
        if not header:
            event["queryStringParameters"]["key"] = key
        # The way the site's function is called: this one is behind its dispatcher.
        return sub.handler(event, SimpleNamespace(token={"access_token": "iam"}))

    def rpc(self, method, params=None, **how):
        return self.post({"jsonrpc": "2.0", "id": 7, "method": method, "params": params or {}}, **how)

    def test_a_session_of_an_agent(self):
        hello = self.rpc("initialize", {"protocolVersion": "2025-06-18"})
        self.assertEqual(hello["statusCode"], 200)
        self.assertEqual(json.loads(hello["body"])["id"], 7)
        self.assertEqual(self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})["statusCode"], 202)
        result = json.loads(self.rpc("tools/call", {"name": "options_overview"})["body"])["result"]
        self.assertEqual(json.loads(result["content"][0]["text"])["markets"][0]["contract"], "GCF27")
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        used = self.bucket.get(f"usage/{today}/agent-{tf._owner(SESSION, 42)}.json")
        self.assertEqual(used["count"], 1)

    def test_key_in_the_address(self):
        self.assertEqual(self.rpc("tools/list", header=False)["statusCode"], 200)

    def test_no_key_no_answer(self):
        other = tf.make_agent_key("other-secret", 42, "a" * 16)
        for key in ("", "nonsense", other, signed_in(self.bucket, now=NOW)):
            for method in ("initialize", "tools/list", "tools/call"):
                answer = self.rpc(method, {"name": "options_overview"}, key=key)
                self.assertEqual(answer["statusCode"], 401, (key, method))
                self.assertNotIn("GCF27", answer["body"])

    def test_new_key_and_revoking_stop_the_old_one(self):
        session = signed_in(self.bucket, now=NOW)
        old = self.key
        self.key = tf.agent(session, "create", NOW, self.bucket, lambda user_id: ACTIVE, SESSION)["key"]
        self.assertEqual(self.rpc("tools/list", key=old)["statusCode"], 401)
        self.assertEqual(self.rpc("tools/list")["statusCode"], 200)
        tf.agent(session, "revoke", NOW, self.bucket, lambda user_id: ACTIVE, SESSION)
        self.assertEqual(self.rpc("tools/list")["statusCode"], 401)

    def test_what_is_not_a_request(self):
        self.assertEqual(self.rpc("tools/list", http="GET")["statusCode"], 405)
        self.assertEqual(self.post([{"jsonrpc": "2.0", "id": 1, "method": "ping"}])["statusCode"], 400)
        self.assertEqual(self.post({"id": 1, "method": "ping"})["statusCode"], 400)

    def test_bot_down(self):
        with mock.patch.object(tf, "ask_bot", side_effect=OSError):
            answer = self.rpc("tools/call", {"name": "calendar"})
        self.assertEqual(answer["statusCode"], 502)
        self.assertEqual(json.loads(answer["body"])["id"], 7)


class AgentKey(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.session = signed_in(self.bucket, now=NOW)

    def agent(self, do=None, answer=ACTIVE, session=None):
        return tf.agent(session or self.session, do, NOW, self.bucket, lambda user_id: answer, SESSION)

    def test_shown_once(self):
        self.assertIsNone(self.agent()["agent"])
        made = self.agent("create")
        self.assertEqual(tf.read_agent_key(SESSION, made["key"])[0], 42)
        self.assertEqual(made["agent"], {"created": "2026-12-02T19:00:00Z"})
        seen = self.agent()
        self.assertNotIn("key", seen)
        self.assertEqual(seen["agent"], made["agent"])
        self.assertNotIn(made["key"], json.dumps(self.bucket.objects))
        self.assertNotIn("42", "".join(self.bucket.objects))

    def test_only_for_an_active_subscription_and_a_sign_in(self):
        ended = self.agent("create", ENDED)
        self.assertNotIn("key", ended)
        self.assertIsNone(ended["agent"])
        self.assertEqual(self.agent("create", session="nonsense"), {"result": "expired"})

    def test_revoke_works_after_the_subscription_ended(self):
        self.agent("create")
        self.assertIsNone(self.agent("revoke", ENDED)["agent"])

    def test_pages_name_the_limit_of_the_function(self):
        for page in ("terminal/index.html", "en/terminal/index.html"):
            self.assertIn(f" {mcp.DAILY_CALLS} ", (ROOT / page).read_text(encoding="utf-8"), page)

    def test_released_files(self):
        # What the function imports must be in the list of the README.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in ("mcp_function.py", "archive_matrix.py"):
            self.assertIn(name, readme)


if __name__ == "__main__":
    unittest.main()
