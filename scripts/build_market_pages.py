#!/usr/bin/env python3
"""Build the history page of every market from the matrix archive.

markets/<id>/index.html and en/markets/<id>/index.html show one
row per archived trading day, newest first: the side of every layer and the
consensus, exactly as next/archive/ holds them. The pages are plain HTML
and need no script in the browser.

Run after archive_matrix.py; --check fails if a page is not current.
"""

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path
from site_header import NAV_SCRIPT_TAG, render_header

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_DIR = ROOT / "next" / "archive"
SNAPSHOT_PATH = ROOT / "next" / "snapshot.json"
HEAD_SOURCE = ROOT / "index.html"
SITE = "https://investrolog.pro"
MIN_ALIGNED = 4  # same as js/matrix.js
MAX_DAYS = 260  # about a year of trading days
STATES = {1: "bull", -1: "bear", 0: "flat"}
# Fonts and the shared stylesheet are taken from the matrix page, so the version in the address never goes stale.
HEAD_LINKS_RE = re.compile(
    r'<link href="/css/fonts\.css[^>]*>|<link href="/css/styles\.css[^>]*>'
)

LANGS = {
    "ru": {
        "home": "/",
        "base": "/markets",
        "other": ("en", "/en/markets", "EN"),
        "back": "← Матрица",
        "kicker": "история матрицы",
        "title": lambda name, ticker: f"{name} ({ticker}): история матрицы — InvestroLog × DataMatrix",
        "description": lambda name, ticker: (
            f"{name} ({ticker}): как менялись слои матрицы согласия по дням — COT, опционы, сентимент, поток, уровни — "
            "и в какие дни слои сошлись."
        ),
        "table": lambda name: f"{name}: история матрицы по дням",
        "day": "День",
        "values": "значения слоёв",
        "horizons": {"weeks": "Недели", "days": "Дни", "minutes": "Минуты", "context": "Фон"},
        "states": {"bull": "бычий", "bear": "медвежий", "flat": "нейтрально", "na": "нет данных"},
        "vol": ["спокойно", "повышена", "стресс"],
        "direction": {"bull": "вверх", "bear": "вниз", "flat": ""},
        "consensus": "Согласие",
        "aligned": "слои сошлись",
        "not_aligned": "согласия нет",
        "months": ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"],
        "months_full": [
            "января", "февраля", "марта", "апреля", "мая", "июня",
            "июля", "августа", "сентября", "октября", "ноября", "декабря",
        ],
        "weekdays": ["пн", "вт", "ср", "чт", "пт", "сб", "вс"],
        "full_date": lambda day, months: f"{day.day} {months[day.month - 1]} {day.year}",
        "on": lambda date: f"На {date}",
        "verdict_aligned": lambda c, d: (
            f"{c['lead']} из {c['total']} слоёв с данными {'смотрит' if c['lead'] == 1 else 'смотрят'} {d}, против — ни одного."
        ),
        "verdict_split": lambda c: f"Слои расходятся: {c['bull']} вверх, {c['bear']} вниз.",
        "verdict_short": lambda c, d: (
            f"{c['lead']} из {c['total']} слоёв с данными {'смотрит' if c['lead'] == 1 else 'смотрят'} {d}"
            f" — для согласия нужно не меньше {MIN_ALIGNED}."
        ),
        "verdict_none": "Ни один слой не даёт направления.",
        "verdict_no_data": "По этому рынку пока нет данных ни в одном слое, который входит в счёт согласия.",
        "legend_rule": (
            "Согласие: не меньше 4 слоёв в одну сторону и ни одного против; счёт идёт от слоёв с данными. "
            "MOEX и волатильность — контекст, в счёт не входят."
        ),
        "since": lambda date: (
            f"Архив ведётся с {date}. Строка текущего дня обновляется до 01:00 МСК, затем не меняется."
        ),
        "markets": "Рынки",
        "in_terminal": "В Терминале",
        "closed": "Уровни, стопы и план «если – то» по этому рынку, алерты в момент события.",
        "access": "Что в Терминале",
        "tagline": "Трейдинг, словно симфония чисел.",
    },
    "en": {
        "home": "/en/",
        "base": "/en/markets",
        "other": ("ru", "/markets", "RU"),
        "back": "← Matrix",
        "kicker": "matrix history",
        "title": lambda name, ticker: f"{name} ({ticker}): matrix history — InvestroLog × DataMatrix",
        "description": lambda name, ticker: (
            f"{name} ({ticker}): how the consensus matrix layers changed day by day — COT, options, sentiment, flow, "
            "levels — and on which days the layers aligned."
        ),
        "table": lambda name: f"{name}: matrix history by day",
        "day": "Day",
        "values": "layer values",
        "horizons": {"weeks": "Weeks", "days": "Days", "minutes": "Minutes", "context": "Regime"},
        "states": {"bull": "bullish", "bear": "bearish", "flat": "neutral", "na": "no data"},
        "vol": ["calm", "elevated", "stress"],
        "direction": {"bull": "up", "bear": "down", "flat": ""},
        "consensus": "Consensus",
        "aligned": "layers aligned",
        "not_aligned": "no consensus",
        "months": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
        "months_full": [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ],
        "weekdays": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        "full_date": lambda day, months: f"{day.day} {months[day.month - 1]} {day.year}",
        "on": lambda date: f"As of {date}",
        "verdict_aligned": lambda c, d: (
            f"{c['lead']} of {c['total']} layers with data {'points' if c['lead'] == 1 else 'point'} {d}, none against."
        ),
        "verdict_split": lambda c: f"Layers disagree: {c['bull']} up, {c['bear']} down.",
        "verdict_short": lambda c, d: (
            f"{c['lead']} of {c['total']} layers with data {'points' if c['lead'] == 1 else 'point'} {d}"
            f" — consensus needs at least {MIN_ALIGNED}."
        ),
        "verdict_none": "No layer gives a direction.",
        "verdict_no_data": "No layer that counts toward consensus has data for this market yet.",
        "legend_rule": (
            "Consensus: at least 4 layers on one side and none against, counted over layers with data. "
            "MOEX and volatility are context and do not count."
        ),
        "since": lambda date: (
            f"The archive starts on {date}. The row of the current day updates until 01:00 MSK, then never changes."
        ),
        "markets": "Markets",
        "in_terminal": "In the Terminal",
        "closed": "Levels, stops and an if–then plan for this market, alerts at the moment of the event.",
        "access": "What the Terminal adds",
        "tagline": "Trading as a symphony of numbers.",
    },
}


def esc(value):
    return html.escape(str(value), quote=True)


def text(value, lang, limit):
    """A plain string or {ru, en}; a missing translation falls back to Russian. Mirrors text() in js/matrix.js."""
    if isinstance(value, dict):
        value = value.get(lang) or value.get("ru")
    return value.strip() if isinstance(value, str) and len(value) <= limit else ""


def scale(value, lang):
    labels = value.get(lang) or value.get("ru") if isinstance(value, dict) else None
    if isinstance(labels, list) and len(labels) == 3 and all(text(label, lang, 16) for label in labels):
        return [text(label, lang, 16) for label in labels]
    return None


def load_days(archive_dir=ARCHIVE_DIR):
    """(day, markets, which layers voted that day) of the archive, newest first; a file that does not parse is skipped."""
    days = []
    for path in sorted(archive_dir.glob("????-??-??.json"), reverse=True):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            day = dt.date.fromisoformat(path.stem)
        except ValueError:
            continue
        if isinstance(raw, dict) and raw.get("schema") == 1 and isinstance(raw.get("markets"), dict):
            layers = raw.get("layers") if isinstance(raw.get("layers"), dict) else {}
            votes = {k: v["votes"] for k, v in layers.items() if isinstance(v, dict) and isinstance(v.get("votes"), bool)}
            days.append((day, raw["markets"], votes))
    return days


def cell_state(raw, votes):
    """(state, level) of an archived cell: bull/bear/flat, ctx with its level, or na."""
    if not isinstance(raw, dict):
        return "na", None
    if votes:
        return STATES.get(raw.get("signal"), "na"), None
    level = raw.get("level")
    return ("ctx", level) if level in (0, 1, 2) else ("na", None)


def consensus(states):
    """Mirror of consensus() in js/matrix.js over the states of the voting layers."""
    bull, bear = states.count("bull"), states.count("bear")
    lead = max(bull, bear)
    return {
        "bull": bull,
        "bear": bear,
        "lead": lead,
        "total": sum(s != "na" for s in states),
        "dir": "bull" if bull > bear else "bear" if bear > bull else "flat",
        "aligned": lead >= MIN_ALIGNED and min(bull, bear) == 0,
    }


def archived_consensus(market, states):
    """The consensus the archive kept for the day; later changes of the rule must not rewrite it."""
    c = market.get("consensus")
    if (
        isinstance(c, dict)
        and all(type(c.get(key)) is int for key in ("bull", "bear", "lead", "total"))
        and c.get("dir") in ("bull", "bear", "flat")
        and isinstance(c.get("aligned"), bool)
    ):
        return c
    return consensus(states)


def verdict(c, t):
    direction = t["direction"][c["dir"]]
    if c["aligned"]:
        return t["verdict_aligned"](c, direction)
    if c["bull"] and c["bear"]:
        return t["verdict_split"](c)
    if c["lead"]:
        return t["verdict_short"](c, direction)
    return t["verdict_none"] if c["total"] else t["verdict_no_data"]


GLYPH = '<span aria-hidden="true" class="cmx-glyph"></span>'
CURRENT = ' aria-current="page"'


def mark(state, level):
    if state == "ctx":
        return f'<span aria-hidden="true" class="cmx-meter" data-level="{level}"><i></i><i></i><i></i></span>'
    return GLYPH


def day_head(day, t):
    return (
        f'<time class="cmx-ticker" datetime="{day.isoformat()}">'
        f'<span class="mh-date-long">{day.day} {t["months"][day.month - 1]}</span>'
        f'<span class="mh-date-short">{day.day:02d}.{day.month:02d}</span></time>'
        f'<span class="cmx-fullname">{t["weekdays"][day.weekday()]}</span>'
    )


def render_row(day, market, layers, lang, votes=None, head=None, spoken_head=None):
    """One matrix row; `head` replaces the date in the first cell (the day pages of the journal put a market there)."""
    t = LANGS[lang]
    cells, states, values = [], [], []
    for layer in layers:
        raw = (market.get("cells") or {}).get(layer["id"])
        voted = (votes or {}).get(layer["id"], layer["votes"])
        state, level = cell_state(raw, voted)
        if voted:
            states.append(state)
        label = (layer["scale"] or t["vol"])[level] if state == "ctx" else t["states"][state]
        metric = text(raw.get("metric"), lang, 12) if state != "na" else ""
        shown_metric = metric or (label if state == "flat" else "")
        spoken = ", ".join(filter(None, (label, metric)))
        if metric:
            values.append(f'<span><b>{esc(layer["label"])}</b> {esc(metric)}</span>')
        cells.append(
            f'<span aria-label="{esc(spoken)}" class="cmx-static cmx-cell" data-s="{state}" role="cell">'
            f"{mark(state, level)}"
            + (f'<span class="cmx-metric">{esc(shown_metric)}</span>' if shown_metric else "")
            + "</span>"
        )
    c = archived_consensus(market, states)
    score = f"{c['lead']}/{c['total']}"
    spoken = " ".join(filter(None, (score, t["direction"][c["dir"]]))) + (f", {t['aligned']}" if c["aligned"] else "")
    bar = "".join(f'<i data-s="{s}"></i>' for s in states)
    row = (
        f'<div class="cmx-row{" is-aligned" if c["aligned"] else ""}" role="row">'
        f'<span class="cmx-static cmx-name" role="rowheader">{head or day_head(day, t)}</span>'
        + "".join(cells)
        + f'<span aria-label="{esc(spoken)}" class="cmx-static cmx-sum" role="cell">'
        f'<span aria-hidden="true" class="cmx-bar">{bar}</span>'
        f'<span class="cmx-score"><span>{score}</span>'
        f'<span class="cmx-score-dir" data-s="{c["dir"]}">{GLYPH}</span></span></span>'
        "</div>"
    )
    if values:
        date = spoken_head or t["full_date"](day, t["months_full"])
        # Phones show the side of a cell only; its value opens here without a script
        row += f'<details class="mh-values"><summary>{esc(t["values"])}<span class="mh-sr">, {esc(date)}</span></summary><p>{"".join(values)}</p></details>'
    return row, c


def render_head_rows(layers, lang):
    t = LANGS[lang]
    horizons, index = [], 0
    while index < len(layers):
        span = 1
        while index + span < len(layers) and layers[index + span]["horizon"] == layers[index]["horizon"]:
            span += 1
        label = esc(t["horizons"][layers[index]["horizon"]])
        horizons.append(f'<span class="cmx-horizon" style="grid-column:span {span}">{label}</span>')
        index += span
    columns = "".join(
        f'<span class="cmx-col" role="columnheader"><span class="cmx-long">{esc(layer["label"])}</span>'
        f'<span class="cmx-short">{esc(layer["short"])}</span></span>'
        for layer in layers
    )
    return (
        f'<div aria-hidden="true" class="cmx-row"><span></span>{"".join(horizons)}</div>\n'
        f'<div class="cmx-row" role="row"><span role="columnheader"><span class="mh-sr">{esc(t["day"])}</span></span>{columns}'
        f'<span class="cmx-col" role="columnheader">{esc(t["consensus"])}</span></div>'
    )


def render_page(instrument, instruments, layers, days, lang, head_links):
    t = LANGS[lang]
    ticker = instrument["id"]
    slug = ticker.lower()
    name = text(instrument["name"], lang, 40)
    rows, latest = [], None
    for day, markets, votes in days[:MAX_DAYS]:
        market = markets.get(ticker)
        row, c = render_row(day, market if isinstance(market, dict) else {}, layers, lang, votes)
        rows.append(row)
        latest = latest or (day, c)
    first_day = days[-1][0]
    latest_day, latest_c = latest
    chip = (
        f'<span class="cmx-state is-aligned" data-s="{latest_c["dir"]}">{GLYPH}<span>{esc(t["aligned"])}</span></span>'
        if latest_c["aligned"]
        else f'<span class="cmx-state">{esc(t["not_aligned"])}</span>'
    )
    other_lang, other_base, other_label = t["other"]
    switch = "".join(
        f'<a{CURRENT if item["id"] == ticker else ""} class="mh-market" '
        f'href="{t["base"]}/{item["id"].lower()}/" title="{esc(text(item["name"], lang, 40))}">{esc(item["id"])}</a>'
        for item in instruments
    )
    if lang == "ru" and ticker == "NG":
        switch += '<a class="mh-tool-link" href="/ng-moex/">Калькулятор NG ↔ MOEX →</a>'
    legend = "".join(
        f'<span class="cmx-legend-item" data-s="{state}"><span class="cmx-glyph"></span>{esc(t["states"][state])}</span>'
        for state in ("bull", "bear", "flat", "na")
    )
    slug = instrument["id"].lower()
    return document(lang, t["title"](name, ticker), t["description"](name, ticker), f"/markets/{slug}/", head_links, (
        f'<span class="cmx-detail-kicker">{esc(ticker)} · {esc(t["kicker"])}</span>',
            f'<h1 class="mh-title"><span>{esc(name)}</span>{chip}</h1>',
            f'<p class="mh-verdict">{esc(t["on"](t["full_date"](latest_day, t["months_full"])))}: '
            f"{esc(verdict(latest_c, t))}</p>",
            f'<nav aria-label="{esc(t["markets"])}" class="mh-markets">{switch}</nav>',
            '<div class="cmx-wrap">',
            '<span class="cmx-bracket tl"></span>',
            '<span class="cmx-bracket tr"></span>',
            '<span class="cmx-bracket bl"></span>',
            '<span class="cmx-bracket br"></span>',
            f'<div aria-label="{esc(t["table"](name))}" class="cmx" role="table">',
            render_head_rows(layers, lang),
            *rows,
            "</div>",
            f'<div class="cmx-legend">{legend}<span class="cmx-legend-rule">{esc(t["legend_rule"])}</span></div>',
            "</div>",
            f'<p class="mh-note">{esc(t["since"](t["full_date"](first_day, t["months_full"])))}</p>',
            '<div class="mh-closed">',
            "<div>",
            f'<span class="cmx-detail-kicker">{esc(t["in_terminal"])}</span>',
            f"<p>{esc(t['closed'])}</p>",
            "</div>",
            f'<a class="btn" href="{t["home"]}#access">{esc(t["access"])}</a>',
            "</div>",
    ))


def breadcrumbs(lang, trail):
    """BreadcrumbList markup for crawlers: the home page, then `trail` of (name, Russian address)."""
    prefix = "" if lang == "ru" else "/en"
    items = [
        {"@type": "ListItem", "position": position, "name": name, "item": f"{SITE}{prefix}{address}"}
        for position, (name, address) in enumerate((("InvestroLog × DataMatrix", "/"), *trail), 1)
    ]
    markup = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}
    # "</" must not close the script early
    return json.dumps(markup, ensure_ascii=False).replace("</", "<\\/")


def preview(lang, title, description, address):
    """Link preview tags (Open Graph, Twitter) with the picture of the home page in the page's language."""
    locale, other = ("ru_RU", "en_US") if lang == "ru" else ("en_US", "ru_RU")
    image = f'{SITE}/{"og" if lang == "ru" else "og-en"}.jpg'
    alt = f'InvestroLog × DataMatrix — {"Дмитрий Мальцев" if lang == "ru" else "Dmitry Maltsev"}'
    return (
        f'<meta content="{esc(title)}" property="og:title"/>',
        f'<meta content="{esc(description)}" property="og:description"/>',
        '<meta content="website" property="og:type"/>',
        f'<meta content="{SITE}{address}" property="og:url"/>',
        f'<meta content="{locale}" property="og:locale"/>',
        f'<meta content="{other}" property="og:locale:alternate"/>',
        '<meta content="InvestroLog × DataMatrix" property="og:site_name"/>',
        f'<meta content="{image}" property="og:image"/>',
        '<meta content="1200" property="og:image:width"/>',
        '<meta content="630" property="og:image:height"/>',
        f'<meta content="{alt}" property="og:image:alt"/>',
        '<meta content="summary_large_image" name="twitter:card"/>',
        f'<meta content="{esc(title)}" name="twitter:title"/>',
        f'<meta content="{esc(description)}" name="twitter:description"/>',
        f'<meta content="{image}" name="twitter:image"/>',
    )


def document(lang, title, description, path, head_links, body, robots=None, trail=None):
    """A page in the shell of the market pages; `path` is the Russian address, the English one adds /en.

    `trail` is the breadcrumb path below the home page; by default the page itself under its title.
    """
    trail = trail or ((title.split(" — ")[0], path),)
    t = LANGS[lang]
    other_lang, _, other_label = t["other"]
    own, other = (path, "/en" + path) if lang == "ru" else ("/en" + path, path)
    return "\n".join((
        "<!DOCTYPE html>",
        "",
        f'<html data-theme="dark" lang="{lang}" translate="no">',
        "<head>",
        '<meta charset="utf-8"/>',
        '<meta content="notranslate" name="google"/>',
        '<meta content="width=device-width, initial-scale=1.0" name="viewport"/>',
        '<meta content="dark light" name="color-scheme"/>',
        '<meta content="#080808" name="theme-color"/>',
        f"<title>{esc(title)}</title>",
        f'<meta content="{esc(description)}" name="description"/>',
        *([f'<meta content="{robots}" name="robots"/>'] if robots else []),
        f'<link href="{SITE}{own}" rel="canonical"/>',
        f'<link href="{SITE}{path}" hreflang="ru" rel="alternate"/>',
        f'<link href="{SITE}/en{path}" hreflang="en" rel="alternate"/>',
        f'<link href="{SITE}{path}" hreflang="x-default" rel="alternate"/>',
        *preview(lang, title, description, own),
        f'<script type="application/ld+json">{breadcrumbs(lang, trail)}</script>',
        *head_links,
        '<link href="/favicon.ico" rel="icon" sizes="48x48"/>',
        '<link href="/favicon.svg" rel="icon" type="image/svg+xml"/>',
        '<link href="/apple-touch-icon.png" rel="apple-touch-icon"/>',
        "<script>try{var l=localStorage.getItem('ms-theme')==='light';if(l){document.documentElement.removeAttribute('data-theme');"
        "document.querySelector('meta[name=\"theme-color\"]').setAttribute('content','#f2f0eb')}"
        "var a=l?localStorage.getItem('ms-accent-light'):(localStorage.getItem('ms-accent-dark')||localStorage.getItem('ms-accent'));"
        "if(a==='cyan'||a==='amber')document.documentElement.setAttribute('data-accent',a)}catch(e){}</script>",
        '<link href="/css/matrix.css?v=7" rel="stylesheet"/>',
        '<script defer src="/js/umami-investrolog.js"></script>',
        NAV_SCRIPT_TAG,
        "</head>",
        "<body>",
        render_header(
            lang=lang,
            active="track" if path.startswith("/track") else "markets",
            ru_href=path,
            en_href="/en" + path,
            current_path=own,
            theme_mode="nav",
        ),
        '<div class="container">',
        '<main class="mh">',
        *body,
        "</main>",
        "<footer>",
        "<span>© 2026 InvestroLog × DataMatrix</span>",
        f'<span class="footer-tagline">{esc(t["tagline"])}</span>',
        "</footer>",
        "</div>",
        "</body>",
        "</html>",
        "",
    ))


def build(snapshot, days, head_source):
    """{path from the site root: page text} for every market and language."""
    head_links = HEAD_LINKS_RE.findall(head_source)
    if len(head_links) != 2:
        raise ValueError("index.html no longer carries the font and stylesheet links")
    if not days:
        raise ValueError("the archive is empty")
    pages = {}
    for lang, t in LANGS.items():
        layers = [
            {
                "id": layer["id"],
                "label": text(layer["label"], lang, 24),
                "short": text(layer.get("short"), lang, 6) or text(layer["label"], lang, 24),
                "horizon": layer["horizon"],
                "votes": layer.get("votes") is True,
                "scale": scale(layer.get("scale"), lang),
            }
            for layer in snapshot["layers"]
        ]
        instruments = [i for i in snapshot["instruments"] if re.fullmatch(r"[A-Z0-9]{1,8}", str(i.get("id")))]
        for instrument in instruments:
            path = f"{t['base'].lstrip('/')}/{instrument['id'].lower()}/index.html"
            pages[path] = render_page(instrument, instruments, layers, days, lang, head_links)
    return pages


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Fail if a market page is not the current output.")
    args = parser.parse_args(argv)
    pages = build(
        json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8")),
        load_days(),
        HEAD_SOURCE.read_text(encoding="utf-8"),
    )
    stale = []
    # A market that left the snapshot must not keep serving its last page
    for base in {t["base"].strip("/") for t in LANGS.values()}:
        for path in sorted((ROOT / base).glob("*/index.html")):
            relative = path.relative_to(ROOT).as_posix()
            if relative in pages:
                continue
            stale.append(relative)
            if not args.check:
                path.unlink()
                path.parent.rmdir()
    removed = len(stale)
    for relative, page in pages.items():
        path = ROOT / relative
        if path.exists() and path.read_text(encoding="utf-8") == page:
            continue
        stale.append(relative)
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page, encoding="utf-8")
    if args.check and stale:
        print(f"Stale market pages: {', '.join(stale)}; run python3 scripts/build_market_pages.py", file=sys.stderr)
        return 1
    print(f"Market pages: {len(pages)}, {'all current' if not stale else f'{len(stale) - removed} written, {removed} removed'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
