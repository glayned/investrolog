"""Let a Terminal subscriber into the private part of the site.

The site sells nothing: subscriptions are bought and kept in the Telegram bot
(glayned/termbot). The bot gives a subscriber a one-time link to /terminal/,
the page posts the token from the link here, and this Yandex Cloud Function
answers with a session and with what the subscription covers.

    POST ?action=login    {"token"}    -> session, access
    POST ?action=session  {"session"}  -> access
    POST ?action=options  {"session", "market"}  -> access, data

`options` gives a subscriber the options page of a market: the file that
`build_terminal_options.py` puts into `terminal/options/` of the bucket. The
site itself is public and static, so this is the only way to the numbers.

A login token is `login.<telegram id>.<expiry>.<nonce>.<signature>`, signed by
the bot with SITE_SHARED_SECRET and valid for ten minutes. Each nonce is let
in once: it is written to `limits/logins/` of the subscribers' bucket, whose
lifecycle rule deletes `limits/` after a day.

A session is `session.<telegram id>.<expiry>.<signature>`, signed with
SESSION_SECRET, kept by the page in localStorage for 30 days. It proves who
the visitor is, not that they have paid: the bot is asked about the
subscription on every request, so access ends when the subscription does.

It is released together with `subscribe_function.py` (it imports its bucket
client). Environment: SUBSCRIBERS_BUCKET, SITE_SHARED_SECRET, SESSION_SECRET,
BOT_API_URL (the bot's API Gateway, without a trailing slash).
"""

import base64
import datetime as dt
import hashlib
import hmac
import http.client
import json
import os
import re
import urllib.error
import urllib.request

import subscribe_function as sub

SESSION_TTL = dt.timedelta(days=30)
# Products of the bot that open the private part of the site. A separate
# "site only" subscription is added here when the bot starts selling one.
SITE_PRODUCTS = ("ditrade_terminal",)
# Markets with an options page; the same list as in build_terminal_options.py.
OPTIONS_MARKETS = ("NG", "CL", "GC", "SI", "CC", "KC")
# The overview of all of them is one more file next to their pages.
OPTIONS_OVERVIEW = "ALL"


def _sign(secret, payload):
    return sub._b64(hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest())


def _read(secret, token, purpose, fields, now):
    """The fields between purpose and signature of a valid token, else None."""
    parts = token.split(".") if isinstance(token, str) and len(token) < 300 else []
    if len(parts) != fields + 2 or parts[0] != purpose:
        return None
    if not hmac.compare_digest(_sign(secret, ".".join(parts[:-1])), parts[-1]):
        return None
    if not (parts[1].isascii() and parts[1].isdigit() and parts[2].isascii() and parts[2].isdigit()):
        return None
    if now.timestamp() > int(parts[2]):
        return None
    return parts[1:-1]


def read_login(secret, token, now):
    """(telegram id, nonce) from a link issued by the bot; None if forged or expired."""
    found = _read(secret, token, "login", 3, now)
    if not found or not re.fullmatch(r"[0-9a-f]{16}", found[2]):
        return None
    return int(found[0]), found[2]


def make_session(secret, user_id, now):
    payload = f"session.{user_id}.{int((now + SESSION_TTL).timestamp())}"
    return f"{payload}.{_sign(secret, payload)}"


def read_session(secret, token, now):
    found = _read(secret, token, "session", 2, now)
    return int(found[0]) if found else None


def access(subscriptions):
    """What the bot's list of subscriptions means for the site."""
    mine = [item for item in subscriptions if item.get("product") in SITE_PRODUCTS]
    active = [item["expires_at"] for item in mine if item.get("active") and item.get("expires_at")]
    if active:
        return {"active": True, "expires_at": max(active)}
    ended = [item["expires_at"] for item in mine if item.get("expires_at")]
    return {"active": False, "expires_at": max(ended) if ended else None}


def ask_bot(base_url, secret, user_id):
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/site/subscription", method="POST",
        data=json.dumps({"user_id": user_id}).encode("utf-8"),
        headers={"X-Site-Secret": secret, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=sub.TIMEOUT_SEC) as response:
        return json.loads(response.read())["subscriptions"]


def claim(bucket, key, value):
    """Create the object unless it exists: True for the one caller that made
    it. The check and the write are one request, so two visitors who open
    the same link at the same moment cannot both pass."""
    request = urllib.request.Request(
        bucket.base + key, method="PUT", data=json.dumps(value).encode("utf-8"),
        headers={**bucket.headers, "Content-Type": "application/json", "If-None-Match": "*"})
    try:
        with urllib.request.urlopen(request, timeout=sub.TIMEOUT_SEC):
            return True
    except urllib.error.HTTPError as error:
        if error.code in (409, 412):
            return False
        raise


def login(token, now, bucket, subscriptions, shared_secret, session_secret, claim=claim):
    """Exchange a link from the bot for a session. `subscriptions(user_id)`
    asks the bot. A link that is forged, expired or already used is "expired"."""
    found = read_login(shared_secret, token, now)
    if not found:
        return {"result": "expired"}
    user_id, nonce = found
    key = f"limits/logins/{nonce}.json"
    if bucket.get(key):
        return {"result": "expired"}
    # Asked before the nonce is spent: if the bot does not answer, the same
    # link works on a retry.
    granted = access(subscriptions(user_id))
    if not claim(bucket, key, {"used_at": sub._stamp(now)}):
        return {"result": "expired"}
    return {"result": "ok", "session": make_session(session_secret, user_id, now), "access": granted}


def resume(token, now, subscriptions, session_secret):
    user_id = read_session(session_secret, token, now)
    if user_id is None:
        return {"result": "expired"}
    return {"result": "ok", "access": access(subscriptions(user_id))}


def options(token, market, now, bucket, subscriptions, session_secret):
    """The options page of a market, or the overview of all, for a signed-in visitor whose
    subscription is active. `data` is None until the first upload."""
    if market not in OPTIONS_MARKETS and market != OPTIONS_OVERVIEW:
        return {"result": "unknown"}
    answer = resume(token, now, subscriptions, session_secret)
    if answer["result"] == "ok" and answer["access"]["active"]:
        answer["data"] = bucket.get(f"terminal/options/{market}.json")
    return answer


def handler(event, context):
    now = dt.datetime.now(dt.timezone.utc)
    method = event.get("httpMethod", "GET")
    action = (event.get("queryStringParameters") or {}).get("action", "")
    origin = sub._header(event, "origin")
    if method == "OPTIONS":
        return sub._answer(204, {}, origin)
    if method != "POST" or action not in ("login", "session", "options"):
        return sub._answer(404, {"ok": False, "error": "unknown"}, origin)
    try:
        raw = event.get("body") or ""
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError
    except ValueError:
        return sub._answer(400, {"ok": False, "error": "invalid"}, origin)

    shared_secret = os.environ["SITE_SHARED_SECRET"]
    session_secret = os.environ["SESSION_SECRET"]

    def subscriptions(user_id):
        return ask_bot(os.environ["BOT_API_URL"], shared_secret, user_id)

    try:
        if action == "login":
            bucket = sub.Bucket(os.environ["SUBSCRIBERS_BUCKET"], context.token["access_token"])
            answer = login(payload.get("token", ""), now, bucket, subscriptions, shared_secret, session_secret)
        elif action == "options":
            bucket = sub.Bucket(os.environ["SUBSCRIBERS_BUCKET"], context.token["access_token"])
            answer = options(payload.get("session", ""), payload.get("market"), now, bucket,
                             subscriptions, session_secret)
        else:
            answer = resume(payload.get("session", ""), now, subscriptions, session_secret)
    except (OSError, http.client.HTTPException, ValueError, KeyError) as error:
        # No Telegram id in the log: only the kind of failure.
        print(f"{action} failed: {type(error).__name__}")
        return sub._answer(502, {"ok": False, "error": "unavailable"}, origin)
    return sub._answer(200, {"ok": True, **answer}, origin)
