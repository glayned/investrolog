"""Build the subscribers' options page of a market from the options database.

`update_matrix_options.py` calls this while the database is open and uploads
the result to the private bucket of the site, `terminal/options/<TICKER>.json`.
The file is given out by `terminal_function.py` to signed-in subscribers
only: nothing here is written to the repository.

    days     one row per session, the front contract (same rule as the public
             Options layer): price, Max Pain, gamma flip, Net GEX, IV, IV of
             the next contract, HV, risk reversal, expected move, put/call
             ratio and totals, premium turned over out of the money and the
             share of the open interest held in the next contract
    profile  the current front contract by strike for every session it has:
             [call OI, put OI, call volume, put volume, GEX in thousands]
    marks    price, Max Pain, gamma flip, Net GEX and expected range of that
             contract on those sessions, for the strike ladder
    next     the contract after it: code, days to expiry, its share of the
             open interest of the two, and its own `profile` and `marks`

`overview` puts the last session of every market into one more private file,
`terminal/options/ALL.json`, for the first screen of the section.
"""

import json
import sqlite3

import update_matrix_options as layers

# Markets with a page. The function refuses any other code.
TICKERS = ("NG", "CL", "GC", "SI", "CC", "KC")
# Sessions with the IV curve of the nearest contracts: the last one and a week back.
TERM_SESSIONS = 6
# The key of the overview of all markets, next to their pages.
OVERVIEW = "ALL"


def key(ticker):
    return f"terminal/options/{ticker}.json"


def _round(value, digits=6):
    return None if value is None else round(value, digits)


def held_sessions(db, ticker):
    """Sessions the Terminal has not published: their open interest is the
    previous session's until the exchange confirms it."""
    try:
        return {row[0] for row in db.execute(
            "SELECT session_date FROM publications WHERE family = ? AND channel = 'morning' "
            "AND status LIKE 'held%'", (ticker,))}
    except sqlite3.OperationalError:  # a database from before the table
        return set()


def _profile(db, symbol, held):
    """{session: {strike: [call OI, put OI, call volume, put volume, GEX in thousands]}} of a contract."""
    profile = {}
    for row in db.execute(
            "SELECT date, strike, option_type, open_interest, volume, gamma_model FROM oi_history "
            "WHERE symbol = ? ORDER BY date, strike", (symbol,)):
        if row["date"] in held:
            continue
        strike = profile.setdefault(row["date"], {}).setdefault(f'{row["strike"]:g}', [0, 0, 0, 0, 0])
        side = 0 if row["option_type"].lower().startswith("c") else 1
        strike[side] += row["open_interest"] or 0
        strike[side + 2] += row["volume"] or 0
        # Dealers are taken long calls and short puts, as in Net GEX.
        strike[4] += (1 - 2 * side) * (row["gamma_model"] or 0) * (row["open_interest"] or 0)
    # Net GEX of a session is the sum of these over the strikes times the square of
    # the price and a constant of the contract, read off the published totals.
    totals = {row["date"]: row for row in db.execute(
        "SELECT date, net_gex, settle_price, futures_price FROM daily_metrics WHERE symbol = ?", (symbol,))}
    square, scale = {}, []
    for date, strikes in profile.items():
        total, row = sum(strike[4] for strike in strikes.values()), totals.get(date)
        price = row and (row["settle_price"] or row["futures_price"])
        square[date] = price * price if price else 0
        if price and row["net_gex"] and abs(total) > 1e-9:
            scale.append(row["net_gex"] / (total * square[date]))
    constant = sorted(scale)[len(scale) // 2] if scale else 0
    for date, strikes in profile.items():
        for strike in strikes.values():
            strike[4] = round(strike[4] * square[date] * constant / 1000)
        # A strike nobody holds or traded carries nothing to draw.
        profile[date] = {key: strike for key, strike in strikes.items() if any(strike[:4])}
    return profile


def _marks(db, symbol, held):
    return {
        row["date"]: {
            "px": row["settle_price"] or row["futures_price"],
            "mp": row["max_pain"],
            "flip": row["flip_strike"] if row["flip_quality"] == "ok" else None,
            "gex": _round(row["net_gex"], 0),
            "lo": _round(row["em_lower"], 4),
            "hi": _round(row["em_upper"], 4),
        }
        for row in db.execute("SELECT * FROM daily_metrics WHERE symbol = ? ORDER BY date", (symbol,))
        if row["date"] not in held
    }


def _next_iv(row, after, nearest):
    """ATM IV of the contract after the front one of a session."""
    if after is not None:
        return after["atm_iv"]
    # The Terminal did not always keep a row of the second contract, but the row of
    # the first has the IV of the nearest contracts: a curve, or the first two.
    columns = row.keys()
    try:
        points = json.loads(row["iv_term_curve"])["points"] if "iv_term_curve" in columns else []
        place = [point["symbol"] for point in points].index(row["symbol"])
        return row["atm_iv"] + points[place + 1]["iv"] - points[place]["iv"]
    except (TypeError, ValueError, KeyError, IndexError):
        pass
    if row["symbol"] != nearest or "iv_term_next" not in columns:
        return None
    if row["iv_term_next"] is None or row["iv_term_front"] is None:
        return None
    return row["atm_iv"] + row["iv_term_next"] - row["iv_term_front"]


SMILE = (("p", -0.10), ("p", -0.25), ("c", 0.25), ("c", 0.10))


def _smile(db, symbol, date):
    try:
        rows = db.execute(
            "SELECT option_type, strike, iv_ladder, delta_model FROM oi_history WHERE symbol = ? AND date = ? "
            "AND iv_ladder > 0 AND delta_model IS NOT NULL", (symbol, date)).fetchall()
    except sqlite3.OperationalError:  # a database from before the smoothed IV
        return None
    wings = []
    for side, delta in SMILE:
        near = min((row for row in rows if row["option_type"].lower().startswith(side)),
                   key=lambda row: abs(row["delta_model"] - delta), default=None)
        if near is None or abs(near["delta_model"] - delta) > 0.05:
            return None
        wings.append([near["strike"], _round(near["iv_ladder"])])
    return wings


# Dollars per one point of the option price.
POINT = {"NG": 10000, "CL": 1000, "GC": 100, "SI": 5000, "CC": 10, "KC": 375}


def _premium(db, ticker, row):
    """Volume times price over the strikes beyond the futures price. Deep in-the-money
    trades are left out: they are legs of spreads and conversions, and one such
    trade outweighs the rest of the session."""
    price = row["settle_price"] or row["futures_price"]
    if not price or ticker not in POINT:
        return None, None
    try:
        calls, puts, count = db.execute(
            "SELECT SUM(CASE WHEN lower(substr(option_type, 1, 1)) = 'c' AND strike >= :px THEN volume * premium END), "
            "SUM(CASE WHEN lower(substr(option_type, 1, 1)) = 'p' AND strike <= :px THEN volume * premium END), COUNT(*) "
            "FROM oi_history WHERE symbol = :sym AND date = :date AND volume > 0 AND premium > 0",
            {"px": price, "sym": row["symbol"], "date": row["date"]}).fetchone()
    except sqlite3.OperationalError:  # a database from before the option prices
        return None, None
    if not count:
        return None, None
    return _round((calls or 0) * POINT[ticker], 0), _round((puts or 0) * POINT[ticker], 0)


def _next_share(row, after):
    if after is None:
        return None
    interest = (after["total_calls_oi"] or 0) + (after["total_puts_oi"] or 0)
    both = interest + (row["total_calls_oi"] or 0) + (row["total_puts_oi"] or 0)
    return _round(interest / both, 4) if both else None


def build(db, ticker):
    held = held_sessions(db, ticker)
    rows = db.execute(
        "SELECT * FROM daily_metrics WHERE substr(symbol, 1, length(symbol) - 3) = ? "
        "AND dte >= ? AND atm_iv > 0 ORDER BY date, dte", (ticker, layers.MIN_DTE)).fetchall()
    front, following = {}, {}
    for row in rows:
        if row["date"] in held:
            continue
        if row["date"] not in front:
            front[row["date"]] = row
        else:
            following.setdefault(row["date"], row)
    if len(front) < 2:
        return None
    nearest = {}
    for date, symbol in db.execute(
            "SELECT date, symbol FROM daily_metrics WHERE substr(symbol, 1, length(symbol) - 3) = ? "
            "ORDER BY date, dte", (ticker,)):
        nearest.setdefault(date, symbol)
    days = []
    for date, row in front.items():
        flow = _premium(db, ticker, row)
        days.append({
            "d": date, "sym": row["symbol"], "dte": row["dte"], "exp": row["expiration_date"],
            "px": row["settle_price"] or row["futures_price"],
            "mp": row["max_pain"],
            # An unreliable flip is not shown, as in the public layer.
            "flip": row["flip_strike"] if row["flip_quality"] == "ok" else None,
            "gex": _round(row["net_gex"], 0),
            "iv": _round(row["atm_iv"]),
            # ATM IV of the next contract, for the term structure.
            "iv2": _round(_next_iv(row, following.get(date), nearest.get(date))),
            "hv": _round(layers.realised_vol(db, row["symbol"], date)),
            "rr": _round(row["rr_25"]),
            "em": _round(row["expected_move"], 4),
            "lo": _round(row["em_lower"], 4), "hi": _round(row["em_upper"], 4),
            "pc": _round(row["pc_oi_ratio"], 4),
            "coi": row["total_calls_oi"], "poi": row["total_puts_oi"],
            # The session's volume of calls and puts, for Put/Call by volume.
            "cv": row["total_calls_vol"] if "total_calls_vol" in row.keys() else None,
            "pv": row["total_puts_vol"] if "total_puts_vol" in row.keys() else None,
            # The premium turned over in the session in out-of-the-money calls and puts, in dollars.
            "pfc": flow[0], "pfp": flow[1],
            # The part of the open interest of the two contracts held in the next one, and its code.
            "nsh": _next_share(row, following.get(date)),
            "nsym": following[date]["symbol"] if date in following else None,
        })
    last = days[-1]
    last["iv_pct"] = layers.percentile([day["iv"] for day in days], last["iv"])
    skews = [day["rr"] for day in days if day["rr"] is not None]
    last["rr_pct"] = layers.percentile(skews, last["rr"]) if last["rr"] is not None else None

    page = {"ticker": ticker, "sym": last["sym"], "since": days[0]["d"], "days": days,
            # The contract's own levels on each of its days: before it became the
            # front one, the row in `days` belongs to another contract.
            "profile": _profile(db, last["sym"], held), "marks": _marks(db, last["sym"], held)}
    # The IV of the front contract and the two after it on the last sessions: the
    # curve of the page and the same curve a week (five sessions) before.
    term = {}
    for date in list(front)[-TERM_SESSIONS:]:
        try:
            points = json.loads(front[date]["iv_term_curve"])["points"]
            place = [point["symbol"] for point in points].index(front[date]["symbol"])
            term[date] = [[point["symbol"], _round(point["iv"])] for point in points[place:place + 3]]
        except (TypeError, ValueError, KeyError, IndexError):
            continue
        if len(term[date]) < 2:
            del term[date]
    if term:
        page["term"] = term
    # The smile of the front contract on the same sessions: the smoothed IV at the
    # strikes nearest to the 10 and 25 delta puts and calls, around the ATM IV.
    smile = {}
    for date in list(front)[-TERM_SESSIONS:]:
        wings = _smile(db, front[date]["symbol"], date)
        if wings:
            smile[date] = wings
    if smile:
        page["smile"] = smile
    after = following.get(last["d"])
    profile = _profile(db, after["symbol"], held) if after is not None else None
    if profile:
        interest = (after["total_calls_oi"] or 0) + (after["total_puts_oi"] or 0)
        both = interest + (last["coi"] or 0) + (last["poi"] or 0)
        page["next"] = {"sym": after["symbol"], "dte": after["dte"], "exp": after["expiration_date"],
                        # Its part of the open interest of the two contracts.
                        "share": _round(interest / both, 4) if both else None,
                        "profile": profile, "marks": _marks(db, after["symbol"], held)}
    return page


def overview(pages):
    """One row per market from the pages built in this run: the last session of
    the front contract, with the change on the session before it."""
    markets = []
    for page in pages:
        last, before = page["days"][-1], page["days"][-2]
        row = {name: last[name] for name in (
            "d", "sym", "dte", "px", "mp", "flip", "gex", "iv", "hv", "rr", "lo", "hi", "iv_pct", "rr_pct")}
        row["t"] = page["ticker"]
        # The sessions behind the percentiles.
        row["n"] = len(page["days"])
        # Over a roll the two sessions belong to different contracts and do not compare.
        same = before["sym"] == last["sym"]
        row["chg"] = _round(last["px"] / before["px"] - 1) if same and last["px"] and before["px"] else None
        for name in ("coi", "poi"):
            known = same and last[name] is not None and before[name] is not None
            row["d" + name] = last[name] - before[name] if known else None
        markets.append(row)
    return {"markets": markets}
