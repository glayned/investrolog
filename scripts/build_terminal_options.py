"""Build the subscribers' options page of a market from the options database.

`update_matrix_options.py` calls this while the database is open and uploads
the result to the private bucket of the site, `terminal/options/<TICKER>.json`.
The file is given out by `terminal_function.py` to signed-in subscribers
only: nothing here is written to the repository.

    days     one row per session, the front contract (same rule as the public
             Options layer): price, Max Pain, gamma flip, Net GEX, IV, HV,
             risk reversal, expected move, put/call ratio and totals
    profile  open interest and volume by strike of the current front
             contract for every session it has: [call OI, put OI, call
             volume, put volume]
    marks    price, Max Pain, gamma flip and expected range of that contract on
             those sessions, for the strike ladder
"""

import sqlite3

import update_matrix_options as layers

# Markets with a page. The function refuses any other code.
TICKERS = ("NG", "CL", "GC", "SI", "CC", "KC")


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


def build(db, ticker):
    held = held_sessions(db, ticker)
    rows = db.execute(
        "SELECT * FROM daily_metrics WHERE substr(symbol, 1, length(symbol) - 3) = ? "
        "AND dte >= ? AND atm_iv > 0 ORDER BY date, dte", (ticker, layers.MIN_DTE)).fetchall()
    front = {}
    for row in rows:
        if row["date"] not in held:
            front.setdefault(row["date"], row)
    if len(front) < 2:
        return None
    days = []
    for date, row in front.items():
        days.append({
            "d": date, "sym": row["symbol"], "dte": row["dte"], "exp": row["expiration_date"],
            "px": row["settle_price"] or row["futures_price"],
            "mp": row["max_pain"],
            # An unreliable flip is not shown, as in the public layer.
            "flip": row["flip_strike"] if row["flip_quality"] == "ok" else None,
            "gex": _round(row["net_gex"], 0),
            "iv": _round(row["atm_iv"]),
            "hv": _round(layers.realised_vol(db, row["symbol"], date)),
            "rr": _round(row["rr_25"]),
            "em": _round(row["expected_move"], 4),
            "lo": _round(row["em_lower"], 4), "hi": _round(row["em_upper"], 4),
            "pc": _round(row["pc_oi_ratio"], 4),
            "coi": row["total_calls_oi"], "poi": row["total_puts_oi"],
        })
    last = days[-1]
    last["iv_pct"] = layers.percentile([day["iv"] for day in days], last["iv"])
    skews = [day["rr"] for day in days if day["rr"] is not None]
    last["rr_pct"] = layers.percentile(skews, last["rr"]) if last["rr"] is not None else None

    profile = {}
    for row in db.execute(
            "SELECT date, strike, option_type, open_interest, volume FROM oi_history "
            "WHERE symbol = ? ORDER BY date, strike", (last["sym"],)):
        if row["date"] in held:
            continue
        strike = profile.setdefault(row["date"], {}).setdefault(f'{row["strike"]:g}', [0, 0, 0, 0])
        side = 0 if row["option_type"].lower().startswith("c") else 1
        strike[side] += row["open_interest"] or 0
        strike[side + 2] += row["volume"] or 0
    # The contract's own levels on each of those days: before it became the
    # front one, the row in `days` belongs to another contract.
    marks = {
        row["date"]: {
            "px": row["settle_price"] or row["futures_price"],
            "mp": row["max_pain"],
            "flip": row["flip_strike"] if row["flip_quality"] == "ok" else None,
            "lo": _round(row["em_lower"], 4),
            "hi": _round(row["em_upper"], 4),
        }
        for row in db.execute("SELECT * FROM daily_metrics WHERE symbol = ? ORDER BY date", (last["sym"],))
        if row["date"] not in held
    }
    return {"ticker": ticker, "sym": last["sym"], "since": days[0]["d"], "days": days, "profile": profile,
            "marks": marks}
