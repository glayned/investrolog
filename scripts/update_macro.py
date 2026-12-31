"""Monthly metal drivers. Refresh observations and release schedules independently."""
import calendar
import csv
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
import html
import json
import math
import re
import sys
from zoneinfo import ZoneInfo

from update_radar import EASTERN, OUTPUT, fetch, require

BLS = "https://www.bls.gov/schedule/news_release/bls.ics"
BEA = "https://www.bea.gov/news/schedule/ics/online-calendar-subscription.ics"
G17 = "https://www.federalreserve.gov/releases/g17/"
NBS = "https://www.stats.gov.cn/sj/zxfb/"
NBS_CALENDAR = "https://www.stats.gov.cn/english/PressRelease/ReleaseCalendar/"
CHINA = ZoneInfo("Asia/Shanghai")
EVENTS = "https://economic-calendar.tradingview.com/events"

# Same order as the official rows. No separate consensus for NBS components.
TICKERS = {
    "cpi": ("USCIRMM", "USIRMM", "USCIR", "USIRYY"),
    "nfp": ("USNFP", "USUR", "USAHE"),
    "pce": ("USCPCEPIMM", "USPCEPIMC", "USCPCEPIAC", "USPCEPIAC"),
    "ip": ("USIPMM", "USMPRMM", "USCU"),
    "pmi": ("CNBCOI",),
}

# FRED series, transformation. CPI month changes use seasonally adjusted
# indexes, year changes use the unadjusted CPI, consistent with BLS.
SERIES = {
    "cpi": [("CPILFESL", "mom"), ("CPIAUCSL", "mom"), ("CPILFENS", "yoy"), ("CPIAUCNS", "yoy")],
    "nfp": [("PAYEMS", "jobs"), ("UNRATE", "level"), ("CES0500000003", "mom")],
    "pce": [("PCEPILFE", "mom"), ("PCEPI", "mom"), ("PCEPILFE", "yoy"), ("PCEPI", "yoy")],
    "ip": [("INDPRO", "mom"), ("IPMANSICS", "mom"), ("TCU", "level")],
}


def month_before(month, count):
    year, index = divmod(month.year * 12 + month.month - 1 - count, 12)
    return dt.date(year, index + 1, 1)


def observation(rows, month, field, transform):
    def read(at):
        raw = rows.get(at, {}).get(field)
        if raw in (None, "", "."):
            return None
        value = Decimal(raw)
        require(value.is_finite() and value >= 0, f"Invalid {field}")
        return value
    value = read(month)
    if value is None:
        return None
    if transform != "level":
        previous = read(month_before(month, 12 if transform == "yoy" else 1))
        if previous is None:
            return None
        if transform == "jobs":
            return int(value - previous)  # PAYEMS is already in thousands.
        value = 100 * (value - previous) / previous
    return float(value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)) or 0.0


def us_data(rows, fields, today):
    month = max(day for day, row in rows.items()
                if day <= today and all(row[key] not in ("", ".", None) for key, _ in fields))
    points = []
    for offset in reversed(range(7)):
        at = month_before(month, offset)
        values = [observation(rows, at, key, change) for key, change in fields]
        points.append([at.isoformat(), *values])
    return points


def fred():
    keys = dict.fromkeys(key for series in SERIES.values() for key, _ in series)
    raw = fetch("https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + ",".join(keys))
    records = csv.DictReader(raw.decode("utf-8-sig").splitlines())
    return {dt.date.fromisoformat(row["observation_date"]): row for row in records}


def ical(raw, summary):
    events = []
    text = re.sub(r"\r?\n[ \t]", "", raw.decode()).replace("\r", "")
    for block in re.findall(r"BEGIN:VEVENT\n(.*?)END:VEVENT", text, re.S):
        name = re.search(r"^SUMMARY:(.*)$", block, re.M)
        if not name or name[1].split("\\,")[0].strip() != summary or "STATUS:CANCELLED" in block:
            continue
        match = re.search(r"^DTSTART(?:;VALUE=DATE-TIME)?(?:;TZID=(?:US-Eastern|America/New_York))?:(\d{8}T\d{6})(Z?)$", block, re.M)
        require(match and (match[2] or "TZID=" in match[0]), "Unknown event time zone")
        date = dt.datetime.strptime(match[1], "%Y%m%dT%H%M%S")
        events.append(date.replace(tzinfo=dt.timezone.utc if match[2] else EASTERN))
    return events


def plain(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", "", markup)).split())


def industrial_calendar(raw):
    dates = []
    for year, body in re.findall(r"<strong>(20\d\d):</strong>(.*?)</p>", raw.decode(), re.S):
        for item in plain(body).split(","):
            match = re.search(r"([A-Z][a-z]+) (\d{1,2})", item)
            if match and match[1] in calendar.month_name and "annual revision" not in item.lower():
                month = list(calendar.month_name).index(match[1])
                dates.append(dt.datetime(int(year), month, int(match[2]), 9, 15, tzinfo=EASTERN))
    return dates


def table_rows(text):
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", text, re.I | re.S):
        yield [plain(cell) for cell in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", row, re.I | re.S)]


def china_dates(text, year):
    rows = iter(table_rows(text))
    cells = next(row for row in rows if len(row) >= 14 and "(PMI)" in row[1])
    times = [cell for cell in next(rows) if cell]
    dates = []
    for month, cell in enumerate(cells[2:14], 1):
        # February may be skipped and March may contain two releases.
        for day, weekday in re.findall(r"(\d{1,2})/([A-Za-z]{3})", cell):
            date = dt.datetime(year, month, int(day), 9, 30, tzinfo=CHINA)
            require(calendar.day_abbr[date.weekday()] == weekday, "NBS weekday mismatch")
            dates.append(date)
    require(len(dates) == 12 and set(times) <= {"9:30", "09:30"} and times, "Unexpected NBS schedule")
    return dates


def china_calendar(today):
    index = fetch(NBS_CALENDAR).decode()
    links = re.findall(r'Calendar of NBS in (20\d\d)" href="\./(\d+/t\d+_\d+\.html)"', index)
    dates = []
    for year, path in links:
        if today.year <= int(year) <= today.year + 1:
            dates.extend(china_dates(fetch(NBS_CALENDAR + path).decode(), int(year)))
    return dates


def china_points(text):
    table = re.search(r"<table\b.*?</table>", text, re.I | re.S)
    require(table and "新订单" in table[0] and "PMI" in table[0], "Missing PMI table")
    points = []
    for cells in table_rows(table[0]):
        if len(cells) < 4:
            continue
        match = re.fullmatch(r"(\d{4})年(\d{1,2})月", cells[0].replace(" ", ""))
        if match:
            month = dt.date(int(match[1]), int(match[2]), 1)
            values = [float(cells[i]) for i in (1, 3, 2)]  # PMI, new orders, production
            require(all(0 < v < 100 for v in values), "Invalid PMI")
            points.append([month.isoformat(), *values])
    require(len(points) >= 7 and all(month_before(dt.date.fromisoformat(b[0]), 1).isoformat() == a[0]
                                     for a, b in zip(points, points[1:])), "Incomplete PMI series")
    return points[-7:]


def pmi():
    for suffix in ("", "index_1.html", "index_2.html"):
        listing = fetch(NBS + suffix).decode()
        link = re.search(r'href="\./(\d+/t\d+_\d+\.html)"[^>]*title=[^>]*中国采购经理指数运行情况', listing)
        if link:
            return china_points(fetch(NBS + link[1]).decode())
    raise ValueError("Missing NBS release")


def series_snapshot(points, prior, today):
    """Keep earlier observed values, including revisions, for the displayed window."""
    last = dt.date.fromisoformat(points[-1][0])
    require(0 <= (today - last).days < 110, "Invalid latest observation month")
    snapshot = {"checked": today.isoformat(), "values": points}
    if not prior:
        return snapshot
    require(prior["values"][-1][0] <= points[-1][0], "Data moved backwards")
    previous = {month: values for month, *values in prior["values"]}
    revisions = {}
    for month, *values in points:
        if month not in previous:
            continue
        history = prior.get("revisions", {}).get(month, [])
        if previous[month] != values:
            history = [*history, {"checked": prior["checked"], "values": previous[month]}]
        if history:
            revisions[month] = history
    if revisions:
        snapshot["revisions"] = revisions
    return snapshot


def calendar_snapshot(dates, prior, today):
    """Keep recent releases when the source rolls over to a new calendar year."""
    dates = sorted({at.astimezone(dt.timezone.utc) for at in dates})
    upcoming = [at.isoformat() for at in dates if at.date() >= today]
    require(upcoming, "No upcoming releases")
    recent = {at.isoformat() for at in dates if at.date() < today}
    if prior:
        for value in prior.get("recent", []) + prior["values"]:
            at = dt.datetime.fromisoformat(value)
            if at.date() < today and at.date() < dates[0].date():
                recent.add(value)
    return {"checked": today.isoformat(), "values": upcoming[:3], "recent": sorted(recent)[-13:]}


def consensus_events(today, lookback=45):
    start = today - dt.timedelta(days=lookback)
    end = today + dt.timedelta(days=45)
    tickers = {"ECONOMICS:" + t for group in TICKERS.values() for t in group}
    events = {}
    cur = start
    while cur < end:
        nxt = min(cur + dt.timedelta(days=90), end)
        url = f"{EVENTS}?from={cur}T00:00:00.000Z&to={nxt}T00:00:00.000Z&countries=US,CN"
        payload = json.loads(fetch(url, headers={"Origin": "https://ru.tradingview.com"}))
        for row in payload["result"]:
            if row.get("ticker") not in tickers:
                continue
            ticker = row["ticker"].split(":")[1]
            if row.get("country") != ticker[:2]:
                continue
            unit = {"USNFP": "K", "CNBCOI": ""}.get(ticker, "%")
            if (row.get("scale") or "") + (row.get("unit") or "") != unit:
                continue
            at = dt.datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
            require(at.tzinfo is not None, "Missing calendar offset")
            if not (cur <= at.date() < nxt):
                continue
            # A delayed release may contain two reporting months at the same time.
            # Never guess which month a consensus belongs to.
            key = (at, ticker)
            events[key] = row if key not in events else None
        cur = nxt
    require(events, "No matching economic indicators")
    return events


def consensus_snapshot(code, schedule, events, prior, now):
    snapshot = {}
    for stamp in schedule.get("recent", []) + schedule["values"]:
        at = dt.datetime.fromisoformat(stamp)
        old = prior.get(stamp, {})
        if old:
            snapshot[stamp] = old
        rows = [events.get((at, ticker)) for ticker in TICKERS[code]]
        if not rows[0] or not rows[0].get("referenceDate"):
            continue
        month = dt.date.fromisoformat(rows[0]["referenceDate"][:10]).replace(day=1)
        if not (month_before(at.date(), 3) <= month <= at.date()):
            continue
        if old and old["month"] != month.isoformat():
            continue
        release = {"month": month.isoformat(), "checked": now.date().isoformat()}
        for field in ("previous", "forecast", "actual"):
            values = list(old.get(field, [None] * len(rows)))
            for index, row in enumerate(rows):
                if not row or row.get("referenceDate") != rows[0]["referenceDate"]:
                    continue
                value = row.get(field)
                if type(value) not in (int, float) or not math.isfinite(value):
                    continue
                if field == "actual" and now < at:
                    continue
                # Freeze the pre-release forecast and first observed actual.
                # Historical releases use the calendar's archived forecast.
                if now >= at and values[index] is not None and field != "previous":
                    continue
                values[index] = value
            release[field] = values
        snapshot[stamp] = release
    return snapshot


def main():
    path = OUTPUT / "macro.json"
    today = dt.datetime.now(dt.timezone.utc).date()
    data = json.loads(path.read_text()) if path.exists() else {"series": {}, "calendar": {}}
    failures = []

    def refresh(section, code, load):
        try:
            result = load()
            prior = data[section].get(code)
            if section == "calendar":
                data[section][code] = calendar_snapshot(result, prior, today)
            else:
                data[section][code] = series_snapshot(result, prior, today)
        except Exception as exc:
            failures.append(code)
            print(f"{section}/{code}: keeping previous data ({exc})", file=sys.stderr)

    try:
        rows = fred()
    except Exception as exc:
        print(f"FRED: keeping previous data ({exc})", file=sys.stderr)
        failures.append("fred")
    else:
        for code, fields in SERIES.items():
            refresh("series", code, lambda: us_data(rows, fields, today))
    refresh("series", "pmi", pmi)
    try:
        bls = fetch(BLS)
    except Exception as exc:
        print(f"BLS: keeping previous calendar ({exc})", file=sys.stderr)
        failures.append("bls")
    else:
        refresh("calendar", "cpi", lambda: ical(bls, "Consumer Price Index"))
        refresh("calendar", "nfp", lambda: ical(bls, "Employment Situation"))
    refresh("calendar", "pce", lambda: ical(fetch(BEA), "Personal Income and Outlays"))
    refresh("calendar", "ip", lambda: industrial_calendar(fetch(G17)))
    refresh("calendar", "pmi", lambda: china_calendar(today))
    consensus = data.setdefault("consensus", {})
    missing_history = any(
        stamp not in consensus.get(code, {})
        for code, schedule in data["calendar"].items()
        for stamp in schedule.get("recent", [])
    )
    try:
        events = consensus_events(today, lookback=420 if missing_history else 45)
    except Exception as exc:
        print(f"TradingView: keeping previous consensus ({exc})", file=sys.stderr)
        failures.append("consensus")
    else:
        now = dt.datetime.now(dt.timezone.utc)
        for code, schedule in data["calendar"].items():
            try:
                consensus[code] = consensus_snapshot(code, schedule, events, consensus.get(code, {}), now)
            except Exception as exc:
                print(f"consensus/{code}: keeping previous data ({exc})", file=sys.stderr)
                failures.append(code)
    OUTPUT.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n")
    temp.replace(path)
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
