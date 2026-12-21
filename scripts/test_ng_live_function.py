import datetime as dt
import json
import unittest
import urllib.error
from unittest.mock import patch

import ng_live_function as live

NOW = dt.datetime(2026, 12, 21, 15, 7, tzinfo=dt.timezone.utc)
SITE = "https://investrolog.pro"


class NgLive(unittest.TestCase):
    def start_patch(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def setUp(self):
        self.snapshot = {"report_date": "2026-12-21", "cme": {"symbol": "NGF27"}, "moex": {"symbol": "NGZ6"}}
        self.cme = self.quote("NGF27@XNYM", "3.492", "2026-12-21T15:06:58.123456789Z")
        self.moex = self.quote("NGZ6@RTSX", "3.502", "2026-12-21T15:06:59.000Z")
        self.clock = 0
        self.lifetime = 900
        self.reject_first_token = False
        self.auth_calls = 0
        for name, value in (("_cached", None), ("_token", None), ("_token_until", 0)):
            self.start_patch(patch.object(live, name, value))
        self.start_patch(patch.object(live, "_now", side_effect=lambda: NOW + dt.timedelta(seconds=self.clock)))
        self.start_patch(patch.object(live.time, "monotonic", side_effect=lambda: self.clock))
        self.start_patch(patch.dict("os.environ", FINAM_API_TOKEN="test-secret"))
        self.http = self.start_patch(patch.object(live, "_json", side_effect=self.request))

    @staticmethod
    def quote(symbol, last, ts):
        return {"symbol": symbol, "quote": {"symbol": symbol, "timestamp": ts, "last": {"value": last},
                                            "bid": {"value": last}, "ask": {"value": last}}}

    def request(self, url, body=None, token=None):
        if url == live.SNAPSHOT_URL:
            return self.snapshot
        if url.endswith("/sessions"):
            self.assertEqual(body, {"secret": "test-secret"})
            self.auth_calls += 1
            return {"token": f"access-{self.auth_calls}"}
        if url.endswith("/sessions/details"):
            return {"expires_at": (live._now() + dt.timedelta(seconds=self.lifetime)).isoformat()}
        if self.reject_first_token and token == "access-1":
            raise urllib.error.HTTPError(url, 401, "upstream", {}, None)
        self.assertEqual(token, f"access-{self.auth_calls}")
        if url == live.FINAM_URL + "/instruments/NGF27%40XNYM/quotes/latest":
            return self.cme
        if url == live.FINAM_URL + "/instruments/NGZ6%40RTSX/quotes/latest":
            return self.moex
        self.fail(url)

    def answer(self, **extra):
        event = {"httpMethod": "GET", "headers": {"origin": SITE}, **extra}
        response = live.handler(event, None)
        self.assertEqual(response["statusCode"], 200)
        return json.loads(response["body"])

    def test_ok_cache_and_client_symbols_are_ignored(self):
        answer = self.answer(queryStringParameters={"cme": "GCZ26", "moex": "NGF7"})
        self.assertEqual(answer["status"], "ok")
        self.assertEqual(answer["spread"], 0.01)
        self.assertEqual(answer["skew_s"], 0.877)
        self.assertEqual(answer["cme"], {"symbol": "NGF27", "last": 3.492, "bid": 3.492, "ask": 3.492,
                                         "quote_time": "2026-12-21T15:06:58.123456Z", "age_s": 1.877})
        self.assertEqual(answer["moex"]["symbol"], "NGZ6")
        count = self.http.call_count
        self.clock = 14
        self.assertEqual(self.answer()["cme"]["age_s"], 15.877)
        self.assertEqual(self.http.call_count, count)
        self.clock = 15
        self.answer()
        self.assertEqual(self.http.call_count, count + 3)
        self.assertEqual(self.auth_calls, 1)

    def test_cached_leg_becomes_stale_and_spread_is_removed(self):
        self.cme["quote"]["timestamp"] = self.moex["quote"]["timestamp"] = "2026-12-21T15:06:01Z"
        self.assertEqual(self.answer()["status"], "ok")
        self.clock = 2
        answer = self.answer()
        self.assertEqual((answer["status"], answer["reason"]), ("stale", "quote_age"))
        self.assertNotIn("spread", answer)

    def test_quick_but_unsynchronized_quotes(self):
        self.cme["quote"]["timestamp"] = "2026-12-21T15:06:20Z"
        answer = self.answer()
        self.assertEqual((answer["status"], answer["reason"], answer["skew_s"]), ("stale", "quote_skew", 39))
        self.assertNotIn("spread", answer)

    def test_small_future_offset_is_accepted_with_zero_age(self):
        self.cme["quote"]["timestamp"] = "2026-12-21T15:07:00.300Z"
        answer = self.answer()
        self.assertEqual(answer["status"], "ok")
        self.assertEqual(answer["cme"]["age_s"], 0)
        self.assertEqual(answer["skew_s"], 1.3)

    def test_large_future_offset_is_stale(self):
        self.cme["quote"]["timestamp"] = "2026-12-21T15:07:10Z"
        answer = self.answer()
        self.assertEqual((answer["status"], answer["reason"]), ("stale", "quote_age"))
        self.assertNotIn("spread", answer)

    def test_missing_leg(self):
        self.moex = {}
        answer = self.answer()
        self.assertEqual((answer["status"], answer["reason"]), ("unavailable", "missing_quote"))
        self.assertIn("cme", answer)
        self.assertNotIn("spread", answer)

    def test_response_instrument_must_match_request(self):
        self.moex["quote"]["symbol"] = "NGF7@RTSX"
        answer = self.answer()
        self.assertEqual((answer["status"], answer["reason"]), ("unavailable", "symbol_mismatch"))
        self.assertNotIn("spread", answer)

    def test_snapshot_contracts_must_pair(self):
        self.snapshot["moex"]["symbol"] = "NGF7"
        self.assertEqual(self.answer(), {"status": "unavailable", "reason": "invalid_snapshot_pair"})
        self.http.assert_called_once_with(live.SNAPSHOT_URL)

    def test_token_refresh_on_expiry(self):
        self.lifetime = 20
        self.assertEqual(self.answer()["status"], "ok")
        self.clock = 16
        self.answer()
        self.assertEqual(self.auth_calls, 2)

    def test_unauthorized_quotes_trigger_one_refresh(self):
        self.reject_first_token = True
        self.assertEqual(self.answer()["status"], "ok")
        self.assertEqual(self.auth_calls, 2)

    def test_cors_preflight_and_method_constraint_do_not_fetch(self):
        for origin in (SITE, "https://www.investrolog.pro", "http://localhost:8000", "http://127.0.0.1:8000",
                       "https://investrolog.pro.example.com", "http://localhost.example.com", ""):
            response = live.handler({"httpMethod": "OPTIONS", "headers": {"Origin": origin}}, None)
            self.assertEqual(response["statusCode"], 204)
            self.assertEqual(response["headers"]["Vary"], "Origin")
            if origin in (SITE, "https://www.investrolog.pro", "http://localhost:8000", "http://127.0.0.1:8000"):
                self.assertEqual(response["headers"]["Access-Control-Allow-Origin"], origin)
                self.assertEqual(response["headers"]["Access-Control-Allow-Methods"], "GET, OPTIONS")
            else:
                self.assertNotIn("Access-Control-Allow-Origin", response["headers"])
        self.assertEqual(live.handler({"httpMethod": "POST"}, None)["statusCode"], 405)
        self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
