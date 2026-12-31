"""Publish derived GC/SI reactions and dollar futures moves around official releases."""
import datetime as dt
import json
import math
import os
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from update_radar import OUTPUT, require

API = "https://api.finam.ru/v1/"
MINUTE = dt.timedelta(minutes=1)


def request(path, *, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = token
    req = Request(API + path, json.dumps(body).encode() if body else None, headers)
    with urlopen(req, timeout=12) as response:
        return json.load(response)


def login():
    secret = os.environ["FINAM_RADAR_READ_TOKEN"].strip()
    token = request("sessions", body={"secret": secret})["token"]
    details = request("sessions/details", body={"token": token})
    require(details.get("readonly") is True, "Expected a read-only session")
    return token


def candles(token, instrument, release, step, lookback):
    start = release - lookback * MINUTE
    end = release + 30 * MINUTE
    params = urlencode({
        "timeframe": f"TIME_FRAME_M{step}",
        "interval.start_time": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "interval.end_time": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    bars = request(f"instruments/{instrument}/bars?{params}", token=token)
    points = {}
    for bar in bars.get("bars", []):
        at = dt.datetime.fromisoformat(bar["timestamp"].replace("Z", "+00:00"))
        if start <= at < end:
            close = float(bar["close"]["value"])
            require(math.isfinite(close) and close > 0 and at not in points, "Invalid bar")
            points[at] = bar
    return points


def prices(token, symbol, release, step):
    # Timestamps are bar opens. The baseline closes just before publication.
    bars = candles(token, f"{symbol}@XCEC", release, step, step)
    return {at: float(bar["close"]["value"]) for at, bar in bars.items()}


def window_stats(bars):
    """Approximate VWAP and Chaikin money flow for one half-hour."""
    total = weighted = flow = 0.0
    for bar in bars:
        high, low, close, volume = (float(bar[k]["value"]) for k in ("high", "low", "close", "volume"))
        require(all(map(math.isfinite, (high, low, close, volume))) and
                0 < low <= close <= high and volume >= 0, "Invalid volume bar")
        total += volume
        weighted += volume * (high + low + close) / 3
        if high > low:
            flow += volume * (2 * close - high - low) / (high - low)
    require(total > 0, "Empty volume window")
    return {
        "vsVwap": round(100 * (close / (weighted / total) - 1), 4),
        "flow": round(100 * flow / total, 2),
    }


def metal_context(bars, release):
    times = [release + i * MINUTE for i in range(-30, 30, 5)]
    if not all(t in bars for t in times):
        return None
    rows = [bars[t] for t in times]
    return {"before": window_stats(rows[:6]), "after": window_stats(rows[6:])}


def dollar_move(bars, release):
    start = bars.get(release - 5 * MINUTE)
    end = bars.get(release + 25 * MINUTE)
    if not start or not end:
        return None
    return round(100 * (float(end["close"]["value"]) / float(start["close"]["value"]) - 1), 4)


def update_context(point, release, now, token, *, keys=("gc", "si", "dx")):
    # Retry gaps for two days after publication.
    context = point.setdefault("context", {})
    failures = 0
    instruments = {"gc": "GC@XCEC", "si": "SI@XCEC", "dx": "INDUSDX@IFUS"}
    for key in keys:
        instrument = instruments[key]
        if key in context and (context[key] is not None or now - release > dt.timedelta(days=2)):
            continue
        if not token:
            token = login()
        try:
            if key == "dx":
                context[key] = dollar_move(candles(token, instrument, release, 5, 5), release)
            else:
                context[key] = metal_context(candles(token, instrument, release, 5, 30), release)
        except Exception as exc:
            print(f"{instrument} context: {type(exc).__name__}", file=sys.stderr)
            failures += 1
    return failures, token


def reaction(release, gold, silver, step=1):
    times = [release + i * MINUTE for i in range(-step, 30, step)]
    if not all(t in gold and t in silver for t in times):
        return None

    def changes(series):
        return [round(100 * (series[t] / series[times[0]] - 1), 4) for t in times]

    return {
        "step": step,
        "gc": changes(gold), "si": changes(silver),
        "ratio": [round(gold[t] / silver[t], 5) for t in times],
    }


def refresh(calendar, archive, now, token=None):
    failures = 0
    for code, schedule in calendar.items():
        releases = sorted(set(schedule.get("recent", []) + schedule["values"]))
        due = [at for at in releases if dt.datetime.fromisoformat(at) + 31 * MINUTE <= now]
        history = archive.setdefault(code, {})
        for at in reversed(due[-13:]):
            release = dt.datetime.fromisoformat(at).astimezone(dt.timezone.utc)
            # PMI is at 01:30 UTC. Monday in China is already the new COMEX
            # session even though it is still Sunday evening in New York.
            if release.weekday() >= 5:
                history[at] = {"closed": True}
                continue
            point = history.get(at) or {}
            if point.get("gc"):
                continue
            if at in history and now - release > dt.timedelta(days=2):
                continue
            if not token:
                token = login()
            try:
                for step in (1, 5):
                    gold = prices(token, "GC", release, step)
                    silver = prices(token, "SI", release, step)
                    pair = reaction(release, gold, silver, step)
                    if pair:
                        point.update(pair)
                        break
                history[at] = point or None
                if not pair and now - release <= dt.timedelta(days=2):
                    failures += 1
                    print(f"{code} {at}: incomplete minute bars", file=sys.stderr)
            except Exception as exc:
                # Never print responses, headers or exception messages with credentials.
                print(f"{code} {at}: {type(exc).__name__}", file=sys.stderr)
                failures += 1
                if failures >= 5:
                    return failures
        if due:
            # Collect DXY for the full 13-release history and VWAP/flow windows for the latest release.
            for at in reversed(due[-13:]):
                point = history.get(at) or {}
                if point.get("closed"):
                    continue
                release = dt.datetime.fromisoformat(at).astimezone(dt.timezone.utc)
                keys = ("gc", "si", "dx") if at == due[-1] else ("dx",)
                failed, token = update_context(point, release, now, token, keys=keys)
                failures += failed
                if point:
                    history[at] = point
            archive[code] = {at: history[at] for at in due[-13:] if at in history}
    return failures


def main():
    path = OUTPUT / "reactions.json"
    calendar = json.loads((OUTPUT / "macro.json").read_text())["calendar"]
    archive = json.loads(path.read_text()) if path.exists() else {}
    try:
        # Manual runs verify the repository secret even between releases.
        token = login() if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch" else None
        failures = refresh(calendar, archive, dt.datetime.now(dt.timezone.utc), token)
    except Exception as exc:
        print(f"Finam: check FINAM_RADAR_READ_TOKEN (read-only) and service availability ({type(exc).__name__})",
              file=sys.stderr)
        return 1
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(archive, allow_nan=False, separators=(",", ":")) + "\n")
    temp.replace(path)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
