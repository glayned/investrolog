#!/usr/bin/env python3
"""Build the Options and Vol layers of the consensus matrix from the options database.

The database is private: it is downloaded with a read-only key, read, and
deleted. Only derived values reach next/layers/: a percentile, a side and
short wording. Strikes, gamma flip, max pain, expected-move bounds, open
interest, prices and contract codes never leave this script.

next/layers/moves.json is not a matrix column: it keeps the daily change of
each market in percent, the raw material for consensus statistics.

A market that cannot be computed is left out and renders as "no data".
A layer whose data is older than MAX_AGE_DAYS is removed, also when the
download fails, so a stale reading is never shown.
"""

import datetime as dt
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import ssl
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

LAYERS_DIR = Path(__file__).resolve().parents[1] / "next" / "layers"
S3_HOST = "storage.yandexcloud.net"
S3_REGION = "ru-central1"
DB_KEY = "options_history.db"
DB_MAX_BYTES = 2 * 1024 ** 3
SOURCES = {"options": "Settle", "vol": "Options Desk"}
TICKERS = ("NG", "CL", "GC", "SI", "CC", "KC")
# The reading is a previous-close one: after a weekend with a holiday it is up to 5 days old.
MAX_AGE_DAYS = 5
MIN_HISTORY = 60  # sessions needed before a percentile means anything
# The expiry week distorts ATM IV and skew, so the front contract needs this many days left.
MIN_DTE = 5
SKEW_UP_MIN = 75  # risk-reversal percentile from which the Options cell votes up
SKEW_DOWN_MAX = 25
VOL_ELEVATED_MIN = 50  # IV percentile: level 1 from here, level 2 from VOL_STRESS_MIN
VOL_STRESS_MIN = 80
HV_DAYS = 20
TERM_GAP = 0.01  # front IV above the next contract by a volatility point reads as backwardation
NOTE_MAX = 240  # same limit as next/matrix.js
MOVES_NAME = "moves.json"
NG_BRIDGE_NAME = "ng_bridge.json"
NG_BASIS_HISTORY_NAME = "ng_basis_history.json"
NG_BASIS_HISTORY_DAYS = 120
MONTH_CODES = "FGHJKMNQUVXZ"
MOEX_TZ = ZoneInfo("Europe/Moscow")
NYMEX_TZ = ZoneInfo("America/New_York")
MOEX_ISS_ROOT_CA = Path(__file__).with_name("moex_iss_root_ca.pem")
MOEX_NG_URL = (
    "https://iss.moex.com/iss/engines/futures/markets/forts/boards/RFUD/securities.json"
    "?iss.meta=off&iss.only=securities,marketdata"
    "&securities.columns=SECID,LASTTRADEDATE,ASSETCODE,MINSTEP,STEPPRICE"
    "&marketdata.columns=SECID,LAST,SETTLEPRICE,OPENPOSITION,TRADEDATE,TIME,UPDATETIME"
)


def sign(key, message):
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def signed_request(bucket, key, access_key, secret_key, now, body=None):
    """A SigV4-signed request for one object of a private bucket: a GET, or a PUT of `body`."""
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    path = "/" + urllib.parse.quote(f"{bucket}/{key}")
    digest = hashlib.sha256(body or b"").hexdigest()
    headers = f"host:{S3_HOST}\nx-amz-content-sha256:{digest}\nx-amz-date:{stamp}\n"
    signed = "host;x-amz-content-sha256;x-amz-date"
    canonical = f"{'GET' if body is None else 'PUT'}\n{path}\n\n{headers}\n{signed}\n{digest}"
    scope = f"{day}/{S3_REGION}/s3/aws4_request"
    to_sign = f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
    signing_key = b"AWS4" + secret_key.encode("utf-8")
    for part in (day, S3_REGION, "s3", "aws4_request"):
        signing_key = sign(signing_key, part)
    signature = hmac.new(signing_key, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return urllib.request.Request(f"https://{S3_HOST}{path}", data=body, method="GET" if body is None else "PUT", headers={
        "x-amz-date": stamp,
        "x-amz-content-sha256": digest,
        "Authorization": (f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
                          f"SignedHeaders={signed}, Signature={signature}"),
    })


def download(request, target):
    with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as out:
        total = 0
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > DB_MAX_BYTES:
                raise ValueError("database is too large")
            out.write(chunk)


def percentile(values, current):
    """Share of the history at or below the current value, 0..100."""
    return round(100 * sum(v <= current for v in values) / len(values))


def front_series(db, ticker):
    """One row per session: the nearest contract with at least MIN_DTE days left."""
    rows = db.execute(
        "SELECT date, symbol, dte, atm_iv, rr_25, futures_price, flip_strike, flip_quality, pc_oi_ratio "
        "FROM daily_metrics WHERE substr(symbol, 1, length(symbol) - 3) = ? "
        "AND dte >= ? AND atm_iv > 0 ORDER BY date, dte", (ticker, MIN_DTE)).fetchall()
    by_date = {}
    for row in rows:
        by_date.setdefault(row["date"], []).append(row)
    return [(rows[0], rows[1] if len(rows) > 1 else None) for rows in by_date.values()]


def realised_vol(db, symbol, date):
    """Annualised volatility of the last HV_DAYS daily log returns, or None."""
    closes = [row[0] for row in db.execute(
        "SELECT close FROM futures_eod WHERE symbol = ? AND date <= ? AND close > 0 "
        "ORDER BY date DESC LIMIT ?", (symbol, date, HV_DAYS + 1))]
    if len(closes) < HV_DAYS + 1:
        return None
    returns = [math.log(a / b) for a, b in zip(closes, closes[1:])]
    mean = sum(returns) / len(returns)
    variance = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    return math.sqrt(variance * 252)


def fit(parts):
    """Join note sentences per language, dropping trailing ones that do not fit."""
    note = {}
    for lang in ("ru", "en"):
        sentences = [p[lang] for p in parts]
        while len(" ".join(sentences)) > NOTE_MAX:
            sentences.pop()
        note[lang] = " ".join(sentences)
    return note


def options_cell(series):
    front = series[-1][0]
    skews = [row["rr_25"] for row, _ in series if row["rr_25"] is not None]
    if front["rr_25"] is None or len(skews) < MIN_HISTORY:
        return None
    rank = percentile(skews, front["rr_25"])
    signal = 1 if rank >= SKEW_UP_MIN else -1 if rank <= SKEW_DOWN_MAX else 0
    # The rank says how the skew compares with its own history; which side is dearer is its sign.
    lead = {
        1: {"ru": "Скос сдвинут к колам сильнее обычного.",
            "en": "Skew leans towards calls more than usual."},
        -1: {"ru": "Скос сдвинут к путам сильнее обычного.",
             "en": "Skew leans towards puts more than usual."},
        0: {"ru": "Скос около своей нормы.", "en": "Skew is near its usual level."},
    }[signal]
    dearer = {
        "ru": "Колы дороже путов." if front["rr_25"] > 0 else "Путы дороже колов.",
        "en": "Calls are priced above puts." if front["rr_25"] > 0 else "Puts are priced above calls.",
    }
    parts = [lead, {
        "ru": f"Risk reversal 25Δ — {rank}-й перцентиль за {len(skews)} торг. дн.",
        "en": f"25Δ risk reversal is at percentile {rank} of {len(skews)} sessions.",
    }]
    if front["rr_25"] != 0:
        parts.append(dearer)
    if front["flip_quality"] == "ok" and front["flip_strike"] and front["futures_price"]:
        parts.append({
            "ru": "Цена выше gamma flip: длинная гамма, движения гасятся.",
            "en": "Price is above the gamma flip: long gamma, moves get dampened.",
        } if front["futures_price"] >= front["flip_strike"] else {
            "ru": "Цена ниже gamma flip: короткая гамма, движения усиливаются.",
            "en": "Price is below the gamma flip: short gamma, moves get amplified.",
        })
    if front["pc_oi_ratio"] is not None:
        ratio = f"{front['pc_oi_ratio']:.1f}"
        parts.append({"ru": f"Путов к колам по открытому интересу: {ratio}.",
                      "en": f"Put/call open interest ratio: {ratio}."})
    return {"signal": signal, "metric": f"RR p{rank}", "note": fit(parts)}


def vol_cell(db, series):
    front, following = series[-1]
    if len(series) < MIN_HISTORY:
        return None
    rank = percentile([row["atm_iv"] for row, _ in series], front["atm_iv"])
    level = 2 if rank >= VOL_STRESS_MIN else 1 if rank >= VOL_ELEVATED_MIN else 0
    implied = round(front["atm_iv"] * 100)
    parts = [{
        "ru": f"ATM IV {implied}% — {rank}-й перцентиль за {len(series)} торг. дн.",
        "en": f"ATM IV {implied}% is at percentile {rank} of {len(series)} sessions.",
    }]
    realised = realised_vol(db, front["symbol"], front["date"])
    if realised is not None:
        parts.append({"ru": f"Историческая за {HV_DAYS} дн. — {round(realised * 100)}%.",
                      "en": f"{HV_DAYS}-day realised is {round(realised * 100)}%."})
    if following is not None and front["atm_iv"] - following["atm_iv"] >= TERM_GAP:
        parts.append({
            "ru": "Ближний контракт дороже следующего: рынок платит за риск ближайших дней.",
            "en": "The front contract is priced above the next one: the market pays for near-term risk.",
        })
    return {"level": level, "metric": f"IV p{rank}", "note": fit(parts)}


def build_layers(db, today):
    """{layer id: layer file} for the layers that have at least one fresh cell."""
    db.row_factory = sqlite3.Row
    cells, dates = {"options": {}, "vol": {}}, {"options": [], "vol": []}
    for ticker in TICKERS:
        try:
            series = front_series(db, ticker)
            if not series:
                raise ValueError("no sessions")
            date = dt.date.fromisoformat(series[-1][0]["date"])
            if not -1 <= (today - date).days <= MAX_AGE_DAYS:
                raise ValueError(f"last session {date} is stale or in the future")
            built = {"options": options_cell(series), "vol": vol_cell(db, series)}
        except (ValueError, TypeError, sqlite3.Error) as error:
            print(f"{ticker}: skipped ({error})")
            continue
        for layer_id, cell in built.items():
            if cell is not None:
                cells[layer_id][ticker] = cell
                dates[layer_id].append(date)
    # One date per layer: the oldest among its cells, so none looks fresher than it is.
    # valid_until: the page hides the layer after that day even if this script stopped running.
    return {
        layer_id: {"schema": 1, "layer": layer_id, "source": SOURCES[layer_id],
                   "report_date": min(dates[layer_id]).isoformat(),
                   "valid_until": (min(dates[layer_id]) + dt.timedelta(days=MAX_AGE_DAYS)).isoformat(),
                   "cells": layer_cells}
        for layer_id, layer_cells in cells.items() if layer_cells
    }


def daily_moves(db, ticker):
    """(first session, {session date: close-to-close change in percent}) of one market.

    Each change is measured on one contract, the most traded of the day that
    also traded the session before, so a roll never reads as a move. None
    marks a session with no such contract. Rows without volume are holidays
    carried forward, not sessions.
    """
    sessions = {}
    for symbol, date, close, volume in db.execute(
            "SELECT symbol, date, close, volume FROM futures_eod "
            "WHERE substr(symbol, 1, length(symbol) - 3) = ? AND close > 0 AND volume > 0", (ticker,)):
        sessions.setdefault(date, {})[symbol] = (close, volume)
    dates, moves = sorted(sessions), {}
    for before, date in zip(dates, dates[1:]):
        shared = sorted((s for s in sessions[date] if s in sessions[before]),
                        key=lambda s: (-sessions[date][s][1], s))
        moves[date] = round((sessions[date][shared[0]][0] / sessions[before][shared[0]][0] - 1) * 100, 2) \
            if shared else None
    return (dates[0] if dates else None), moves


def morning_sessions(db, today):
    """futures_eod includes intraday quotes. A date change alone does not confirm them."""
    confirmed = {ticker: set() for ticker in TICKERS}
    try:
        for ticker, date in db.execute(
                "SELECT family, session_date FROM publications "
                "WHERE channel = 'morning' AND status = 'published' AND session_date < ?",
                (today.isoformat(),)):
            if ticker in confirmed:
                confirmed[ticker].add(date)
    except sqlite3.OperationalError as error:
        print(f"moves: no new confirmations ({error})")
    return confirmed


def build_moves(db, previous=None, *, today=None):
    """Keep daily moves for MCP, marking confirmed sessions separately for the journal."""
    kept = previous.get("cells") if isinstance(previous, dict) and previous.get("layer") == "moves" else None
    confirmed = morning_sessions(db, today or dt.datetime.now(dt.timezone.utc).date())
    cells, pending = {}, {}
    for ticker in TICKERS:
        old = kept.get(ticker) if isinstance(kept, dict) and isinstance(kept.get(ticker), dict) else {}
        try:
            first, new = daily_moves(db, ticker)
        except (TypeError, ValueError, sqlite3.Error) as error:
            print(f"{ticker}: moves skipped ({error})")
            first, new = None, {}
        merged, dates, published = {**old, **new}, sorted(new), sorted(old)
        for before, date in zip([""] + published, published):
            if date in new or not first or date <= first:
                continue
            # A published session the database lost: the change it reports for the next
            # session now spans two days, so that one keeps its published value too.
            after = [d for d in dates if d > date]
            if after:
                merged[after[0]] = old.get(after[0])
            # A session backfilled inside the span of the kept change: the two would overlap.
            # The oldest published change is left alone: where its span starts is not recorded.
            if before and any(before < d < date and d not in old for d in dates):
                merged[date] = None
        if merged:
            cells[ticker] = dict(sorted(merged.items()))
            # Previously confirmed sessions survive a shorter source history.
            # A cached intraday value needs both confirmation and a fresh price.
            waiting = set(merged) - set(old)
            if old:
                waiting.update(previous["pending"].get(ticker, []) if "pending" in previous else [max(old)])
                # Only a backfill immediately before a recalculated move changes
                # its baseline. A session missing from SQLite still counts here.
                timeline = list(cells[ticker])
                for before, date in zip(timeline, timeline[1:]):
                    if date in new and before > published[0] and before not in old:
                        waiting.add(date)
                # A stale database can still carry an intraday quote for a day
                # that a later snapshot already confirmed.
                if "pending" in previous:
                    for date in old.keys() - waiting - confirmed[ticker]:
                        if date in new:
                            cells[ticker][date] = old[date]
            pending[ticker] = sorted(d for d in waiting
                                     if d not in confirmed[ticker] or d not in new or merged[d] != new[d])
    if not cells:
        return None
    return {"schema": 1, "layer": "moves", "source": SOURCES["options"], "unit": "percent",
            "report_date": max(max(c) for c in cells.values()), "pending": pending, "cells": cells}


def read_moves(layers_dir=LAYERS_DIR):
    try:
        return json.loads((layers_dir / MOVES_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_moves(moves, layers_dir=LAYERS_DIR):
    if moves is None:
        print("moves: no data")
        return
    text = json.dumps(moves, ensure_ascii=False, separators=(",", ":")) + "\n"
    (layers_dir / MOVES_NAME).write_text(text, encoding="utf-8")
    print(f"moves: {len(moves['cells'])} markets, {moves['report_date']}")


class NoIssRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def moex_iss_opener():
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(MOEX_ISS_ROOT_CA))
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), NoIssRedirect())


def fetch_moex_ng(today=None):
    """Fetch the active front-month MOEX FORTS NG contract price via public ISS."""
    today = today or dt.datetime.now(dt.timezone.utc).date()
    try:
        req = urllib.request.Request(MOEX_NG_URL, headers={"User-Agent": "InvestroLog/1.0"})
        with moex_iss_opener().open(req, timeout=15) as response:
            payload = json.loads(response.read().decode("utf-8"))
        sec_cols = payload["securities"]["columns"]
        md_cols = payload["marketdata"]["columns"]
        md_map = {row[0]: dict(zip(md_cols, row)) for row in payload["marketdata"]["data"]}
        candidates = []
        for row in payload["securities"]["data"]:
            sec = dict(zip(sec_cols, row))
            secid = sec.get("SECID") or ""
            ltd = sec.get("LASTTRADEDATE") or ""
            if sec.get("ASSETCODE") != "NG" or len(secid) > 5 or not ltd:
                continue
            if ltd < today.isoformat():
                continue
            md = md_map.get(secid, {})
            last = md.get("LAST")
            is_last = last is not None and last > 0
            price = last if is_last else md.get("SETTLEPRICE")
            oi = md.get("OPENPOSITION") or 0
            if price and price > 0:
                tick = {
                    key.lower(): sec[key]
                    for key in ("MINSTEP", "STEPPRICE")
                    if type(sec.get(key)) in (int, float) and math.isfinite(sec[key]) and sec[key] > 0
                }
                candidates.append((oi, ltd, {
                    "symbol": secid,
                    "price": round(float(price), 3),
                    "price_type": "last" if is_last else "settle_fallback",
                    "quote_date": md.get("TRADEDATE"),
                    "quote_time": md.get("TIME") if is_last else None,
                    "updated_time": md.get("UPDATETIME"),
                    "last_trade_date": ltd,
                    **tick,
                }))
        if not candidates:
            return None
        # Pick the most liquid active NG contract (highest open interest).
        candidates.sort(key=lambda item: (-item[0], item[1]))
        return candidates[0][2]
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, OSError) as error:
        print(f"ng_bridge: MOEX ISS skipped ({error})")
        return None


def ng_settle_moex_symbol(cme, report_date):
    c = re.fullmatch(r"NG([FGHJKMNQUVXZ])(\d{2})", cme or "")
    if not c:
        return None
    year = int(report_date[:4])
    cme_year = year // 100 * 100 + int(c[2])
    moex_year, moex_month = divmod(cme_year * 12 + MONTH_CODES.index(c[1]) - 1, 12)
    return f"NG{MONTH_CODES[moex_month]}{moex_year % 10}"


def fetch_moex_settle_candle(symbol, report_date):
    settle = dt.datetime.combine(dt.date.fromisoformat(report_date), dt.time(14, 30), NYMEX_TZ).astimezone(MOEX_TZ)
    start = settle - dt.timedelta(minutes=30)
    query = urllib.parse.urlencode({
        "from": start.strftime("%Y-%m-%d %H:%M:%S"), "till": settle.strftime("%Y-%m-%d %H:%M:%S"),
        "interval": 1, "iss.meta": "off",
    })
    security = urllib.parse.quote(symbol, safe="")
    url = f"{MOEX_NG_URL.split('?', 1)[0].removesuffix('.json')}/{security}/candles.json?{query}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "InvestroLog/1.0"})
        with moex_iss_opener().open(req, timeout=15) as response:
            candles = json.load(response)["candles"]
        found = []
        for raw in candles["data"]:
            row = dict(zip(candles["columns"], raw))
            begin = dt.datetime.fromisoformat(row["begin"]).replace(tzinfo=MOEX_TZ)
            end = begin + dt.timedelta(minutes=1)
            price, volume = row["close"], row["volume"]
            if (start <= begin and end <= settle and type(price) in (int, float)
                    and math.isfinite(price) and price > 0 and volume and volume > 0):
                found.append((end, price))
        if found:
            end, price = max(found)
            return {
                "settle_close": price, "settle_source": "settle_candle", "settle_close_time": end.isoformat(),
                "settle_time": settle.isoformat(), "settle_symbol": symbol,
            }
    except (OSError, ValueError, TypeError, KeyError) as error:
        print(f"ng_bridge: MOEX settle candle skipped ({error})")
    return None


def candle_distance(price_time, settle_time):
    try:
        seconds = (dt.datetime.fromisoformat(settle_time) - dt.datetime.fromisoformat(price_time)).total_seconds()
        return seconds if seconds >= 0 else math.inf
    except (TypeError, ValueError):
        return math.inf


def build_ng_bridge(db, today, previous=None, moex_fetcher=fetch_moex_ng, *, candle_fetcher=None, history=()):
    """Build the public NG NYMEX <-> MOEX calculator snapshot (4 headline CME levels + MOEX spread)."""
    db.row_factory = sqlite3.Row
    try:
        held = {
            r[0]
            for r in db.execute(
                "SELECT session_date FROM publications "
                "WHERE family = 'NG' AND channel = 'morning' AND status LIKE 'held%'"
            )
        }
    except sqlite3.OperationalError:
        held = set()
    cols = {r[1] for r in db.execute("PRAGMA table_info(daily_metrics)")}
    valid_settle = "settle_price > 0" if "settle_price" in cols else "0"
    settle_expr = f"CASE WHEN {valid_settle} THEN settle_price ELSE futures_price END" if "settle_price" in cols else "futures_price"
    max_pain_expr = "max_pain" if "max_pain" in cols else "NULL"
    rows = db.execute(
        f"SELECT date, symbol, dte, atm_iv, {settle_expr} AS settle_px, "
        f"CASE WHEN {valid_settle} THEN 'settle' ELSE 'futures_fallback' END AS price_type, "
        f"flip_strike, flip_quality, {max_pain_expr} AS max_pain "
        "FROM daily_metrics "
        f"WHERE substr(symbol, 1, length(symbol) - 3) = 'NG' AND dte >= 1 AND {settle_expr} > 0 "
        "ORDER BY date DESC, (dte < ?) ASC, dte ASC",
        (MIN_DTE,),
    ).fetchall()
    row = next((r for r in rows if r["date"] not in held), None)
    if row is None:
        return None
    report_date = row["date"]
    if (today - dt.date.fromisoformat(report_date)).days > MAX_AGE_DAYS:
        return None

    symbol = row["symbol"]
    settle = float(row["settle_px"])
    dte = int(row["dte"])
    atm_iv = float(row["atm_iv"]) if row["atm_iv"] and row["atm_iv"] > 0 else None
    em_1s = round(settle * atm_iv * math.sqrt(max(dte, 1) / 365.0), 3) if atm_iv else None
    gamma_flip = (
        round(float(row["flip_strike"]), 3)
        if row["flip_strike"] is not None and row["flip_quality"] != "weak"
        else None
    )
    max_pain = row["max_pain"]
    if not (isinstance(max_pain, (int, float)) and math.isfinite(max_pain) and max_pain > 0):
        max_pain = None

    lo = max(1.0, math.floor(settle * 2) / 2 - 1.0)
    hi = math.ceil((settle + 1.25) * 2) / 2
    put_walls, call_walls = [], []
    has_oi = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='oi_history'"
    ).fetchone()
    if has_oi:
        puts = db.execute(
            "SELECT strike, SUM(open_interest) AS oi FROM oi_history "
            "WHERE symbol = ? AND date = ? AND lower(option_type) LIKE 'p%' AND strike >= ? AND strike <= ? "
            "GROUP BY strike ORDER BY oi DESC LIMIT 2",
            (symbol, report_date, lo, hi),
        ).fetchall()
        put_walls = sorted([[round(float(r[0]), 3), int(r[1])] for r in puts if r[1]], key=lambda x: -x[0])

        calls = db.execute(
            "SELECT strike, SUM(open_interest) AS oi FROM oi_history "
            "WHERE symbol = ? AND date = ? AND lower(option_type) LIKE 'c%' AND strike >= ? AND strike <= ? "
            "GROUP BY strike ORDER BY oi DESC LIMIT 2",
            (symbol, report_date, lo, hi),
        ).fetchall()
        call_walls = sorted([[round(float(r[0]), 3), int(r[1])] for r in calls if r[1]], key=lambda x: x[0])

    moex = moex_fetcher(today) if moex_fetcher else None
    if moex and candle_fetcher and "price" in moex:
        moex = {**moex, "price_source": moex.get("price_type", "last")}
        if moex.get("quote_date") and moex.get("quote_time"):
            moex["price_time"] = f"{moex['quote_date']}T{moex['quote_time']}+03:00"
    if moex is None and isinstance(previous, dict) and isinstance(previous.get("moex"), dict):
        moex = {key: value for key, value in previous["moex"].items() if not key.startswith("settle_")}
        moex["cached"] = True
    if moex and "price" in moex:
        moex["spread"] = round(float(moex["price"]) - settle, 3)
    if moex and candle_fetcher and row["price_type"] == "settle":
        expected = ng_settle_moex_symbol(symbol, report_date)
        if expected and moex.get("symbol") == expected:
            candles = [candle_fetcher(expected, report_date)]
            if (previous and previous.get("report_date") == report_date
                    and previous.get("cme", {}).get("symbol") == symbol):
                old = previous.get("moex") or {}
                if old.get("settle_source") == "settle_candle" and old.get("settle_symbol") == expected:
                    candles.append({key: value for key, value in old.items() if key.startswith("settle_")})
            for item in history:
                if (item["date"], item["cme"], item["moex"], item["source"]) == (
                    report_date, symbol, expected, "settle_candle"
                ):
                    candles.append({
                        "settle_close": item["moex_price"], "settle_close_time": item["price_time"],
                        "settle_source": "settle_candle", "settle_symbol": expected,
                        "settle_time": item.get("settle_time"),
                    })
            best = min((candle for candle in candles if candle), default=None,
                       key=lambda candle: candle_distance(candle.get("settle_close_time"), candle.get("settle_time")))
            if best:
                moex = {**moex, **best}

    return {
        "schema": 1,
        "layer": "ng_bridge",
        "source": "CME Settle + MOEX ISS",
        "report_date": report_date,
        "cme": {
            "symbol": symbol,
            "dte": dte,
            "settle": round(settle, 3),
            "price_type": row["price_type"],
            "put_walls": put_walls,
            "call_walls": call_walls,
            "gamma_flip": gamma_flip,
            "max_pain": round(max_pain, 3) if max_pain is not None else None,
            "em_1s": em_1s,
        },
        "moex": moex,
    }


def read_ng_bridge(layers_dir=LAYERS_DIR):
    try:
        return json.loads((layers_dir / NG_BRIDGE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_ng_bridge(bridge, layers_dir=LAYERS_DIR):
    path = layers_dir / NG_BRIDGE_NAME
    if bridge is None:
        if path.exists():
            path.unlink()
        print("ng_bridge: no data")
        return
    text = json.dumps(bridge, ensure_ascii=False, separators=(",", ":")) + "\n"
    path.write_text(text, encoding="utf-8")
    write_ng_basis_history(bridge, layers_dir)
    print(f"ng_bridge: {bridge['cme']['symbol']}, {bridge['report_date']}")


def read_ng_basis_history(layers_dir=LAYERS_DIR):
    try:
        return json.loads((layers_dir / NG_BASIS_HISTORY_NAME).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []


def write_ng_basis_history(bridge, layers_dir):
    cme, moex = bridge["cme"], bridge["moex"]
    if cme.get("price_type") != "settle" or not moex:
        return
    source = moex.get("settle_source")
    if source == "settle_candle":
        symbol, price, price_time = moex["settle_symbol"], moex["settle_close"], moex["settle_close_time"]
    elif not moex.get("cached") and "spread" in moex:
        source = moex.get("price_source")
        symbol, price, price_time = moex.get("symbol"), moex["price"], moex.get("price_time")
    else:
        return
    if not source or symbol != ng_settle_moex_symbol(cme["symbol"], bridge["report_date"]):
        return
    path = layers_dir / NG_BASIS_HISTORY_NAME
    history = read_ng_basis_history(layers_dir)
    day = bridge["report_date"]
    entry = {
        "date": day, "cme": cme["symbol"], "moex": symbol,
        "basis": round(price - cme["settle"], 3), "source": source, "price_time": price_time,
        "cme_price": cme["settle"], "moex_price": price,
        "settle_time": moex.get("settle_time"),
    }
    by_day = {item["date"]: item for item in history}
    old = by_day.get(day)
    if old:
        if source != "settle_candle":
            return
        if old["source"] == "settle_candle" and (
            (old["cme"], old["moex"]) != (entry["cme"], entry["moex"])
            or candle_distance(price_time, entry["settle_time"]) >= candle_distance(old["price_time"], old.get("settle_time"))
        ):
            return
    by_day[day] = entry
    cutoff = (dt.date.fromisoformat(max(by_day)) - dt.timedelta(days=NG_BASIS_HISTORY_DAYS - 1)).isoformat()
    recent = [by_day[date] for date in sorted(by_day) if date >= cutoff]
    path.write_text(json.dumps(recent, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def prune(today, layers_dir=LAYERS_DIR):
    """Remove layer files that are unreadable or older than MAX_AGE_DAYS."""
    for layer_id in ("options", "vol", "ng_bridge"):
        path = layers_dir / f"{layer_id}.json"
        if not path.exists():
            continue
        try:
            date = dt.date.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["report_date"])
            if (today - date).days <= MAX_AGE_DAYS:
                continue
        except (ValueError, KeyError, TypeError):
            pass
        path.unlink()
        print(f"{layer_id}: removed (stale)")


def write_layers(layers, layers_dir=LAYERS_DIR):
    for layer_id in ("options", "vol"):
        path = layers_dir / f"{layer_id}.json"
        if layer_id not in layers:
            if path.exists():
                path.unlink()
            print(f"{layer_id}: no data")
            continue
        path.write_text(json.dumps(layers[layer_id], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"{layer_id}: {len(layers[layer_id]['cells'])} markets, {layers[layer_id]['report_date']}")


def publish_private(db):
    """Send the subscribers' options pages to the private bucket of the site.
    Their numbers never reach the repository. False when an upload failed."""
    import build_terminal_options as private
    try:
        bucket, access_key, secret_key = (os.environ[name] for name in (
            "TERMINAL_S3_BUCKET", "TERMINAL_S3_ACCESS_KEY_ID", "TERMINAL_S3_SECRET_ACCESS_KEY"))
    except KeyError as error:
        print(f"Private options pages are skipped: {error} is missing.")
        return True
    # A workflow passes a secret that is not set as an empty string.
    if not (bucket and access_key and secret_key):
        print("Private options pages are skipped: the bucket or its key is not set.")
        return True

    def send(name, content, note):
        body = json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            with urllib.request.urlopen(signed_request(
                    bucket, private.key(name), access_key, secret_key,
                    dt.datetime.now(dt.timezone.utc), body), timeout=60):
                print(f"private options {name}: {note}")
            return True
        except (urllib.error.URLError, TimeoutError) as error:
            print(f"private options {name}: upload failed: {error}")
            return False

    done = True
    pages = []
    for ticker in private.TICKERS:
        try:
            page = private.build(db, ticker)
        except (sqlite3.Error, LookupError) as error:
            # The public layers of this run do not depend on the private page.
            print(f"private options {ticker}: build failed: {error}")
            done = False
            continue
        if page is None:
            print(f"private options {ticker}: no data")
            continue
        pages.append(page)
        done = send(ticker, page, f"{len(page['days'])} sessions, {page['days'][-1]['d']}") and done
    if pages:
        # A market that failed above keeps its row out of the overview until the next run.
        summary = private.overview(pages)
        done = send(private.OVERVIEW, summary, f"{len(summary['markets'])} markets") and done
    return done


def main():
    today = dt.datetime.now(dt.timezone.utc).date()
    prune(today)
    try:
        bucket, access_key, secret_key = (os.environ[name] for name in (
            "OPTIONS_DB_S3_BUCKET", "OPTIONS_DB_S3_ACCESS_KEY_ID", "OPTIONS_DB_S3_SECRET_ACCESS_KEY"))
    except KeyError as error:
        print(f"Options database access is not configured: {error} is missing.")
        return 1
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "options.db"
        try:
            download(signed_request(bucket, DB_KEY, access_key, secret_key,
                                    dt.datetime.now(dt.timezone.utc)), path)
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                layers = build_layers(db, today)
                moves = build_moves(db, read_moves(), today=today)
                ng_bridge = build_ng_bridge(db, today, previous=read_ng_bridge(), candle_fetcher=fetch_moex_settle_candle,
                                            history=read_ng_basis_history())
                private = publish_private(db)
            finally:
                db.close()
        except (urllib.error.URLError, TimeoutError, ValueError, sqlite3.Error) as error:
            # HTTPError text carries no credentials; the request headers are never printed.
            print(f"Options database is unavailable: {error}")
            return 1
    write_layers(layers)
    write_moves(moves)
    write_ng_bridge(ng_bridge)
    return 0 if private else 1


if __name__ == "__main__":
    sys.exit(main())
