"""Attach forecasts and NYMEX futures returns to official EIA release times."""
import datetime as dt
import json
import math
import sys

from update_macro import EVENTS
from update_radar import OUTPUT, fetch
from update_reactions import MINUTE, candles, login


def forecasts(stamps):
    start = stamps[0][:10]
    end = dt.date.fromisoformat(stamps[-1][:10]) + dt.timedelta(days=1)
    url = f"{EVENTS}?from={start}T00:00:00.000Z&to={end}T00:00:00.000Z&countries=US"
    rows = json.loads(fetch(url, headers={"Origin": "https://ru.tradingview.com"}))["result"]
    result = {}
    for row in rows:
        if row.get("ticker") != "ECONOMICS:USNGSC" or row.get("country") != "US":
            continue
        if row.get("scale") != "B" or row.get("unit") != "cf":
            continue
        at = dt.datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
        value = row.get("forecast")
        if type(value) in (float, int) and math.isfinite(value):
            result[at] = value if at not in result else None
    return result


def gas_move(token, release):
    times = [release + i * MINUTE for i in range(-5, 30, 5)]

    def closes(symbol):
        bars = candles(token, symbol + "@XNYM", release, 5, 5)
        if all(t in bars for t in times):
            return [float(bars[t]["close"]["value"]) for t in times]

    series = closes("NG")
    if not series:
        return None
    # Match all seven closes to identify the delivery month across contract rolls.
    for offset in (1, 2):
        year, month = divmod(release.month - 1 + offset, 12)
        symbol = f"NG{'FGHJKMNQUVXZ'[month]}{(release.year + year) % 100:02d}"
        if closes(symbol) == series:
            return {"symbol": symbol, "moves": [
                round(100 * (series[i] / series[0] - 1), 4) for i in (1, 3, 6)
            ]}


def main():
    gas = json.loads((OUTPUT / "gas.json").read_text())
    path = OUTPUT / "gas-context.json"
    prior = json.loads(path.read_text()) if path.exists() else {}
    stamps = gas["releases"] + [gas["next"]]
    now = dt.datetime.now(dt.timezone.utc)
    failed = False
    try:
        outlook = forecasts(stamps)
    except Exception as exc:
        print("EIA forecasts:", type(exc).__name__, file=sys.stderr)
        outlook = {}
        failed = True

    token = None
    archive = {}
    for stamp in stamps:
        at = dt.datetime.fromisoformat(stamp).astimezone(dt.timezone.utc)
        point = archive[stamp] = prior.get(stamp, {})
        if outlook.get(at) is not None and (now < at or "forecast" not in point):
            point["forecast"] = outlook[at]
        if now < at + 31 * MINUTE or "moves" in point:
            continue
        try:
            token = token or login()
            move = gas_move(token, at)
            if move:
                point.update(move)
        except Exception as exc:
            print(stamp, "NG:", type(exc).__name__, file=sys.stderr)
            failed = True
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(archive, allow_nan=False, indent=2) + "\n")
    temp.replace(path)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
