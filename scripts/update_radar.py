"""Refresh independent public radar feeds. Keep the last valid file on source failure."""
import calendar
import datetime as dt
import json
import math
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

OUTPUT = Path(__file__).resolve().parents[1] / "next" / "radar"
EASTERN = ZoneInfo("America/New_York")
EIA = "https://ir.eia.gov/ngs/"
TREASURY = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
FOMC = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
NY_FED = "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/1.json"
POLY = "https://gamma-api.polymarket.com/events?series_id=35&active=true&closed=false"


def fetch(url, *, headers=None):
    req = Request(url, headers={"User-Agent": "InvestroLog/1.0 (+https://investrolog.pro/)", **(headers or {})})
    with urlopen(req, timeout=25) as response:
        return response.read(8_000_000)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def amount(value):
    require(type(value) in (int, float) and 0 < value < 10000 and int(value) == value,
            "Invalid Lower 48 storage figure")
    return int(value)


def storage_series(filename, column):
    import xlrd

    book = xlrd.open_workbook(file_contents=fetch(EIA + filename))
    series = {}
    # A 55-week window can cross two year boundaries in January.
    sheets = book.sheets()[:3] if filename == "ngsstats.xls" else [book.sheet_by_index(0)]
    for sheet in sheets:
        for row in sheet.get_rows():
            if row[0].ctype == xlrd.XL_CELL_DATE:
                day = xlrd.xldate_as_datetime(row[0].value, book.datemode).date()
                series[day] = amount(row[column].value)
    return series


def special_releases(html):
    exceptions = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S | re.I):
        text = re.sub(r"<[^>]*>", " ", row)
        day = re.search(r"[A-Z][a-z]+ \d+, 20\d\d", text)
        if day:
            clock = re.search(r"(\d+:\d\d) ([ap])\.m\.", text)
            require(clock, "Unknown EIA release time")
            timestamp = f"{day[0]} {clock[1]} {clock[2]}m"
            release = dt.datetime.strptime(timestamp, "%B %d, %Y %I:%M %p").replace(tzinfo=EASTERN)
            exceptions[release.date()] = release
    require(exceptions, "Missing EIA holiday schedule")
    return exceptions


def gas(today):
    report = json.loads(fetch(EIA + "wngsr.json"))
    lower = next(s for s in report["series"] if s["series_id"] == "png.nw2_epg0_swo_r48_bcf.w")
    last = dt.date.fromisoformat(report["current_week"])
    actual = storage_series("ngshistory.xls", 9)
    norm = storage_series("ngsstats.xls", 8)
    for day, volume in lower["data"][:2]:
        actual[dt.date.fromisoformat(day)] = amount(volume)
    norm[last] = amount(lower["calculated"]["5yr-avg"])
    week = dt.timedelta(days=7)
    require(last.weekday() == 4 and last <= today and last == max(actual), "EIA sources disagree")
    require(actual[last] - actual[last-week] == lower["calculated"]["net_change"], "Invalid change")
    released = dt.datetime.strptime(report["release_date"].split()[0], "%Y-%b-%d").date()
    html = fetch(EIA + "ngs.html").decode("utf-8-sig")
    match = re.search(r"Next Release:</strong>\s*([A-Za-z]+ \d+, \d{4})", html)
    require(match, "Missing next EIA date")
    upcoming = dt.datetime.strptime(match[1], "%B %d, %Y").date()
    exceptions = special_releases(fetch(EIA + "schedule.html").decode())

    def publication(friday, confirmed=None):
        # Tuesday through Monday gives each report its own non-overlapping
        # release window, including the Monday delay on 2025-12-29.
        standard = friday + dt.timedelta(days=6)
        alternate = [day for day in exceptions if -2 <= (day-standard).days <= 4]
        require(len(alternate) <= 1, "Ambiguous EIA holiday schedule")
        day = alternate[0] if alternate else standard
        require(confirmed is None or day == confirmed, "EIA publication dates disagree")
        if day in exceptions:
            return exceptions[day].isoformat()
        return dt.datetime.combine(day, dt.time(10, 30), EASTERN).isoformat()

    require(released <= today, "Future EIA report date")
    rows = []
    for i in reversed(range(55)):
        day = last - week * i
        rows.append([day.isoformat(), actual[day], norm[day], actual[day] - actual[day-week]])
    # The three archive tabs are dated by publication, not the Friday being measured.
    dates = [publication(last - 2 * week), publication(last - week), publication(last, released)]
    return {"date": last.isoformat(), "weeks": rows, "releases": dates,
            "next": publication(last + week, upcoming), "nextAverage": norm.get(last+week)}


def yield_curve(year, real, short=None):
    name = "daily_treasury_real_yield_curve" if real else "daily_treasury_yield_curve"
    key = "TC_10YEAR" if real else "BC_10YEAR"
    xml = ET.fromstring(fetch(f"{TREASURY}?data={name}&field_tdr_date_value={year}"))
    rows = {}
    for row in xml.findall(".//{*}properties"):
        day = dt.date.fromisoformat(row.findtext("{*}NEW_DATE")[:10])
        value = row.findtext("{*}" + key)
        if value and day.year == year:
            points = round(float(value) * 100)
            require(-2000 < points < 5000, "Invalid Treasury yield")
            rows[day] = points
            if short is not None and row.findtext("{*}BC_2YEAR"):
                points = round(float(row.findtext("{*}BC_2YEAR")) * 100)
                require(-2000 < points < 5000, "Invalid Treasury 2Y yield")
                short[day] = points
    return rows


def rates(today):
    start = today - dt.timedelta(days=195)
    data = []
    for year in range(start.year, today.year + 1):
        real = yield_curve(year, True)
        short = {}
        nominal = yield_curve(year, False, short)
        for day in sorted(real.keys() & nominal.keys()):
            if start <= day <= today:
                data.append([day.isoformat(), real[day], nominal[day], short.get(day)])
    require(len(data) >= 100, "Incomplete Treasury series")
    require(all(row[3] is not None for row in data), "Incomplete Treasury 2Y series")
    return {"date": data[-1][0], "points": data}


def meetings(html, projections=None):
    dates = []
    sections = re.split(r"(20\d\d) FOMC Meetings", html)
    for year, section in zip(sections[1::2], sections[2::2]):
        pattern = (r'fomc-meeting__month[^>]*>\s*<strong>([A-Za-z/]+)</strong></div>\s*'
                   r'<div class="[^"]*fomc-meeting__date[^>]*>\s*(\d+)-(\d+)(\*?)')
        for month, first, last, star in re.findall(pattern, section):
            start, end = month.split("/")[0], month.split("/")[-1]
            def date(name, day):
                index = list(calendar.month_abbr).index(name[:3])
                return dt.date(int(year), index, int(day)).isoformat()
            dates.append([date(start, first), date(end, last)])
            if star and projections is not None:
                projections.add(date(end, last))
    return sorted(dates)


def fed(today):
    projections = set()
    dates = meetings(fetch(FOMC).decode(), projections)
    upcoming = [pair for pair in dates if pair[1] >= today.isoformat()]
    require(upcoming, "Missing FOMC calendar")
    rate = json.loads(fetch(NY_FED))["refRates"][0]
    low, high = rate["targetRateFrom"], rate["targetRateTo"]
    require(-5 <= low <= high < 50, "Invalid Fed target rate")
    effective = dt.date.fromisoformat(rate["effectiveDate"])
    require(effective <= today, "Future Fed rate")
    effr = rate["percentRate"]
    require(-5 <= effr < 50, "Invalid EFFR")
    decisions = []
    for _, end in upcoming:
        # Standard times for scheduled FOMC meetings in Washington.
        at = dt.datetime.combine(dt.date.fromisoformat(end), dt.time(14), EASTERN)
        decisions.append({"at": at.isoformat(), "projections": end in projections})
    return {"date": effective.isoformat(), "effr": effr, "decisions": decisions,
            "target": [low, high], "meetings": upcoming}


def expectations(today):
    events = json.loads(fetch(POLY))
    require(isinstance(events, list) and events, "Missing Polymarket events")
    markets = []
    for event in events:
        slug = event["slug"]
        if event.get("seriesSlug") != "fomc" or not re.fullmatch(r"fed-decision-[a-z0-9-]+", slug):
            continue
        end = dt.datetime.fromisoformat(event["endDate"].replace("Z", "+00:00")).astimezone(EASTERN)
        if end.date() < today:
            continue
        for market in event["markets"]:
            if market.get("closed") or not market.get("acceptingOrders"):
                continue
            label = market["groupItemTitle"]
            if not re.fullmatch(r"No change|\d+\+? bps (increase|decrease)", label):
                continue
            outcomes = json.loads(market["outcomes"])
            price = float(json.loads(market["outcomePrices"])[outcomes.index("Yes")])
            volume = float(market.get("volume24hr") or 0)
            if not 0 <= price <= 1 or not math.isfinite(volume) or volume < 10000:
                continue
            updated = dt.datetime.fromisoformat(market["updatedAt"].replace("Z", "+00:00"))
            require(updated.tzinfo is not None, "Missing quote timezone")
            markets.append({"meeting": end.date().isoformat(), "slug": slug, "outcome": label,
                            "price": price, "volume": round(volume), "updated": updated.isoformat(),
                            "change": market.get("oneDayPriceChange")})
    return {"date": today.isoformat(), "markets": markets}


def main():
    today = dt.datetime.now(EASTERN).date()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    failed = False
    for source in (gas, rates, fed, expectations):
        path = OUTPUT / f"{source.__name__}.json"
        try:
            data = source(today)
            if path.exists():
                require(data["date"] >= json.loads(path.read_text())["date"], "Feed moved backwards")
            text = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            temp = path.with_suffix(".tmp")
            temp.write_text(text + "\n")
            temp.replace(path)
            print(source.__name__, data["date"])
        except Exception as error:
            failed = True
            print(f"{source.__name__}: keeping previous data ({error})", file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
