"""Let a subscriber's AI agent read the matrix: an MCP server inside the site's function.

The agent's program (Claude Code, Cursor and the like) is
given `https://mcp.investrolog.pro/?key=<key>`: the worker `mcp_worker.js`
passes it to the function address with `?action=mcp&key=<key>`, which answers
as well. The subscriber's key is made on /terminal/ (`agent` of
`terminal_function.py`). The cloud answers 403 to an `Authorization` header
before `functions.yandexcloud.net` passes it to this function; the worker
turns the header into `key`. The header is still read for calls that do not
pass through that gateway.

It speaks MCP over Streamable HTTP without sessions and without streams:
one JSON-RPC message per POST, one JSON object in answer. It only reads.

    market_state      the matrix of today for the six markets
    market            one market: every layer with its note, and the price by day
    week_dynamics     the last sessions of the archive and what changed between them
    options_overview  the last options session of the six markets
    options_market    the options of one market, without the strikes
    calendar          the events ahead
    ng_moex           NG calculator snapshot and optional Settle basis history

The matrix, the archive and the calendar are the public files of the site,
read from it. The options are the subscribers' files of the bucket, cut down
to the day's numbers and levels: the open interest by strike stays on the page.

Every call of a tool asks the bot about the subscription and counts in
`usage/<date>/agent-<hash>.json`; after DAILY_CALLS the answer is an error
until the next day (UTC).

It is released with `subscribe_function.py`, `terminal_function.py` and
`archive_matrix.py`, and uses their environment.
"""

import base64
import datetime as dt
import http.client
import json
import math
import os
import statistics
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import archive_matrix as matrix
import subscribe_function as sub
import terminal_function as terminal
from ng_live_function import _pair

# Versions of the protocol this server answers in; the first is offered to a client that asks for another.
PROTOCOLS = ("2025-06-18", "2025-03-26", "2025-11-25")
# Calls of tools a subscriber's agent gets in a day. A briefing on one market takes three or four.
# /terminal/ names the number.
DAILY_CALLS = 200
# Days of the archive in `week_dynamics`: the last one and a week of sessions before it.
WEEK_DAYS = 6
# Sessions in `market` (price) and `options_market` (history).
SESSIONS = 10
MOVES = "/next/layers/moves.json"
CALENDAR = "/next/layers/calendar.json"
NG_BRIDGE = "/next/layers/ng_bridge.json"
NG_HISTORY = "/next/layers/ng_basis_history.json"
NG_HISTORY_DAYS = 120
SIDES = {1: "bull", -1: "bear", 0: "flat"}
LEVELS = {0: "calm", 1: "elevated", 2: "extreme"}

INSTRUCTIONS = """InvestroLog × DataMatrix: a consensus matrix for six futures markets — NG (natural gas), CL (crude oil), GC (gold), SI (silver), CC (cocoa), KC (coffee).

How to read it
- Each layer looks at a market from its own side and gives "bull", "bear" or "flat". Voting layers are counted in the consensus; context layers (MOEX positioning, volatility) give a level "calm", "elevated" or "extreme" and do not vote.
- consensus.aligned is true when at least four voting layers point one way and none points the other. Anything less is a mixed picture, not a weak signal.
- Layers have different clocks: COT is published twice a week (normally Wednesday for Monday and Friday for Wednesday), options are as of the last settlement, sentiment, flow and levels are intraday. Every answer gives report_date per layer; a layer with "stale": true is past its valid_until and is not counted. Say how old the data is when you quote it.
- Options: a price below the gamma flip means dealers are short gamma and moves get amplified; above it they are dampened. Max Pain and the call and put walls are levels of the nearest contract, not targets. iv_percentile and rr_percentile are taken over the sessions in "sessions".
- For NG levels in MOEX prices use ng_moex. Its conversion spread uses snapshot prices; it is not a live quote or the basis measured at CME Settle.

Limits
- This is research data, not a trading signal or investment advice. The matrix has a short public history; do not present its hit rate as known.
- Read-only. There is no strike-by-strike data here: that is on the site, investrolog.pro/terminal/options/.
- Start with market_state; use market and options_market for the one market the question is about."""

LANG = {"type": "string", "enum": ["ru", "en"], "description": "Language of names and notes. Default: ru."}
MARKET = {"type": "string", "enum": list(terminal.OPTIONS_MARKETS), "description": "Market code."}
TOOLS = (
    ("market_state", "The matrix of today for the six markets: consensus, the side of every layer with its short "
     "metric, the VIX regime, and how fresh every layer is. Start here.", {"lang": LANG}, ()),
    ("market", "One market in detail: every layer with its side, metric and note in words, the consensus, and the "
     "daily price change of the last sessions.", {"market": MARKET, "lang": LANG}, ("market",)),
    ("week_dynamics", "The matrix by day over the last sessions (about a week): consensus per day and which layers "
     "changed side. For one market or for all six.", {"market": MARKET}, ()),
    ("options_overview", "The last options session of the six markets in one table: price against Max Pain and the "
     "gamma flip, Net GEX, IV with its percentile, HV, risk reversal, expected range.", {}, ()),
    ("options_market", "The options of one market: the day's numbers, levels (Max Pain, gamma flip, call and put "
     "walls, expected range) of the nearest and the next contract, the IV curve by contract, the smile, premium "
     "turned over, and the same numbers over the last sessions. No strike-by-strike data.", {"market": MARKET},
     ("market",)),
    ("calendar", "Scheduled events ahead with their time (UTC) and the markets they concern.", {"lang": LANG}, ()),
    ("ng_moex", "NG calculator snapshot: contract compatibility, CME and MOEX levels, nearest wall distances, "
     "and Settle basis. Set history_days to include up to 120 calendar days ending on the report date. No live quotes.",
     {"lang": LANG, "history_days": {"type": "integer", "minimum": 0, "maximum": NG_HISTORY_DAYS, "default": 0}}, ()),
)
PROMPT = {
    "name": "market_briefing",
    "title": "Market briefing",
    "description": "A short briefing on one market from the matrix, its week and its options.",
    "arguments": [{"name": "market", "description": "NG, CL, GC, SI, CC or KC", "required": True}],
}
PROMPT_TEXT = (
    "Give a short briefing on {market} from InvestroLog × DataMatrix. Call market for {market}, week_dynamics for "
    "{market}, options_market for {market} and calendar. Then write, in the language I am using: 1) the consensus "
    "today and which layers stand behind it; 2) what changed over the week; 3) the options picture: gamma regime, "
    "levels near the price, IV against its history and against HV; 4) the events ahead that concern this market; "
    "5) what in the data disagrees with the rest. Give the date of every number you quote and say plainly when a "
    "layer is stale. Do not give trade recommendations.")


class Refused(Exception):
    """A call that gets words instead of data."""


def fetch(path):
    """Text of a public file of the site, or None."""
    try:
        with urllib.request.urlopen(sub.SITE + path, timeout=sub.TIMEOUT_SEC) as response:
            return response.read().decode("utf-8")
    except (OSError, http.client.HTTPException, ValueError):
        return None


def _all(read, paths):
    """{path: parsed file or None}, read at once."""
    paths = list(dict.fromkeys(paths))
    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(paths, pool.map(lambda path: matrix.load(read, path), paths)))


def _text(value, lang):
    if isinstance(value, dict):
        return value.get(lang) or value.get("en") or value.get("ru")
    return value if isinstance(value, str) else None


def _lang(args):
    return "en" if args.get("lang") == "en" else "ru"


def _market(args):
    if args.get("market") not in terminal.OPTIONS_MARKETS:
        raise Refused("market must be one of: " + ", ".join(terminal.OPTIONS_MARKETS))
    return args["market"]


def _consensus(found):
    return {"direction": found["dir"], "bull": found["bull"], "bear": found["bear"],
            "voting_layers_with_data": found["total"], "aligned": found["aligned"]}


def _scales(snapshot):
    """The words of a context layer's three levels, where the snapshot names its own:
    MOEX is positioning, not volatility."""
    found = {}
    for layer in (snapshot or {}).get("layers") or []:
        words = (layer.get("scale") or {}).get("en") if isinstance(layer, dict) else None
        if isinstance(words, list) and len(words) == 3 and all(isinstance(word, str) for word in words):
            found[layer.get("id")] = dict(enumerate(words))
    return found


def _side(cell, scale=None):
    """A cell of the archive in words."""
    if not cell:
        return None
    return SIDES[cell["signal"]] if "signal" in cell else (scale or LEVELS)[cell["level"]]


def _state(read, now, lang, notes_for=None):
    """The matrix as the page shows it at `now`."""
    snapshot = matrix.load(read, "/" + matrix.SNAPSHOT)
    if not snapshot or snapshot.get("demo") is not False:
        raise Refused("The matrix is not available right now; try again in a few minutes.")
    today = now.date()
    files = _all(read, [layer["source"] for layer in snapshot["layers"] if layer.get("source")]
                 + [snapshot.get("regime_source") or ""])
    layers, cells, scales = [], {}, _scales(snapshot)
    for layer in snapshot["layers"]:
        raw = files.get(layer.get("source"))
        shown = matrix.shown(raw, layer["id"], today) and isinstance(raw.get("cells"), dict)
        votes = layer.get("votes") is True
        layers.append({
            "id": layer["id"], "name": _text(layer.get("label"), lang), "votes": votes,
            "horizon": layer.get("horizon"), "about": _text(layer.get("about"), lang),
            "report_date": raw.get("report_date") if raw else None,
            "valid_until": raw.get("valid_until") if raw else None,
            # Past valid_until the page shows "no data" and the layer is not counted.
            "stale": not shown,
        })
        cells[layer["id"]] = (raw["cells"] if shown else {}, votes)
    markets = []
    for instrument in snapshot["instruments"]:
        code, row, signals = instrument["id"], {}, []
        for layer_id, (source, votes) in cells.items():
            cell = matrix.cell(source.get(code), votes)
            if votes:
                signals.append(cell["signal"] if cell else None)
            if not cell:
                row[layer_id] = None
                continue
            row[layer_id] = {"side" if votes else "level": _side(cell, scales.get(layer_id))}
            if "metric" in cell:
                row[layer_id]["metric"] = _text(cell["metric"], lang)
            if code == notes_for:
                row[layer_id]["note"] = _text(source[code].get("note"), lang)
        markets.append({"market": code, "name": _text(instrument.get("name"), lang),
                        "consensus": _consensus(matrix.consensus(signals)), "layers": row})
    regime = files.get(snapshot.get("regime_source") or "")
    if matrix.shown(regime, "vix", today):
        regime = {name: regime.get(name) for name in ("report_date", "regime", "curve", "vix_percentile")}
    else:
        regime = None
    return {"as_of": sub._stamp(now), "vix_regime": regime, "layer_info": layers, "markets": markets}


def market_state(args, read, bucket, now):
    return _state(read, now, _lang(args))


def market(args, read, bucket, now):
    code = _market(args)
    state = _state(read, now, _lang(args), notes_for=code)
    found = next((row for row in state["markets"] if row["market"] == code), None)
    if not found:
        raise Refused(f"{code} is not in the matrix right now.")
    moves = ((matrix.load(read, MOVES) or {}).get("cells") or {}).get(code) or {}
    found["price_change_percent_by_day"] = {day: moves[day] for day in sorted(moves)[-SESSIONS:]}
    return {"as_of": state["as_of"], "vix_regime": state["vix_regime"], "layer_info": state["layer_info"], **found}


def week_dynamics(args, read, bucket, now):
    only = _market(args) if args.get("market") else None
    index = matrix.load(read, "/next/archive/" + matrix.INDEX_NAME) or {}
    names = sorted(day for day in index.get("days") or [] if isinstance(day, str))[-WEEK_DAYS:]
    files = _all(read, [f"/next/archive/{name}.json" for name in names] + ["/" + matrix.SNAPSHOT])
    scales = _scales(files.get("/" + matrix.SNAPSHOT))
    days = [(name, files[f"/next/archive/{name}.json"]) for name in names]
    days = [(name, day) for name, day in days if day and isinstance(day.get("markets"), dict)]
    if not days:
        raise Refused("The archive is not available right now; try again in a few minutes.")
    markets = {}
    for code in ([only] if only else terminal.OPTIONS_MARKETS):
        by_day, changes, before = [], [], None
        for name, day in days:
            found = day["markets"].get(code)
            if not found:
                continue
            sides = {layer: _side(cell, scales.get(layer)) for layer, cell in found["cells"].items()}
            by_day.append({"date": name, "consensus": _consensus(found["consensus"]), "layers": sides})
            if before is not None:
                changes += [{"date": name, "layer": layer, "was": before.get(layer), "now": side}
                            for layer, side in sides.items() if side != before.get(layer)]
            before = sides
        markets[code] = {"days": by_day, "changes": changes}
    return {"note": "One snapshot per trading day, taken at 22:00 UTC; the last day is still being written. "
                    "A side of null is a layer without data on that day.",
            "first_day": days[0][0], "last_day": days[-1][0], "markets": markets}


def _percent(value, digits=1):
    return None if value is None else round(value * 100, digits)


def _against(price, level):
    """How far the price is from a level, in percent of the level."""
    return round((price / level - 1) * 100, 2) if price and level else None


def _walls(strikes):
    """The strikes with the largest positive and negative GEX, as the ladder of the page marks them."""
    walls = {"call_wall": None, "put_wall": None}
    best = {"call_wall": 0, "put_wall": 0}
    for strike, row in (strikes or {}).items():
        gex = row[4] if len(row) > 4 and row[4] else 0
        name = "call_wall" if gex > 0 else "put_wall"
        if abs(gex) > best[name]:
            best[name], walls[name] = abs(gex), float(strike)
    return walls


def _gamma(price, flip):
    if not price or not flip:
        return None
    return "long gamma (price above the flip)" if price > flip else "short gamma (price below the flip)"


def _session(day):
    """A row of `days` of an options page, or of the overview, under plain names."""
    price = day.get("px")
    row = {
        "date": day.get("d"), "contract": day.get("sym"), "days_to_expiry": day.get("dte"), "price": price,
        "max_pain": day.get("mp"), "price_vs_max_pain_percent": _against(price, day.get("mp")),
        "gamma_flip": round(day["flip"], 4) if day.get("flip") else None,
        "gamma_regime": _gamma(price, day.get("flip")),
        "net_gex_usd": day.get("gex"),
        "atm_iv_percent": _percent(day.get("iv")), "hv_percent": _percent(day.get("hv")),
        "risk_reversal_25d_points": _percent(day.get("rr"), 2),
        "expected_range": [day.get("lo"), day.get("hi")],
    }
    if "pc" in day:
        row.update({
            "put_call_open_interest": day.get("pc"),
            "call_open_interest": day.get("coi"), "put_open_interest": day.get("poi"),
            "call_volume": day.get("cv"), "put_volume": day.get("pv"),
            "otm_call_premium_usd": day.get("pfc"), "otm_put_premium_usd": day.get("pfp"),
            "next_contract_share_of_open_interest_percent": _percent(day.get("nsh")),
        })
    return row


def _private(bucket, name):
    data = bucket.get(f"terminal/options/{name}.json")
    if not data:
        raise Refused("The options data is not uploaded yet; try again later.")
    return data


def options_overview(args, read, bucket, now):
    rows = []
    for item in _private(bucket, terminal.OPTIONS_OVERVIEW).get("markets") or []:
        row = {"market": item.get("t"), **_session(item)}
        row.update({"iv_percentile": item.get("iv_pct"), "rr_percentile": item.get("rr_pct"),
                    "sessions": item.get("n"), "price_change_percent": _percent(item.get("chg"), 2),
                    "call_open_interest_change": item.get("dcoi"), "put_open_interest_change": item.get("dpoi")})
        rows.append(row)
    return {"note": "The last settled session of the nearest contract of every market.", "markets": rows}


def options_market(args, read, bucket, now):
    code = _market(args)
    page = _private(bucket, code)
    days = page.get("days") or []
    if not days:
        raise Refused("The options data is not uploaded yet; try again later.")
    last = days[-1]
    answer = {"market": code, "history_since": page.get("since"), "sessions": len(days), "last": _session(last)}
    answer["last"].update({"iv_percentile": last.get("iv_pct"), "rr_percentile": last.get("rr_pct"),
                           "next_contract_atm_iv_percent": _percent(last.get("iv2"))})
    answer["last"].update(_walls((page.get("profile") or {}).get(last["d"])))
    after = page.get("next") or {}
    marks = (after.get("marks") or {}).get(last["d"])
    if marks:
        answer["next_contract"] = {
            "contract": after.get("sym"), "days_to_expiry": after.get("dte"),
            "share_of_open_interest_percent": _percent(after.get("share")),
            "price": marks.get("px"), "max_pain": marks.get("mp"),
            "gamma_flip": round(marks["flip"], 4) if marks.get("flip") else None,
            "net_gex_usd": marks.get("gex"), "expected_range": [marks.get("lo"), marks.get("hi")],
            **_walls((after.get("profile") or {}).get(last["d"]))}
    term = page.get("term") or {}
    if term:
        dates = sorted(term)
        answer["iv_curve_by_contract_percent"] = {
            date: {symbol: _percent(iv) for symbol, iv in term[date]} for date in (dates[0], dates[-1])}
    smile = (page.get("smile") or {}).get(last["d"])
    if smile and len(smile) == 4:
        answer["iv_smile_percent"] = {
            name: {"strike": strike, "iv": _percent(iv)}
            for name, (strike, iv) in zip(("put_10_delta", "put_25_delta", "call_25_delta", "call_10_delta"), smile)}
    answer["history"] = [_session(day) for day in days[-SESSIONS:]]
    answer["note"] = ("Walls are the strikes with the largest positive (call) and negative (put) GEX of the "
                      "contract. Premium is counted out of the money only. Rows of history before a roll "
                      "belong to the contract named in them.")
    return answer


def calendar(args, read, bucket, now):
    lang, raw = _lang(args), matrix.load(read, CALENDAR)
    # As on the page: a file past its valid_until is no schedule.
    if not matrix.shown(raw, "calendar", now.date()) or not isinstance(raw.get("events"), list):
        raise Refused("The calendar is not available right now; try again in a few minutes.")
    events = [{"at": item.get("at"), "title": _text(item.get("title"), lang), "concerns": _text(item.get("asset"), lang)}
              for item in raw["events"]
              if isinstance(item, dict) and isinstance(item.get("at"), str) and item["at"] >= sub._stamp(now)]
    return {"as_of": sub._stamp(now), "report_date": raw.get("report_date"), "valid_until": raw.get("valid_until"),
            "events": sorted(events, key=lambda item: item["at"])}


def _ng_date(value):
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _ng_stamp(value):
    try:
        stamp = dt.datetime.fromisoformat(value)
        return stamp if stamp.tzinfo else None
    except (TypeError, ValueError):
        return None


def _ng_fresh(day, now):
    return day is not None and day <= now.date() and (
        now - dt.datetime.combine(day, dt.time(23, 59, 59), dt.timezone.utc)
    ) <= dt.timedelta(days=6)


def _ng_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _ng_positive(value):
    return _ng_number(value) and value > 0


def _ng_levels(cme, price, spread, moex):
    rows = []

    def add(name, value, **fields):
        rows.append({"name": name, "cme": round(value, 3),
                     "moex": round(value + spread, 3) if spread is not None else None, **fields})

    for kind, label in (("call_walls", "Call wall"), ("put_walls", "Put wall")):
        walls = [wall for wall in (cme.get(kind) or []) if isinstance(wall, list) and len(wall) == 2
                 and _ng_positive(wall[0])]
        for i, (strike, oi) in enumerate(walls, 1):
            add(f"{label} #{i}" if len(walls) > 1 else label, strike, open_interest=oi)
    if _ng_positive(cme.get("gamma_flip")):
        add("Gamma flip", cme["gamma_flip"])
    if _ng_positive(cme.get("max_pain")):
        add("Max Pain", cme["max_pain"])
    if _ng_number(cme.get("em_1s")) and cme["em_1s"] >= 0:
        add("+1σ", price + cme["em_1s"])
        add("−1σ", max(0.05, price - cme["em_1s"]))
    rows.sort(key=lambda row: row["cme"], reverse=True)
    if spread is None:
        return rows, None

    def distance(wall):
        points = round(abs(wall["moex"] - moex["price"]), 3)
        found = {"name": wall["name"], "moex": wall["moex"], "points": points}
        if _ng_positive(moex.get("minstep")) and _ng_positive(moex.get("stepprice")):
            ticks = points / moex["minstep"]
            found.update(ticks=round(ticks, 2), rub_per_contract=round(ticks * moex["stepprice"], 2))
        return found

    upper, lower = None, None
    for wall in rows:
        if "open_interest" not in wall:
            continue
        delta = wall["moex"] - moex["price"]
        if abs(delta) <= 1e-9:
            return rows, {"at": distance(wall)}
        if delta > 0:
            upper = wall
        elif lower is None:
            lower = wall
    return rows, {side: distance(wall) for side, wall in (("above", upper), ("below", lower)) if wall}


def _ng_basis_kind(source, price_time, settle_time):
    if source != "settle_candle":
        return "unaligned"
    close, target = _ng_stamp(price_time), _ng_stamp(settle_time)
    if close is None or target is None or close > target:
        return "unknown_candle_time"
    return "exact" if close == target else "earlier_candle"


def _ng_history(read, report):
    try:
        raw = json.loads(read(NG_HISTORY) or "")
    except ValueError:
        return None
    if not isinstance(raw, list):
        return None
    days = {}
    for row in raw:
        if not isinstance(row, dict) or not _ng_number(row.get("basis")):
            continue
        day = _ng_date(row.get("date"))
        if day and day <= report:
            days[day] = {key: row.get(key) for key in (
                "date", "cme", "moex", "basis", "source", "price_time", "settle_time", "cme_price", "moex_price"
            )}
            days[day]["kind"] = _ng_basis_kind(row.get("source"), row.get("price_time"), row.get("settle_time"))
    return days


def ng_moex(args, read, bucket, now):
    days = args.get("history_days", 0)
    if type(days) is float and days.is_integer():
        days = int(days)
    if type(days) is not int or not 0 <= days <= NG_HISTORY_DAYS:
        raise Refused("history_days must be an integer from 0 to 120.")
    snapshot = matrix.load(read, NG_BRIDGE)
    report = _ng_date(snapshot.get("report_date")) if snapshot else None
    if not report:
        raise Refused(_text({"ru": "Снимок NG ↔ MOEX недоступен.", "en": "The NG/MOEX snapshot is unavailable."}, _lang(args)))
    cme, moex = (snapshot.get(leg) for leg in ("cme", "moex"))
    cme = cme if isinstance(cme, dict) else {}
    moex = moex if isinstance(moex, dict) else {}
    try:
        _pair(snapshot)
        compatible = True
    except (KeyError, TypeError, ValueError):
        compatible = False
    cme_price, moex_price = cme.get("settle"), moex.get("price")
    quote_day = _ng_date(moex.get("quote_date"))
    quote_stale = bool(moex.get("cached") or (moex.get("quote_date") and (
        not _ng_fresh(quote_day, now) or quote_day < report
    )))
    reason = ("stale_snapshot" if not _ng_fresh(report, now) else
              "missing_cme_price" if not _ng_positive(cme_price) else
              "missing_moex_price" if not _ng_positive(moex_price) else
              "incompatible_pair" if not compatible else "stale_moex_quote" if quote_stale else None)
    spread = moex_price - cme_price if reason is None else None
    expiry = _ng_date(moex.get("last_trade_date"))
    dte = cme.get("dte")
    near_roll = bool((expiry and (expiry - now.date()).days <= 5)
                     or (_ng_number(dte) and dte - (now.date() - report).days <= 5))
    quote_time = moex.get("price_time")
    if not quote_time and quote_day and moex.get("quote_time"):
        quote_time = f"{quote_day}T{moex['quote_time']}+03:00"
    answer = {
        "as_of": sub._stamp(now), "report_date": report.isoformat(), "mode": "snapshot",
        "pair": {"cme": cme.get("symbol"), "moex": moex.get("symbol"), "compatible": compatible,
                 "near_roll": near_roll, "cme_dte_at_report": dte, "moex_last_trade_date": moex.get("last_trade_date")},
        "cme_quote": {"price": cme_price, "source": cme.get("price_type"),
                      "date": report.isoformat()},
        "moex_quote": {"price": moex_price, "source": moex.get("price_source") or moex.get("price_type"),
                       "date": moex.get("quote_date"), "time": quote_time, "stale": quote_stale,
                       "minstep": moex.get("minstep"), "stepprice_rub": moex.get("stepprice")},
        "conversion_spread_points": round(spread, 3) if spread is not None else None,
        "conversion_unavailable_reason": reason,
    }
    if cme.get("price_type") == "settle":
        answer["cme_quote"]["time"] = dt.datetime.combine(
            report, dt.time(14, 30), ZoneInfo("America/New_York")
        ).isoformat()
    if _ng_fresh(report, now) and _ng_positive(cme_price):
        answer["levels"], answer["nearest_walls"] = _ng_levels(cme, cme_price, spread, moex)
    else:
        answer.update(levels=[], nearest_walls=None)

    basis = None
    if compatible and _ng_fresh(report, now) and cme.get("price_type") == "settle" and _ng_positive(cme_price):
        close, target = moex.get("settle_close_time"), moex.get("settle_time")
        if (moex.get("settle_source") == "settle_candle" and moex.get("settle_symbol") == moex.get("symbol")
                and _ng_positive(moex.get("settle_close")) and _ng_stamp(close)):
            basis = {"points": round(moex["settle_close"] - cme_price, 3), "moex_price": moex["settle_close"],
                     "moex_symbol": moex["settle_symbol"], "source": moex["settle_source"],
                     "price_time": close, "settle_time": target, "kind": _ng_basis_kind("settle_candle", close, target)}
        elif spread is not None:
            basis = {"points": round(spread, 3), "moex_price": moex_price, "moex_symbol": moex["symbol"],
                     "source": answer["moex_quote"]["source"], "price_time": quote_time, "kind": "unaligned"}
    answer["settle_reference"] = basis
    history = _ng_history(read, report)
    if days:
        answer["basis_history"] = None if history is None else [
            history[day] for day in sorted(history) if (report - day).days < days
        ]
    exact = [history[day]["basis"] for day in sorted(history or {}) if day < report
             and history[day]["kind"] == "exact" and history[day]["cme"] == cme.get("symbol")
             and history[day]["moex"] == moex.get("symbol")][-20:] if compatible else []
    median = round(statistics.median(exact), 4) if len(exact) == 20 else None
    answer["settle_norm"] = {"observations": len(exact), "median_points": median,
                             "delta_points": round(basis["points"] - median, 4)
                             if median is not None and basis and basis["kind"] == "exact" else None}
    return answer


RUN = {"market_state": market_state, "market": market, "week_dynamics": week_dynamics,
       "options_overview": options_overview, "options_market": options_market, "calendar": calendar,
       "ng_moex": ng_moex}
# Tools that read the subscribers' files.
PRIVATE = ("options_overview", "options_market")


def _words(text, failed=False):
    return {"content": [{"type": "text", "text": text}], "isError": failed}


def call(name, args, user_id, source, now, bucket, subscriptions, secret, read=fetch):
    """The answer of `tools/call`: the tool's data as JSON text, or words about why there is none."""
    if name not in RUN or not isinstance(args, dict):
        return _words("Unknown tool or arguments.", True)
    if not terminal.access(subscriptions(user_id))["active"]:
        return _words("The subscription is not active. It is renewed in the Telegram bot; "
                      "the key works again once it is.", True)
    try:
        # What cannot be answered takes nothing from the day.
        data = RUN[name](args, read, bucket, now)
    except Refused as refused:
        return _words(str(refused), True)
    if not terminal.spend(bucket, secret, user_id, source, now, kind="agent-", limit=DAILY_CALLS):
        return _words(f"Today's {DAILY_CALLS} requests are used up. They open again tomorrow (UTC).", True)
    return _words(json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def answer(message, run):
    """The JSON-RPC answer to a request of a signed-in agent; `run(name, args)` calls a tool."""
    method, params = message.get("method"), message.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"result": {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}, "prompts": {}},
            "serverInfo": {"name": "investrolog-datamatrix", "title": "InvestroLog × DataMatrix", "version": "1"},
            "instructions": INSTRUCTIONS}}
    if method == "ping":
        return {"result": {}}
    if method == "tools/list":
        return {"result": {"tools": [
            {"name": name, "description": about,
             "inputSchema": {"type": "object", "properties": fields, "required": list(required)},
             "annotations": {"readOnlyHint": True}}
            for name, about, fields, required in TOOLS]}}
    if method == "tools/call":
        return {"result": run(params.get("name"), params.get("arguments") or {})}
    if method == "prompts/list":
        return {"result": {"prompts": [PROMPT]}}
    if method == "prompts/get":
        code = (params.get("arguments") or {}).get("market")
        if params.get("name") != PROMPT["name"] or code not in terminal.OPTIONS_MARKETS:
            return {"error": {"code": -32602, "message": "Unknown prompt or market"}}
        return {"result": {"description": PROMPT["description"], "messages": [
            {"role": "user", "content": {"type": "text", "text": PROMPT_TEXT.format(market=code)}}]}}
    return {"error": {"code": -32601, "message": "Method not found"}}


def _reply(status, body=None):
    headers = {"Content-Type": "application/json", "Cache-Control": "no-store"}
    return {"statusCode": status, "headers": headers, "body": "" if body is None else json.dumps(body, ensure_ascii=False)}


def _error(status, code, text, ident=None):
    return _reply(status, {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": text}})


def handler(event, context):
    now = dt.datetime.now(dt.timezone.utc)
    if event.get("httpMethod") != "POST":
        # No stream from the server to the client is offered.
        return {**_error(405, -32600, "POST only"), "headers": {"Allow": "POST", "Content-Type": "application/json"}}
    held = sub._header(event, "authorization")
    key = held[7:].strip() if held[:7].lower() == "bearer " else (event.get("queryStringParameters") or {}).get("key", "")
    secret = os.environ["SESSION_SECRET"]
    found = terminal.read_agent_key(secret, key)
    try:
        raw = event.get("body") or ""
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        message = json.loads(raw)
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            raise ValueError
    except ValueError:
        return _error(400, -32700, "One JSON-RPC 2.0 message is expected")
    ident = message.get("id")
    try:
        bucket = sub.Bucket(os.environ["SUBSCRIBERS_BUCKET"], context.token["access_token"])
        kept = terminal.agent_key(bucket, secret, found[0]) if found else None
        if not kept or kept["id"] != found[1]:
            return _error(401, -32001, "The key is not valid. Make a new one at investrolog.pro/terminal/", ident)
        if "method" not in message or "id" not in message:
            # A notification or an answer of the client: nothing to say back.
            return _reply(202)

        def run(name, args):
            source = ((event.get("requestContext") or {}).get("identity") or {}).get("sourceIp", "")
            return call(name, args, found[0], source, now, bucket,
                        lambda user_id: terminal.ask_bot(os.environ["BOT_API_URL"], os.environ["SITE_SHARED_SECRET"], user_id),
                        secret)

        return _reply(200, {"jsonrpc": "2.0", "id": ident, **answer(message, run)})
    except (OSError, http.client.HTTPException, ValueError, KeyError) as error:
        # No Telegram id in the log: only the kind of failure.
        print(f"mcp failed: {type(error).__name__}")
        return _error(502, -32603, "Temporarily unavailable; try again", ident)
