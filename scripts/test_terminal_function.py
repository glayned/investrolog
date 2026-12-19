import datetime as dt
import hashlib
import hmac
import io
import json
import os
import pathlib
import time
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock

import subscribe_function as sub
import terminal_checkout as tc
import terminal_function as tf
from test_subscribe_function import FakeBucket

SHARED = "shared-secret"
SESSION = "session-secret"
NOW = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone.utc)
ACTIVE = [{"product": "site_terminal", "active": True, "expires_at": "2027-01-14T09:30:00Z"}]
ENDED = [{"product": "site_terminal", "active": False, "expires_at": "2026-11-20T09:30:00Z"}]


def bot_token(user_id=42, now=NOW, nonce="0123456789abcdef", secret=SHARED, minutes=10):
    """A link token exactly as termbot's app/services/site.py signs it."""
    payload = f"login.{user_id}.{int((now + dt.timedelta(minutes=minutes)).timestamp())}.{nonce}"
    sign = hmac.new(secret.encode(), payload.encode("ascii"), hashlib.sha256).digest()
    return f"{payload}.{sub._b64(sign)}"


def signed_in(bucket, user_id=42, now=NOW, ident="a" * 16):
    """A session as `login` gives it: signed and written to the subscriber's list."""
    tf.open_session(bucket, SESSION, user_id, now, ident)
    return tf.make_session(SESSION, user_id, now, ident)


def seal(request, address):
    return f"{request}:{address[::-1]}"


def unseal(request, sealed):
    name, _, address = sealed.partition(":")
    assert name == request
    return address[::-1]


class Checkout(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.payload = {"email": "TRADER@example.com", "tariff": "s1", "nonce": "0" * 32}
        self.ident = tf._address(SESSION, "trader@example.com")

    def start(self, now=NOW, **changes):
        return tc.start({**self.payload, **changes}, "192.0.2.1", "en", now, self.bucket,
                        "iam", SESSION)

    def test_feature_flag_and_unknown_status(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(tc.public("checkout-config", {}, "", "en", NOW,
                                       self.bucket, None)["enabled"])
            self.assertEqual(tc.public("checkout-start", self.payload, "", "en", NOW,
                                      self.bucket, None), {"result": "disabled"})
            self.assertEqual(tc.public("checkout-status", {"order": "bad"}, "", "en", NOW,
                                      self.bucket, None), {"result": "unknown"})
        self.assertEqual(self.bucket.objects, {})

    def test_guest_retry_uses_same_order_and_only_ciphertext_storage(self):
        with mock.patch.object(tc, "crypt", return_value="ciphertext") as crypt, \
                mock.patch.object(tc, "bot", return_value={"url": "https://pay.example"}) as bot:
            self.assertEqual(self.start(tariff="b1")["result"], "telegram")
            for _ in range(3):
                self.assertEqual(self.start(amount=1)["result"], "redirect")
            self.assertEqual(self.start()["result"], "limit")
        crypt.assert_called_once()
        self.assertEqual(bot.call_count, 3)
        for call in bot.call_args_list:
            self.assertEqual(call, bot.call_args_list[0])
        args = bot.call_args.args[0]
        self.assertEqual(set(args), {"order_id", "account", "tariff", "lang"})
        self.assertEqual(args["account"], 0)
        self.assertIn(tc.MAIL + args["order_id"] + ".json", self.bucket.objects)
        self.assertNotIn("trader@example.com", str(self.bucket.objects))
        self.assertIsNone(self.bucket.get(f"accounts/email/{self.ident}.json"))

    def test_signed_in_telegram_and_site_only_rules(self):
        with mock.patch.object(tc, "crypt") as crypt, \
                mock.patch.object(tc, "bot", return_value={"url": "https://pay.example"}) as bot:
            self.assertEqual(self.start(session="fake")["result"], "signin")
            self.assertEqual(self.start(tariff="b1", session=signed_in(self.bucket))["result"], "redirect")
            self.assertEqual(bot.call_args.args[0]["account"], 42)
            owner = signed_in(self.bucket, 1 << 52)
            self.assertEqual(self.start(tariff="m1", session=owner)["result"], "telegram")
            self.assertEqual(self.start(session=owner)["result"], "redirect")
        crypt.assert_not_called()

    def test_timer_retries_mail_without_browser_and_never_rebinds_paid_site_owner(self):
        now = dt.datetime.now(dt.timezone.utc)
        with mock.patch.object(tc, "crypt", return_value="ciphertext"), \
                mock.patch.object(tc, "bot", return_value={"url": "https://pay.example"}) as bot:
            self.start(now)
        order = bot.call_args.args[0]["order_id"]
        queue = tc.QUEUE + order + ".json"
        send = mock.Mock(side_effect=[OSError("mail failed"), None])
        owner, hints = None, []

        def backend(data, *, status):
            nonlocal owner
            if "claim" in data:
                if owner is None:
                    owner = data["claim"]
                self.assertEqual(data["claim"], owner)
                hints.append(data.get("hint"))
            return {"status": "paid" if owner else "verified"}

        context = SimpleNamespace(token={"access_token": "iam"})
        with mock.patch.object(tc, "crypt", return_value="trader@example.com"), \
                mock.patch.object(tc, "bot", side_effect=backend), \
                mock.patch.object(tc, "queue_page", return_value=[queue]), \
                mock.patch.object(sub, "Bucket", return_value=self.bucket), \
                mock.patch.object(sub, "send_letter", send), \
                mock.patch.dict(os.environ, {"SUBSCRIBERS_BUCKET": "test", "SESSION_SECRET": SESSION,
                                             "SITE_SHARED_SECRET": SHARED, "SITE_CHECKOUT_TIMER_ID": "test-timer"}):
            event = {"messages": [{"event_metadata": {"event_type": tc.TIMER_TYPE},
                                   "details": {"trigger_id": "test-timer"}}]}
            self.assertTrue(tc.timer_event(event))
            self.assertFalse(tc.timer_event({**event, "httpMethod": "POST"}))
            sub.handler(event, context)
            self.assertEqual(self.bucket.get(tc.ORDERS + order + ".json")["status"], "pending")
            tc.tick(context, now + dt.timedelta(minutes=3))
        self.assertTrue(tf.is_site_account(owner))
        # granted before the address is read; a known mask rides with the grant
        self.assertEqual(hints, [None, "t•••@example.com", "t•••@example.com"])
        self.assertEqual(self.bucket.get(tc.ORDERS + order + ".json"), {"status": "paid"})
        self.assertIsNone(self.bucket.get(tc.MAIL + order + ".json"))
        self.assertIn(f"/en/terminal/#login=login.{owner}.", send.call_args.args[4])
        self.assertEqual(send.call_args.args[3], "Payment received: access is open")
        self.assertIn("is paid for 30 days", send.call_args.args[4])
        self.assertEqual(send.call_count, 2)
        session = signed_in(self.bucket, owner)
        self.assertEqual(tf.email(session, "remove", None, "en", NOW, self.bucket, send, SESSION)["result"],
                         "protected")
        self.bucket.put(tf._pending(SESSION, self.ident, 42), {"account": 42})
        payload = f"bind.42.{int(NOW.timestamp() + 600)}.{self.ident}"
        self.assertEqual(tf.bind(f"{payload}.{tf._sign(SESSION, payload)}", signed_in(self.bucket), NOW,
                                 self.bucket, SESSION),
                         {"result": "protected"})

    def telegram_order(self, backend, bound=None):
        """A paid guest order for a Telegram product, processed by the timer."""
        now = dt.datetime.now(dt.timezone.utc)
        if bound:
            self.bucket.put(f"accounts/email/{self.ident}.json", {"account": bound})
        with mock.patch.object(tc, "crypt", return_value="ciphertext"), \
                mock.patch.dict(os.environ, {"SITE_CHECKOUT_TELEGRAM": "1"}), \
                mock.patch.object(tc, "bot", return_value={"url": "https://pay.example"}) as bot:
            self.assertEqual(self.start(now, tariff="b3")["result"], "redirect")
        order = bot.call_args.args[0]["order_id"]
        self.assertEqual(bot.call_args.args[0]["account"], 0)
        send = mock.Mock()
        with mock.patch.object(tc, "crypt", return_value="trader@example.com"), \
                mock.patch.object(tc, "bot", side_effect=backend) as bot:
            tc.finish(self.bucket, "iam", order, now, send, SESSION, SHARED)
        self.assertIsNone(self.bucket.get(tc.MAIL + order + ".json"))
        self.assertIsNone(self.bucket.get(tc.QUEUE + order + ".json"))
        return order, send, [call.args[0].get("claim") for call in bot.call_args_list]

    def test_guest_telegram_order_gets_a_bot_link_and_no_site_account(self):
        order, send, claims = self.telegram_order(lambda data, *, status: {"status": "verified"})
        self.assertEqual(claims, [None])
        self.assertEqual(self.bucket.get(tc.ORDERS + order + ".json"), {"status": "link"})
        self.assertEqual(send.call_args.args[0], "trader@example.com")
        self.assertIn(f"https://t.me/DiTradeApp?start=web_{order}", send.call_args.args[2])
        self.assertIsNone(self.bucket.get(f"accounts/email/{self.ident}.json"))
        self.assertEqual(tc.public("checkout-status", {"order": order}, "", "en", NOW, self.bucket, None),
                         {"result": "link"})

    def test_guest_telegram_order_extends_the_telegram_account_of_a_bound_address(self):
        order, send, claims = self.telegram_order(
            lambda data, *, status: {"status": "paid" if "claim" in data else "verified"}, bound=42)
        self.assertEqual(claims, [None, 42])
        self.assertEqual(self.bucket.get(tc.ORDERS + order + ".json"), {"status": "paid"})
        send.assert_not_called()

    def test_guest_telegram_order_falls_back_to_the_link(self):
        def refused(data, *, status):
            if "claim" in data:
                raise urllib.error.HTTPError("", 409, "conflict", None, None)
            return {"status": "verified"}

        for bound in (1 << 52, 42):  # a website-only account, an account the bot does not know
            with self.subTest(bound=bound):
                self.bucket = FakeBucket()
                order, send, claims = self.telegram_order(refused, bound=bound)
                self.assertEqual(claims, [None] if bound == 1 << 52 else [None, 42])
                self.assertEqual(self.bucket.get(tc.ORDERS + order + ".json"), {"status": "link"})
                send.assert_called_once()

    def test_guest_telegram_link_is_shown_while_the_letter_is_retried(self):
        now = dt.datetime.now(dt.timezone.utc)
        with mock.patch.object(tc, "crypt", return_value="ciphertext"), \
                mock.patch.dict(os.environ, {"SITE_CHECKOUT_TELEGRAM": "1"}), \
                mock.patch.object(tc, "bot", return_value={"url": "https://pay.example"}) as bot:
            self.start(now, tariff="m1")
        order = bot.call_args.args[0]["order_id"]
        path = tc.ORDERS + order + ".json"
        with mock.patch.object(tc, "crypt", return_value="trader@example.com"), \
                mock.patch.object(tc, "bot", return_value={"status": "verified"}):
            with self.assertRaises(OSError):
                tc.finish(self.bucket, "iam", order, now, mock.Mock(side_effect=OSError), SESSION, SHARED)
            self.assertEqual(self.bucket.get(path)["status"], "link")
            self.assertIsNotNone(self.bucket.get(tc.QUEUE + order + ".json"))
            send = mock.Mock()
            tc.finish(self.bucket, "iam", order, now + dt.timedelta(minutes=3), send, SESSION, SHARED)
            send.assert_called_once()
        self.assertEqual(self.bucket.get(path), {"status": "link"})
        self.assertIsNone(self.bucket.get(tc.QUEUE + order + ".json"))

    def test_guest_telegram_order_opened_in_the_bot_before_the_letter_sends_nothing(self):
        order, send, claims = self.telegram_order(lambda data, *, status: {"status": "paid"})
        self.assertEqual(claims, [None])
        self.assertEqual(self.bucket.get(tc.ORDERS + order + ".json"), {"status": "paid"})
        send.assert_not_called()

    def test_paid_allocation_reuses_existing_account_and_concurrent_winner(self):
        path = f"accounts/email/{self.ident}.json"
        self.bucket.put(path, {"account": 42})
        self.assertEqual(tc.owner_for_paid(self.bucket, SESSION, self.ident, NOW), 42)
        self.bucket.delete(path)
        replace = self.bucket.replace

        def collide(key, record, etag):
            if key == path:
                replace(key, {"account": 51}, etag)
                return False
            return replace(key, record, etag)

        with mock.patch.object(self.bucket, "replace", side_effect=collide):
            self.assertEqual(tc.owner_for_paid(self.bucket, SESSION, self.ident, NOW), 51)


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
        self.assertEqual(tf.read_session(SESSION, got["session"], NOW)[0], 42)
        self.assertEqual(tf.resume(got["session"], NOW, self.bucket, self.bot, SESSION)["result"], "ok")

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
                      tf.make_session(SHARED, 42, NOW, "a" * 16)):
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


class SlowBucket:
    """A bucket 20 ms away; counts the requests made during each address's sign-in."""

    def __init__(self, inner):
        self.inner, self.calls, self.current = inner, {}, None

    def __getattr__(self, name):
        method = getattr(self.inner, name)

        def slow(*args):
            self.calls[self.current] = self.calls.get(self.current, 0) + 1
            time.sleep(0.02)
            return method(*args)
        return slow


class Email(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.letters = []
        self.session = signed_in(self.bucket)

    def send(self, to, subject, plain, page):
        self.letters.append((to, plain))

    def link(self, name, letter=-1):
        return self.letters[letter][1].split(f"#{name}=")[1].split()[0]

    def set(self, address="Trader@Mail.RU", session=None, now=NOW, lang="ru"):
        return tf.email(session or self.session, "set", address, lang, now, self.bucket, self.send, SESSION)

    def signin(self, address="trader@mail.ru", source="10.0.0.1", now=NOW):
        """The form's request, then the timer's run over the queue."""
        answer = tf.signin(address, "ru", source, now, self.bucket, seal)
        for key in [key for key in self.bucket.objects if key.startswith(tf.SIGNIN_QUEUE)]:
            request = key.removeprefix(tf.SIGNIN_QUEUE).removesuffix(".json")
            tf.deliver_signin(request, now, self.bucket, unseal, self.send, SHARED, SESSION)
        return answer

    def bound(self):
        self.set()
        return tf.bind(self.link("bind"), self.session, NOW, self.bucket, SESSION)

    def test_address_is_linked_only_after_its_letter(self):
        self.assertEqual(self.set(), {"result": "ok", "email": None, "sent": True})
        self.assertEqual(self.signin(), {"result": "ok"})
        self.assertEqual(len(self.letters), 1)
        self.assertIn("https://investrolog.pro/terminal/#bind=", self.letters[0][1])
        self.assertEqual(self.bound(), {"result": "ok", "email": "t•••@mail.ru"})
        self.assertEqual(tf.resume(self.session, NOW, self.bucket, lambda _: ACTIVE, SESSION)["email"], "t•••@mail.ru")

    def test_admin_finds_the_account_by_its_address(self):
        self.assertEqual(tf.account("trader@mail.ru", self.bucket, SESSION), {"result": "unknown"})
        self.bound()
        found = tf.account(" Trader@Mail.RU ", self.bucket, SESSION)
        self.assertEqual(found["hint"], "t•••@mail.ru")
        self.assertEqual(tf.resume(self.session, NOW, self.bucket, lambda _: ACTIVE, SESSION)["email"], found["hint"])
        self.assertEqual(tf.account("other@mail.ru", self.bucket, SESSION), {"result": "unknown"})
        self.assertEqual(tf.account("not an address", self.bucket, SESSION), {"result": "unknown"})
        tf.email(self.session, "remove", None, "ru", NOW, self.bucket, self.send, SESSION)
        self.assertEqual(tf.account("trader@mail.ru", self.bucket, SESSION), {"result": "unknown"})

    def test_letter_signs_in_like_the_bot(self):
        self.bound()
        self.assertEqual(self.signin("TRADER@mail.ru"), {"result": "ok"})
        self.assertEqual(self.letters[-1][0], "trader@mail.ru")  # the mailbox that confirmed
        token = self.link("login")
        asked = []
        answer = tf.login(token, NOW, self.bucket, lambda user_id: asked.append(user_id) or ACTIVE,
                          SHARED, SESSION, Login.claim)
        self.assertEqual((answer["result"], asked, answer["email"]), ("ok", [42], "t•••@mail.ru"))
        self.assertEqual(tf.login(token, NOW, self.bucket, lambda _: ACTIVE, SHARED, SESSION, Login.claim),
                         {"result": "expired"})
        late = NOW + tf.MAIL_LOGIN_TTL + dt.timedelta(seconds=1)
        self.signin(now=late)
        self.assertEqual(tf.login(self.link("login"), late + tf.MAIL_LOGIN_TTL + dt.timedelta(seconds=1), self.bucket,
                                  lambda _: ACTIVE, SHARED, SESSION, Login.claim), {"result": "expired"})

    def test_form_does_not_tell_whose_addresses_are_here(self):
        self.bound()
        self.assertEqual(self.signin("stranger@mail.ru"), self.signin())
        self.assertEqual([to for to, _ in self.letters[1:]], ["trader@mail.ru"])
        self.assertEqual(self.signin("not an address"), {"result": "invalid"})

    def test_answer_takes_the_same_time_for_any_address(self):
        self.bound()
        slow = SlowBucket(self.bucket)
        times = {}
        for address in ("trader@mail.ru", "stranger@mail.ru") * 2:
            slow.current = address
            started = time.perf_counter()
            self.assertEqual(tf.signin(address, "ru", address, NOW, slow, seal), {"result": "ok"})
            times.setdefault(address, []).append(time.perf_counter() - started)
        self.assertLess(abs(min(times["trader@mail.ru"]) - min(times["stranger@mail.ru"])), 0.05)
        self.assertEqual(slow.calls["trader@mail.ru"], slow.calls["stranger@mail.ru"])
        self.assertFalse(any("trader@mail.ru" in value for value in self.bucket.objects.values()))
        queued = sorted(key for key in self.bucket.objects if key.startswith(tf.SIGNIN_QUEUE))
        self.assertEqual(len(queued), 4)
        for key in queued:
            tf.deliver_signin(key.removeprefix(tf.SIGNIN_QUEUE).removesuffix(".json"), NOW, self.bucket,
                              unseal, self.send, SHARED, SESSION)
        self.assertEqual([to for to, _ in self.letters[1:]], ["trader@mail.ru"])
        self.assertFalse(any(key.startswith(tf.SIGNIN_QUEUE) for key in self.bucket.objects))

    def test_queued_request_waits_out_a_failed_letter_and_then_expires(self):
        self.bound()
        tf.signin("trader@mail.ru", "en", "10.0.0.1", NOW, self.bucket, seal)
        key = next(key for key in self.bucket.objects if key.startswith(tf.SIGNIN_QUEUE))
        request = key.removeprefix(tf.SIGNIN_QUEUE).removesuffix(".json")
        for _ in range(tf.DAILY_PER_ADDRESS + 1):
            with self.assertRaises(OSError):
                tf.deliver_signin(request, NOW, self.bucket, unseal, mock.Mock(side_effect=OSError), SHARED, SESSION)
        self.assertIn(key, self.bucket.objects)
        ident = tf._address(SESSION, "trader@mail.ru")
        self.assertEqual(self.bucket.get(f"limits/{NOW:%Y-%m-%d}/signin-{ident}.json"), {"count": 0})
        self.assertEqual(self.bucket.get(f"limits/{NOW:%Y-%m-%d}/terminal-letters.json"), {"count": 1})
        later = NOW + dt.timedelta(minutes=1)
        tf.deliver_signin(request, later, self.bucket, unseal, self.send, SHARED, SESSION)
        self.assertIn("/en/terminal/#login=", self.letters[-1][1])
        self.assertNotIn(key, self.bucket.objects)
        tf.signin("trader@mail.ru", "ru", "10.0.0.1", NOW, self.bucket, seal)
        key = next(key for key in self.bucket.objects if key.startswith(tf.SIGNIN_QUEUE))
        tf.deliver_signin(key.removeprefix(tf.SIGNIN_QUEUE).removesuffix(".json"),
                          NOW + tf.SIGNIN_WAIT + dt.timedelta(minutes=12), self.bucket, unseal, self.send,
                          SHARED, SESSION)
        self.assertEqual(len(self.letters), 2)
        self.assertNotIn(key, self.bucket.objects)

    def test_timer_sends_queued_sign_in_letters(self):
        self.bound()
        tf.signin("trader@mail.ru", "ru", "10.0.0.1", NOW, self.bucket, seal)
        queued = [key for key in self.bucket.objects if key.startswith(tf.SIGNIN_QUEUE)]
        send = mock.Mock()

        def page(bucket, after, prefix=tc.QUEUE):
            return queued if prefix == tf.SIGNIN_QUEUE else []

        context = SimpleNamespace(token={"access_token": "iam"})
        with mock.patch.object(tc, "crypt", side_effect=lambda iam, name, sealed, decrypt: unseal(name, sealed)), \
                mock.patch.object(tc, "queue_page", side_effect=page), \
                mock.patch.object(sub, "Bucket", return_value=self.bucket), \
                mock.patch.object(sub, "send_letter", send), \
                mock.patch.dict(os.environ, {"SUBSCRIBERS_BUCKET": "test", "SESSION_SECRET": SESSION,
                                             "SITE_SHARED_SECRET": SHARED}):
            tc.tick(context, NOW + dt.timedelta(seconds=40))
        self.assertEqual(send.call_args.args[2], "trader@mail.ru")
        self.assertIn("/terminal/#login=login.42.", send.call_args.args[4])
        self.assertFalse(any(key.startswith(tf.SIGNIN_QUEUE) for key in self.bucket.objects))

    def test_letters_are_limited(self):
        self.bound()
        self.signin()
        self.signin(source="10.0.0.2")
        self.assertEqual(len(self.letters), 2)  # one per address in ten minutes
        for _ in range(sub.PER_SOURCE_HOURLY - 1):
            self.signin("stranger@mail.ru")
        self.assertEqual(self.signin("stranger@mail.ru"), {"result": "limit"})
        later = NOW + dt.timedelta(minutes=11)
        self.bucket.put(f"limits/{later:%Y-%m-%d}/terminal-letters.json", {"count": tf.DAILY_LETTERS})
        self.assertEqual(self.signin(source="10.0.0.3", now=later), {"result": "ok"})
        self.assertEqual(self.set("new@mail.ru", now=later), {"result": "limit"})
        self.assertEqual(len(self.letters), 2)

    def test_one_mailbox_cannot_use_up_the_day(self):
        self.bound()
        for number in range(tf.DAILY_PER_ADDRESS + 2):
            self.signin(source=f"10.0.{number}.1", now=NOW + dt.timedelta(minutes=11 * number))
        self.assertEqual(len(self.letters), 1 + tf.DAILY_PER_ADDRESS)

    def test_another_accounts_request_is_not_ours(self):
        other = signed_in(self.bucket, user_id=7)
        self.set(session=other)
        self.set()
        self.assertEqual(len(self.letters), 2)
        self.assertEqual(tf.bind(self.link("bind", 0), self.session, NOW, self.bucket, SESSION),
                         {"result": "elsewhere"})
        self.assertEqual(tf.bind(self.link("bind"), self.session, NOW, self.bucket, SESSION)["result"], "ok")
        self.assertIsNotNone(tf.linked(self.bucket, SESSION, 42))

    def test_strangers_letter_does_not_take_the_address(self):
        self.set()
        mine = self.link("bind")
        other = signed_in(self.bucket, user_id=7)
        self.assertEqual(self.set(session=other)["result"], "ok")
        theirs = self.link("bind")
        # The owner of the mailbox opens the stranger's letter: signed in to their own account, or not at all.
        self.assertEqual(tf.bind(theirs, self.session, NOW, self.bucket, SESSION), {"result": "elsewhere"})
        self.assertEqual(tf.bind(theirs, "", NOW, self.bucket, SESSION), {"result": "elsewhere"})
        self.assertIsNone(tf.linked(self.bucket, SESSION, 7))
        # Their own request still stands.
        self.assertEqual(tf.bind(mine, self.session, NOW, self.bucket, SESSION)["result"], "ok")
        self.assertEqual(tf.account("trader@mail.ru", self.bucket, SESSION)["account"], 42)

    def test_confirmation_needs_the_sign_in_of_that_account(self):
        self.set()
        token = self.link("bind")
        self.assertEqual(tf.bind(token, "", NOW, self.bucket, SESSION), {"result": "elsewhere"})
        tf.close_session(self.bucket, SESSION, self.session, NOW)
        self.assertEqual(tf.bind(token, self.session, NOW, self.bucket, SESSION), {"result": "elsewhere"})
        again = signed_in(self.bucket, ident="b" * 16)
        self.assertEqual(tf.bind(token, again, NOW, self.bucket, SESSION)["result"], "ok")

    def test_address_the_account_does_not_name_does_not_sign_in(self):
        self.bound()
        self.bucket.put(f"accounts/email/{tf._address(SESSION, 'left@mail.ru')}.json", {"account": 42})
        self.signin("left@mail.ru")
        self.assertEqual(len(self.letters), 1)

    def test_account_cannot_flood_strangers(self):
        for number in range(tf.DAILY_BINDS):
            self.assertEqual(self.set(f"a{number}@mail.ru")["result"], "ok")
        self.assertEqual(self.set("one-more@mail.ru"), {"result": "limit"})
        self.set("a0@mail.ru")
        self.assertEqual(len(self.letters), tf.DAILY_BINDS)

    def test_confirmation_link(self):
        self.set()
        token = self.link("bind")
        self.assertEqual(tf.bind(token[:-2] + "xx", self.session, NOW, self.bucket, SESSION), {"result": "expired"})
        self.assertEqual(tf.bind(token, self.session, NOW + tf.BIND_TTL + dt.timedelta(seconds=1), self.bucket,
                                 SESSION), {"result": "expired"})
        self.assertEqual(tf.bind(token, self.session, NOW, self.bucket, SESSION)["result"], "ok")
        # Opened again after the address was removed, it does not bring it back.
        tf.email(self.session, "remove", None, "ru", NOW, self.bucket, self.send, SESSION)
        self.assertEqual(tf.bind(token, self.session, NOW, self.bucket, SESSION), {"result": "expired"})
        self.signin()
        self.assertEqual(len(self.letters), 1)

    def test_one_address_per_account_and_one_account_per_address(self):
        self.bound()
        self.set("second@mail.ru")
        tf.bind(self.link("bind"), self.session, NOW, self.bucket, SESSION)
        self.signin()
        self.assertEqual(len(self.letters), 2)  # the first address no longer signs in
        # Another account confirms the same address: it moves there.
        other = signed_in(self.bucket, user_id=7)
        later = NOW + dt.timedelta(minutes=11)
        self.set("second@mail.ru", session=other, now=later)
        tf.bind(self.link("bind"), other, later, self.bucket, SESSION)
        self.assertIsNone(tf.linked(self.bucket, SESSION, 42))
        self.signin("second@mail.ru", now=later)
        self.assertEqual(tf.read_login(SHARED, self.link("login"), later)[0], 7)

    def test_owner_confirming_again_at_the_same_moment_keeps_signing_in(self):
        self.bound()
        self.set(session=self.session, now=NOW + dt.timedelta(minutes=11))
        again = self.link("bind")
        other = signed_in(self.bucket, user_id=7)
        self.set(session=other)
        theirs = self.link("bind")
        index = f"accounts/email/{tf._address(SESSION, 'trader@mail.ru')}.json"
        replace, raced = self.bucket.replace, []

        def interleaved(key, value, etag):
            done = replace(key, value, etag)
            # The other account has just taken the address; the owner's link lands before it finishes.
            if key == index and value.get("account") == 7 and not raced:
                raced.append(tf.bind(again, self.session, NOW, self.bucket, SESSION)["result"])
            return done

        self.bucket.replace = interleaved
        tf.bind(theirs, other, NOW, self.bucket, SESSION)
        self.assertEqual(raced, ["ok"])
        self.assertEqual(self.signin(now=NOW + dt.timedelta(minutes=11)), {"result": "ok"})
        self.assertEqual(tf.read_login(SHARED, self.link("login"), NOW)[0], 42)

    def test_needs_a_sign_in_and_stores_no_address(self):
        self.assertEqual(self.set(session="session.42.1.x.y"), {"result": "expired"})
        self.assertEqual(self.set("nope"), {"result": "invalid"})
        self.bound()
        self.assertFalse(any("trader" in key.lower() + value.lower() for key, value in self.bucket.objects.items()))
        self.assertFalse(any("42" in key for key in self.bucket.objects))

    def test_english_letter_leads_to_the_english_page(self):
        self.set(lang="en")
        self.assertIn("https://investrolog.pro/en/terminal/#bind=", self.letters[0][1])


class Session(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()

    def resume(self, session, now=NOW, bot=lambda user_id: ACTIVE):
        return tf.resume(session, now, self.bucket, bot, SESSION)

    def test_subscription_is_asked_every_time(self):
        session = signed_in(self.bucket)
        answers = [ACTIVE, ENDED]
        got = [self.resume(session, bot=lambda user_id: answers.pop(0)) for _ in range(2)]
        self.assertEqual([item["access"]["active"] for item in got], [True, False])

    def test_lasts_thirty_days(self):
        session = signed_in(self.bucket)
        self.assertEqual(self.resume(session, NOW + dt.timedelta(days=29))["result"], "ok")
        self.assertEqual(self.resume(session, NOW + dt.timedelta(days=31)), {"result": "expired"})

    def test_forged(self):
        never = lambda user_id: self.fail("the bot must not be asked")
        good = signed_in(self.bucket)
        for token in (tf.make_session("other", 42, NOW, "a" * 16), bot_token(), "", None,
                      good.replace("session.42.", "session.1."),
                      tf.make_session(SESSION, 42, NOW, "../../x"),
                      # A session from before sign-ins had ids.
                      "session.42.%d.%s" % (NOW.timestamp() + 60, tf._sign(SESSION, "session.42.%d" % (NOW.timestamp() + 60)))):
            self.assertEqual(self.resume(token, bot=never), {"result": "expired"}, token)

    def test_third_sign_in_closes_the_oldest(self):
        never = lambda user_id: self.fail("the bot must not be asked")
        phone, laptop = signed_in(self.bucket, ident="1" * 16), signed_in(self.bucket, ident="2" * 16)
        other = signed_in(self.bucket, user_id=7, ident="1" * 16)
        self.assertEqual([self.resume(item)["result"] for item in (phone, laptop)], ["ok", "ok"])
        friend = signed_in(self.bucket, ident="3" * 16)
        self.assertEqual(self.resume(phone, bot=never), {"result": "expired", "reason": "replaced"})
        self.assertEqual([self.resume(item)["result"] for item in (laptop, friend, other)], ["ok", "ok", "ok"])
        # The data is closed with the sign-in.
        got = tf.options(phone, "NG", NOW, self.bucket, never, SESSION)
        self.assertEqual(got, {"result": "expired", "reason": "replaced"})

    def test_expired_sign_ins_do_not_take_a_place(self):
        old = signed_in(self.bucket, now=NOW - dt.timedelta(days=31), ident="1" * 16)
        phone, laptop = signed_in(self.bucket, ident="2" * 16), signed_in(self.bucket, ident="3" * 16)
        self.assertEqual([self.resume(item)["result"] for item in (old, phone, laptop)], ["expired", "ok", "ok"])

    def test_sign_out_frees_the_place(self):
        phone, laptop = signed_in(self.bucket, ident="1" * 16), signed_in(self.bucket, ident="2" * 16)
        tf.close_session(self.bucket, SESSION, phone, NOW)
        self.assertEqual(self.resume(phone)["result"], "expired")
        third = signed_in(self.bucket, ident="3" * 16)
        self.assertEqual([self.resume(item)["result"] for item in (laptop, third)], ["ok", "ok"])
        puts = self.bucket.puts
        for token in ("forged", None, phone, tf.make_session(SESSION, 9, NOW, "1" * 16)):
            tf.close_session(self.bucket, SESSION, token, NOW)
        self.assertEqual(self.bucket.puts, puts)

    def test_telegram_id_is_not_an_object_name(self):
        signed_in(self.bucket, user_id=123456789)
        self.assertFalse([key for key in self.bucket.objects if "123456789" in key])


class Usage(unittest.TestCase):
    def setUp(self):
        self.bucket = FakeBucket()
        self.bucket.put("terminal/options/NG.json", {"ticker": "NG"})
        self.session = signed_in(self.bucket)

    def options(self, source="203.0.113.7", now=NOW, bot=lambda user_id: ACTIVE, session=None):
        return tf.options(session or self.session, "NG", now, self.bucket, bot, SESSION, source)

    def used(self, now=NOW):
        return self.bucket.get(f"usage/{now:%Y-%m-%d}/{tf._owner(SESSION, 42)}.json")

    def test_answers_with_data_are_counted(self):
        for source in ("203.0.113.7", "203.0.113.99", "198.51.100.1", "", "2001:db8:1:2::5", "2001:db8:1:9::7"):
            self.assertEqual(self.options(source)["data"], {"ticker": "NG"})
        used = self.used()
        # Two addresses of one network are one; the address itself is not kept.
        self.assertEqual((used["user_id"], used["count"], len(used["networks"])), (42, 6, 3))
        self.assertNotIn("203.0.113", json.dumps(used))

    def test_what_gives_no_data_is_not_counted(self):
        self.assertNotIn("data", self.options(bot=lambda user_id: ENDED))
        self.assertEqual(tf.options(self.session, "BT", NOW, self.bucket, lambda user_id: ACTIVE, SESSION)["result"], "unknown")
        self.assertEqual(self.options(session="forged")["result"], "expired")
        # A market whose page is not uploaded yet.
        got = tf.options(self.session, "CL", NOW, self.bucket, lambda user_id: ACTIVE, SESSION)
        self.assertEqual((got["result"], got["data"]), ("ok", None))
        self.assertIsNone(self.used())

    def test_limit_of_the_day(self):
        with mock.patch.object(tf, "DAILY_REQUESTS", 3):
            self.assertEqual([self.options()["result"] for _ in range(4)], ["ok", "ok", "ok", "limit"])
            got = self.options()
            self.assertEqual((got["access"]["active"], "data" in got), (True, False))
            self.assertEqual(self.used()["count"], 3)
            # Another subscriber and the next day are not held back.
            other = signed_in(self.bucket, user_id=7)
            self.assertEqual(self.options(session=other)["result"], "ok")
            self.assertEqual(self.options(now=NOW + dt.timedelta(days=1))["result"], "ok")
            # The sign-in itself still answers: the page says what happened.
            self.assertEqual(tf.resume(self.session, NOW, self.bucket, lambda user_id: ACTIVE, SESSION)["result"], "ok")

    def test_pages_name_the_limit_of_the_function(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        for page, text in (("terminal/options/index.html", "предел — %d в сутки"),
                           ("en/terminal/options/index.html", "the limit is %d a day")):
            self.assertIn(text % tf.DAILY_REQUESTS, (root / page).read_text(encoding="utf-8"))

    def test_networks_kept_are_bounded(self):
        for n in range(tf.NETWORKS_KEPT + 5):
            self.options(f"10.0.{n}.1")
        self.assertEqual(len(self.used()["networks"]), tf.NETWORKS_KEPT)


class Access(unittest.TestCase):
    def test_other_products_do_not_open_the_site(self):
        self.assertEqual(tf.access([{"product": "course", "active": True, "expires_at": "2027-01-01T00:00:00Z"}]),
                         {"active": False, "expires_at": None})

    def test_latest_active_expiry(self):
        old = {"product": "site_terminal", "active": False, "expires_at": "2028-01-01T00:00:00Z"}
        self.assertEqual(tf.access([old, *ACTIVE]), {"active": True, "expires_at": "2027-01-14T09:30:00Z"})

    def test_telegram_alone_does_not_open_the_site(self):
        telegram = {"product": "ditrade_terminal", "active": True, "expires_at": "2027-06-01T00:00:00Z"}
        self.assertEqual(tf.access([telegram]), {"active": False, "expires_at": None})
        # After a bundle the site has its own date, whatever the Telegram one is.
        self.assertEqual(tf.access([telegram, *ACTIVE]), {"active": True, "expires_at": "2027-01-14T09:30:00Z"})

    def test_pages_do_not_promise_the_site_to_telegram_subscribers(self):
        root = __import__("pathlib").Path(__file__).resolve().parent.parent
        for page, gone in (("terminal/index.html", "сохраняется"), ("en/terminal/index.html", "keep site access")):
            html = (root / page).read_text(encoding="utf-8")
            self.assertNotIn(gone, html, page)
            self.assertIn('class="tm-never"', html, page)

    def test_site_terminal_opens_the_site(self):
        site_only = [{"product": "site_terminal", "active": True, "expires_at": "2027-03-01T00:00:00Z"}]
        self.assertEqual(tf.access(site_only), {"active": True, "expires_at": "2027-03-01T00:00:00Z"})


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
            self.assertTrue(url.startswith((sub.STORAGE_URL + "/private/limits/logins/",
                                            sub.STORAGE_URL + "/private/sessions/",
                                            sub.STORAGE_URL + "/private/accounts/")), url)
            self.assertEqual(request.get_header("X-yacloud-subjecttoken"), "iam")
            if method == "GET" and url in stored:
                return io.BytesIO(stored[url])
            if method == "PUT" and (request.get_header("If-none-match") != "*" or url not in stored):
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
            link = next(url for url in stored if "/limits/logins/" in url)
            self.assertFalse(tf.claim(sub.Bucket("private", "iam"), link.rsplit("/private/")[1], {}))
            # The released function is matrix-subscribe; it passes sign-in on.
            late = dict(event, body=json.dumps({"token": bot_token(nonce="f" * 16, now=dt.datetime.now(dt.timezone.utc))}))
            self.assertEqual(json.loads(sub.handler(late, context)["body"])["result"], "ok")
            again = dict(event, queryStringParameters={"action": "session"},
                         body=json.dumps({"session": first["session"]}))
            self.assertEqual(json.loads(sub.handler(again, context)["body"])["access"], first["access"])
            # Signing out closes the sign-in for whoever holds a copy of it.
            out = dict(again, queryStringParameters={"action": "logout"})
            self.assertEqual(json.loads(sub.handler(out, context)["body"]), {"ok": True, "result": "ok"})
            self.assertEqual(json.loads(sub.handler(again, context)["body"])["result"], "expired")

    def test_options_over_http(self):
        """A subscriber's request through the released function: the sign-in is
        looked up, the bot is asked, the day is counted, then the page is read
        from the private bucket."""
        page = {"ticker": "NG", "days": []}
        ask, stored = [], {}

        def network(request, timeout=None):
            url, method = request.full_url, request.get_method()
            ask.append(url)
            if url == "https://bot.example/site/subscription":
                return io.BytesIO(json.dumps({"user_id": 42, "subscriptions": subscriptions}).encode())
            self.assertEqual(request.get_header("X-yacloud-subjecttoken"), "iam")
            if url == sub.STORAGE_URL + "/private/terminal/options/NG.json":
                return io.BytesIO(json.dumps(page).encode())
            self.assertTrue(url.startswith((sub.STORAGE_URL + "/private/sessions/",
                                            sub.STORAGE_URL + "/private/usage/")), url)
            if method == "PUT":
                stored[url] = request.data
                return io.BytesIO(b"")
            if url in stored:
                return io.BytesIO(stored[url])
            raise urllib.error.HTTPError(url, 404, "", {}, None)

        def call(payload):
            event = {"httpMethod": "POST", "queryStringParameters": {"action": "options"},
                     "headers": {"Origin": "https://investrolog.pro"}, "body": json.dumps(payload),
                     "requestContext": {"identity": {"sourceIp": "203.0.113.7"}}}
            answer = sub.handler(event, SimpleNamespace(token={"access_token": "iam"}))
            return answer["statusCode"], json.loads(answer["body"])

        settings = {"SITE_SHARED_SECRET": SHARED, "SESSION_SECRET": SESSION,
                    "BOT_API_URL": "https://bot.example/", "SUBSCRIBERS_BUCKET": "private"}
        with mock.patch.dict(os.environ, settings), mock.patch("urllib.request.urlopen", network):
            session = signed_in(sub.Bucket("private", "iam"), now=dt.datetime.now(dt.timezone.utc))
            del ask[:]
            subscriptions = ACTIVE
            status, body = call({"session": session, "market": "NG"})
            self.assertEqual((status, body["result"], body["data"]), (200, "ok", page))
            # The sign-in, the bot, the page, the counter read and written.
            self.assertEqual(len(ask), 5)
            used = json.loads(next(value for url, value in stored.items() if "/usage/" in url))
            self.assertEqual((used["count"], len(used["networks"])), (1, 1))
            subscriptions = ENDED
            status, body = call({"session": session, "market": "NG"})
            self.assertEqual((body["result"], body["access"]["active"]), ("ok", False))
            self.assertNotIn("data", body)
            del ask[:]
            for payload in ({"session": "session.42.9999999999.forged", "market": "NG"}, {"market": "NG"}):
                status, body = call(payload)
                self.assertEqual((body["result"], "data" in body), ("expired", False))
            # Neither the bot nor the bucket is asked for a visitor without a session.
            self.assertEqual(ask, [])
            for market in ("BT", "../subscribers/x", None, ["NG"]):
                status, body = call({"session": session, "market": market})
                self.assertEqual((body["result"], "data" in body), ("unknown", False))
            self.assertEqual(ask, [])

    def test_markets_are_the_ones_that_are_built(self):
        import build_terminal_options
        self.assertEqual(tf.OPTIONS_MARKETS, build_terminal_options.TICKERS)

    def test_overview_is_given_to_an_active_subscriber_only(self):
        import build_terminal_options
        self.assertEqual(tf.OPTIONS_OVERVIEW, build_terminal_options.OVERVIEW)

        bucket = FakeBucket()
        bucket.put("terminal/options/ALL.json", {"markets": []})
        session = signed_in(bucket)
        got = tf.options(session, "ALL", NOW, bucket, lambda user_id: ACTIVE, SESSION)
        self.assertEqual((got["result"], got["data"]), ("ok", {"markets": []}))
        got = tf.options(session, "ALL", NOW, bucket, lambda user_id: ENDED, SESSION)
        self.assertNotIn("data", got)
        self.assertNotIn("data", tf.options("forged", "ALL", NOW, bucket, lambda user_id: ACTIVE, SESSION))

    def test_options_before_the_first_upload(self):
        bucket = FakeBucket()
        got = tf.options(signed_in(bucket), "NG", NOW, bucket, lambda user_id: ACTIVE, SESSION)
        self.assertEqual((got["result"], got["data"]), ("ok", None))

    def test_unknown_and_invalid(self):
        self.assertEqual(self.call("login", "{}", method="GET")[0], 404)
        self.assertEqual(self.call("pay", "{}")[0], 404)
        self.assertEqual(self.call("login", "not json")[0], 400)
        self.assertEqual(self.call("login", "[]")[0], 400)

    def test_account_lookup_is_for_the_bot_only(self):
        env = {"SITE_SHARED_SECRET": SHARED, "SESSION_SECRET": SESSION, "SUBSCRIBERS_BUCKET": "test"}
        event = {"httpMethod": "POST", "queryStringParameters": {"action": "account"},
                 "headers": {"X-Site-Checkout-Secret": "wrong"}, "body": json.dumps({"email": "a@b.ru"})}
        with mock.patch.object(sub, "Bucket") as bucket:
            for secret in (None, "checkout"):
                with mock.patch.dict(os.environ, env):
                    os.environ.pop("SITE_CHECKOUT_SECRET", None)
                    if secret:
                        os.environ["SITE_CHECKOUT_SECRET"] = secret
                    self.assertEqual(tf.handler(event, None)["statusCode"], 403)
                    self.assertEqual(tf.handler({**event, "headers": {}}, None)["statusCode"], 403)
            bucket.assert_not_called()
            bucket.return_value = FakeBucket()
            event["headers"] = {"x-site-checkout-secret": "checkout"}
            with mock.patch.dict(os.environ, {**env, "SITE_CHECKOUT_SECRET": "checkout"}):
                answer = tf.handler(event, SimpleNamespace(token={"access_token": "iam"}))
            self.assertEqual(json.loads(answer["body"]), {"ok": True, "result": "unknown"})

    def test_cors_for_the_site_only(self):
        self.assertEqual(self.call("x", "", method="OPTIONS")[2]["Access-Control-Allow-Origin"],
                         "https://investrolog.pro")


class RenewalHint(unittest.TestCase):
    """The pages count the last days of a subscription and lead to the payment form."""

    ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent

    def read(self, path):
        return (self.ROOT / path).read_text(encoding="utf-8")

    def test_cabinet_offers_to_renew_before_and_after_the_end(self):
        for page in ("terminal/index.html", "en/terminal/index.html"):
            html = self.read(page)
            self.assertIn('id="web-checkout"', html, page)
            # One link beside the date, one button after the subscription ended.
            self.assertEqual(html.count('data-renew href="#web-checkout"'), 2, page)
            self.assertIn("<b data-left></b>", html, page)
            self.assertIn('class="tm-ended-web tm-was"', html, page)

    def test_options_page_leads_to_the_form_in_its_language(self):
        for page, home in (("terminal/options/index.html", "/terminal/"),
                           ("en/terminal/options/index.html", "/en/terminal/")):
            self.assertIn(f'id="od-left"><b></b> <a href="{home}#web-checkout">',
                          self.read(page), page)

    def test_a_link_to_another_account_asks_before_replacing_the_session(self):
        script = self.read("js/terminal.js")
        self.assertIn("owner(current) !== owner(match[1])) return confirmSwitch(", script)
        for page in ("terminal/index.html", "en/terminal/index.html"):
            html = self.read(page)
            for marker in ('class="tm-on-switch"', 'data-switch="go"', 'data-switch="stay"',
                           "<b data-switch-now></b>", "<b data-switch-new></b>", "<b data-checkout-account></b>"):
                self.assertIn(marker, html, page)

    def test_both_scripts_use_the_same_week(self):
        for script in ("js/terminal.js", "js/terminal-options.js"):
            self.assertIn("days <= 7", self.read(script), script)


if __name__ == "__main__":
    unittest.main()
