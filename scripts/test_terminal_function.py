import datetime as dt
import hashlib
import hmac
import io
import json
import os
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock

import subscribe_function as sub
import terminal_function as tf
from test_subscribe_function import FakeBucket

SHARED = "shared-secret"
SESSION = "session-secret"
NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)
ACTIVE = [{"product": "ditrade_terminal", "active": True, "expires_at": "2027-01-14T09:30:00Z"}]
ENDED = [{"product": "ditrade_terminal", "active": False, "expires_at": "2026-11-20T09:30:00Z"}]


def bot_token(user_id=42, now=NOW, nonce="0123456789abcdef", secret=SHARED, minutes=10):
    """A link token exactly as termbot's app/services/site.py signs it."""
    payload = f"login.{user_id}.{int((now + dt.timedelta(minutes=minutes)).timestamp())}.{nonce}"
    sign = hmac.new(secret.encode(), payload.encode("ascii"), hashlib.sha256).digest()
    return f"{payload}.{sub._b64(sign)}"


class Login(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.asked = []
        self.answer = ACTIVE

    def bot(self, user_id):
        self.asked.append(user_id)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    @staticmethod
    def claim(bucket, key, value):
        if bucket.get(key):
            return False
        bucket.put(key, value)
        return True

    def login(self, token, now=NOW, claim=None):
        return tf.login(token, now, self.bucket, self.bot, SHARED, SESSION, claim or self.claim)

    def test_two_visitors_at_the_same_moment(self):
        # Both passed the first look at the bucket; only one claim succeeds.
        token = bot_token()
        self.assertEqual(self.login(token, claim=lambda *a: False), {"result": "expired"})
        self.assertEqual(self.login(token)["result"], "ok")

    def test_subscriber_gets_session(self):
        got = self.login(bot_token())
        self.assertEqual(got["result"], "ok")
        self.assertEqual(got["access"], {"active": True, "expires_at": "2027-01-14T09:30:00Z"})
        self.assertEqual(self.asked, [42])
        self.assertEqual(tf.read_session(SESSION, got["session"], NOW), 42)

    def test_link_works_once(self):
        token = bot_token()
        self.assertEqual(self.login(token)["result"], "ok")
        self.assertEqual(self.login(token), {"result": "expired"})

    def test_link_expires(self):
        self.assertEqual(self.login(bot_token(), NOW + dt.timedelta(minutes=11)), {"result": "expired"})
        self.assertEqual(self.asked, [])

    def test_forged_link(self):
        for token in (bot_token(secret="other"), bot_token().replace("login.42.", "login.43."),
                      "", None, 42, "login.42", bot_token(nonce="../../subscribers"),
                      tf.make_session(SHARED, 42, NOW)):
            self.assertEqual(self.login(token), {"result": "expired"}, token)
        self.assertEqual((self.asked, self.bucket.puts), ([], 0))

    def test_no_subscription_still_signs_in(self):
        # The page then says the subscription has ended and points to the bot.
        self.answer = ENDED
        got = self.login(bot_token())
        self.assertEqual(got["access"], {"active": False, "expires_at": "2026-11-20T09:30:00Z"})
        self.answer = []
        got = self.login(bot_token(nonce="f" * 16))
        self.assertEqual(got["access"], {"active": False, "expires_at": None})

    def test_bot_down_does_not_spend_the_link(self):
        self.answer = OSError("timeout")
        token = bot_token()
        with self.assertRaises(OSError):
            self.login(token)
        self.answer = ACTIVE
        self.assertEqual(self.login(token)["result"], "ok")


class Session(unittest.TestCase):
    def test_subscription_is_asked_every_time(self):
        session = tf.make_session(SESSION, 42, NOW)
        answers = [ACTIVE, ENDED]
        got = [tf.resume(session, NOW, lambda user_id: answers.pop(0), SESSION) for _ in range(2)]
        self.assertEqual([item["access"]["active"] for item in got], [True, False])

    def test_lasts_thirty_days(self):
        session = tf.make_session(SESSION, 42, NOW)
        self.assertEqual(tf.read_session(SESSION, session, NOW + dt.timedelta(days=29)), 42)
        self.assertIsNone(tf.read_session(SESSION, session, NOW + dt.timedelta(days=31)))

    def test_forged(self):
        never = lambda user_id: self.fail("the bot must not be asked")
        for token in (tf.make_session("other", 42, NOW), bot_token(), "", None,
                      tf.make_session(SESSION, 42, NOW).replace("session.42.", "session.1.")):
            self.assertEqual(tf.resume(token, NOW, never, SESSION), {"result": "expired"})


class Access(unittest.TestCase):
    def test_other_products_do_not_open_the_site(self):
        self.assertEqual(tf.access([{"product": "course", "active": True, "expires_at": "2027-01-01T00:00:00Z"}]),
                         {"active": False, "expires_at": None})

    def test_latest_active_expiry(self):
        old = {"product": "ditrade_terminal", "active": False, "expires_at": "2028-01-01T00:00:00Z"}
        self.assertEqual(tf.access([old, *ACTIVE]), {"active": True, "expires_at": "2027-01-14T09:30:00Z"})


class Handler(unittest.TestCase):
    def call(self, action, body, method="POST"):
        event = {"httpMethod": method, "queryStringParameters": {"action": action},
                 "headers": {"Origin": "https://investrolog.pro"}, "body": body}
        answer = tf.handler(event, None)
        return answer["statusCode"], json.loads(answer["body"]), answer["headers"]

    def test_sign_in_over_http(self):
        """The whole request, with only the network replaced: the bucket
        refuses a second conditional write, the bot answers at its address."""
        stored, seen = {}, []

        def network(request, timeout=None):
            url, method = request.full_url, request.get_method()
            seen.append((method, url, dict(request.header_items())))
            if url == "https://bot.example/site/subscription":
                self.assertEqual(request.get_header("X-site-secret"), SHARED)
                self.assertEqual(json.loads(request.data), {"user_id": 42})
                return io.BytesIO(json.dumps({"user_id": 42, "subscriptions": ACTIVE}).encode())
            self.assertTrue(url.startswith(sub.STORAGE_URL + "/private/limits/logins/"))
            self.assertEqual(request.get_header("X-yacloud-subjecttoken"), "iam")
            if method == "GET" and url in stored:
                return io.BytesIO(stored[url])
            if method == "PUT" and request.get_header("If-none-match") == "*" and url not in stored:
                stored[url] = request.data
                return io.BytesIO(b"")
            raise urllib.error.HTTPError(url, 404 if method == "GET" else 412, "", {}, None)

        token = bot_token(now=dt.datetime.now(dt.timezone.utc))
        event = {"httpMethod": "POST", "queryStringParameters": {"action": "login"},
                 "headers": {"Origin": "https://investrolog.pro"}, "body": json.dumps({"token": token})}
        context = SimpleNamespace(token={"access_token": "iam"})
        settings = {"SITE_SHARED_SECRET": SHARED, "SESSION_SECRET": SESSION,
                    "BOT_API_URL": "https://bot.example/", "SUBSCRIBERS_BUCKET": "private"}
        with mock.patch.dict(os.environ, settings), mock.patch("urllib.request.urlopen", network):
            first = json.loads(tf.handler(event, context)["body"])
            self.assertEqual((first["result"], first["access"]["active"]), ("ok", True))
            self.assertEqual(json.loads(tf.handler(event, context)["body"])["result"], "expired")
            # Two visitors past the first look at the bucket: the write itself refuses the second.
            self.assertFalse(tf.claim(sub.Bucket("private", "iam"), next(iter(stored)).rsplit("/private/")[1], {}))
            # The released function is matrix-subscribe; it passes sign-in on.
            late = dict(event, body=json.dumps({"token": bot_token(nonce="f" * 16, now=dt.datetime.now(dt.timezone.utc))}))
            self.assertEqual(json.loads(sub.handler(late, context)["body"])["result"], "ok")
            again = dict(event, queryStringParameters={"action": "session"},
                         body=json.dumps({"session": first["session"]}))
            self.assertEqual(json.loads(sub.handler(again, context)["body"])["access"], first["access"])

    def test_unknown_and_invalid(self):
        self.assertEqual(self.call("login", "{}", method="GET")[0], 404)
        self.assertEqual(self.call("pay", "{}")[0], 404)
        self.assertEqual(self.call("login", "not json")[0], 400)
        self.assertEqual(self.call("login", "[]")[0], 400)

    def test_cors_for_the_site_only(self):
        self.assertEqual(self.call("x", "", method="OPTIONS")[2]["Access-Control-Allow-Origin"],
                         "https://investrolog.pro")


if __name__ == "__main__":
    unittest.main()
