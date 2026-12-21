"""Public, read-only snapshot of the two NG futures used by the calculator."""

import datetime as dt
import http.client
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

SNAPSHOT_URL = "https://investrolog.pro/next/layers/ng_bridge.json"
FINAM_URL = "https://api.finam.ru/v1"
ORIGINS = {"https://investrolog.pro", "https://www.investrolog.pro"}
MONTH_CODES = "FGHJKMNQUVXZ"
TIMEOUT_SEC = 4
CACHE_SEC = 15
MAX_AGE_SEC = 60
MAX_FUTURE_SEC = 5
MAX_SKEW_SEC = 30
TOKEN_FALLBACK_SEC = 600


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_opener = urllib.request.build_opener(NoRedirect())
_lock = threading.Lock()
_cached = None
_token = None
_token_until = 0


def _json(url, body=None, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(),
                                     headers=headers)
    try:
        with _opener.open(request, timeout=TIMEOUT_SEC) as response:
            return json.load(response)
    except http.client.HTTPException:
        raise OSError("incomplete upstream response") from None


def _utc(value):
    if not isinstance(value, str):
        raise ValueError("timestamp")
    value = re.sub(r"(\.\d{6})\d+", r"\1", value)
    stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("timezone")
    return stamp.astimezone(dt.timezone.utc)


def _now():
    return dt.datetime.now(dt.timezone.utc)


def _access_token():
    global _token, _token_until
    if _token and time.monotonic() < _token_until:
        return _token
    secret = os.environ.get("FINAM_API_TOKEN")
    if not secret:
        raise ValueError("missing token")
    token = _json(f"{FINAM_URL}/sessions", {"secret": secret})["token"]
    if not isinstance(token, str) or not token:
        raise ValueError("invalid token")
    ttl = TOKEN_FALLBACK_SEC
    try:
        details = _json(f"{FINAM_URL}/sessions/details", {"token": token})
        if details.get("expires_at"):
            ttl = max(0, (_utc(details["expires_at"]) - _now()).total_seconds() - 5)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    _token, _token_until = token, time.monotonic() + ttl
    return token


def _pair(snapshot):
    year = dt.date.fromisoformat(snapshot["report_date"]).year
    cme, moex = snapshot["cme"]["symbol"], snapshot["moex"]["symbol"]
    c = re.fullmatch(r"NG([FGHJKMNQUVXZ])(\d{2})", cme)
    m = re.fullmatch(r"NG([FGHJKMNQUVXZ])(\d)", moex)
    if not c or not m:
        raise ValueError("invalid contracts")
    moex_year = year + (int(m[2]) - year % 10 + 11) % 10 - 1
    cme_year = year // 100 * 100 + int(c[2])
    if cme_year * 12 + MONTH_CODES.index(c[1]) != moex_year * 12 + MONTH_CODES.index(m[1]) + 1:
        raise ValueError("contract mismatch")
    return {"cme": f"{cme}@XNYM", "moex": f"{moex}@RTSX"}


def _price(quote, field):
    value = float((quote.get(field) or {}).get("value") or 0)
    return value if math.isfinite(value) and value > 0 else None


def _quote(symbol, token):
    quoted = urllib.parse.quote(symbol, safe="")
    try:
        payload = _json(f"{FINAM_URL}/instruments/{quoted}/quotes/latest", token=token)
        quote = payload["quote"]
        if quote.get("symbol", payload.get("symbol")) != symbol or payload.get("symbol", symbol) != symbol:
            return None, "symbol_mismatch"
        prices = {field: _price(quote, field) for field in ("last", "bid", "ask")}
        if prices["last"] is None:
            return None, "missing_quote"
        return {"symbol": symbol.split("@")[0], **prices, "quote_time": _utc(quote["timestamp"])}, None
    except urllib.error.HTTPError as error:
        return None, "auth" if error.code == 401 else "missing_quote"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None, "missing_quote"


def _collect():
    global _token
    try:
        symbols = _pair(_json(SNAPSHOT_URL))
    except (OSError, ValueError, TypeError, KeyError):
        return {}, "invalid_snapshot_pair"
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            def quotes(token):
                return dict(zip(symbols, pool.map(lambda symbol: _quote(symbol, token), symbols.values())))

            results = quotes(_access_token())
            if any(reason == "auth" for _, reason in results.values()):
                _token = None
                results = quotes(_access_token())
                if any(reason == "auth" for _, reason in results.values()):
                    _token = None
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {}, "finam_unavailable"
    legs = {leg: quote for leg, (quote, _) in results.items() if quote is not None}
    reasons = {reason for _, reason in results.values()}
    for reason in ("symbol_mismatch", "auth", "missing_quote"):
        if reason in reasons:
            return legs, "finam_unavailable" if reason == "auth" else reason
    return legs, None


def _live():
    global _cached
    with _lock:
        if _cached is None or time.monotonic() >= _cached[0]:
            legs, reason = _collect()
            _cached = time.monotonic() + CACHE_SEC, legs, reason
        _, legs, reason = _cached
    now = _now()
    body = {}
    ages = []
    for name, quote in legs.items():
        stamp = quote["quote_time"]
        age = (now - stamp).total_seconds()
        ages.append(age)
        body[name] = {**quote, "quote_time": stamp.isoformat().replace("+00:00", "Z"), "age_s": round(max(0, age), 3)}
    if reason:
        return {**body, "status": "unavailable", "reason": reason}
    skew = abs((legs["cme"]["quote_time"] - legs["moex"]["quote_time"]).total_seconds())
    body["skew_s"] = round(skew, 3)
    if any(age < -MAX_FUTURE_SEC or age > MAX_AGE_SEC for age in ages):
        return {**body, "status": "stale", "reason": "quote_age"}
    if skew > MAX_SKEW_SEC:
        return {**body, "status": "stale", "reason": "quote_skew"}
    spread = Decimal(str(legs["moex"]["last"])) - Decimal(str(legs["cme"]["last"]))
    return {**body, "status": "ok", "spread": float(spread)}


def handler(event, context):
    origin = next((value for key, value in (event.get("headers") or {}).items() if key.lower() == "origin"), "")
    headers = {"Content-Type": "application/json", "Cache-Control": "no-store", "Vary": "Origin"}
    if origin in ORIGINS or re.fullmatch(r"http://(?:localhost|127\.0\.0\.1)(?::\d{1,5})?", origin):
        headers.update({"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Methods": "GET, OPTIONS"})
    method = event.get("httpMethod", "GET")
    if method == "OPTIONS":
        return {"statusCode": 204, "headers": headers, "body": ""}
    if method != "GET":
        headers["Allow"] = "GET, OPTIONS"
        return {"statusCode": 405, "headers": headers,
                "body": json.dumps({"status": "unavailable", "reason": "method_not_allowed"})}
    return {"statusCode": 200, "headers": headers, "body": json.dumps(_live())}
