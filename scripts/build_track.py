#!/usr/bin/env python3
"""Build the consensus journal from the matrix archive.

track/index.html and en/track/index.html list every consensus episode and
what the market did after it: over 1 and over 5 trading days. An episode is
a run of consecutive archived days on which one market kept consensus on
one side; it is measured from the close of its first day, so overlapping
windows of one signal are counted once.

track/<date>/index.html shows the whole matrix as the archive holds it
for a finished day.

The last day of the archive may still change, so it opens no episode and
gets no page until a later day exists. Price changes come from
next/layers/moves.json, in percent only.

Run after archive_matrix.py; --check fails if a page is not current.
"""

import argparse
import json
import math
import re
import shutil
import sys

import build_market_pages as bmp

ROOT = bmp.ROOT
MOVES_PATH = ROOT / "next" / "layers" / "moves.json"
HORIZONS = (1, 5)  # trading days; the last one is the main horizon
PENDING = object()  # unconfirmed close, distinct from an unmeasurable move (None)
MIN_EPISODES = 30  # a share over fewer outcomes is noise
RECENT_DAYS = 10
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def plural_ru(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def plural_en(n, one, many):
    return one if n == 1 else many


TEXT = {
    "ru": {
        "base": "/track",
        "title": "Журнал согласия: что рынок делал после сигнала — InvestroLog × DataMatrix",
        "description": (
            "Каждый эпизод согласия слоёв матрицы и изменение рынка после него через 1 и 5 торговых дней. "
            "Доля попаданий публикуется с 30 эпизодов, с доверительным диапазоном."
        ),
        "kicker": "Журнал · проверка согласия",
        "h1": "Журнал согласия",
        "since": lambda date: f"ведётся с {date}",
        "lead": (
            "Каждый эпизод, когда не меньше 4 слоёв указали в одну сторону и ни один — в обратную, и что рынок "
            "сделал после: через 1 и через 5 торговых дней. Согласие, которое держится несколько дней подряд, — "
            "один эпизод. Записи не правятся задним числом."
        ),
        "days": lambda n: plural_ru(n, "закрытый торговый день", "закрытых торговых дня", "закрытых торговых дней"),
        "episodes": lambda n: plural_ru(n, "эпизод согласия", "эпизода согласия", "эпизодов согласия"),
        "of": lambda a, b: f"{a} из {b}",
        "toward": lambda h: f"в сторону сигнала через {h} {plural_ru(h, 'день', 'дня', 'дней')}",
        "pending": lambda n: f"{n} {plural_ru(n, 'ждёт', 'ждут', 'ждут')} срока",
        "mean": "средний ход в сторону сигнала",
        "progress": lambda n: f"До расчёта доли попаданий: {n} из {MIN_EPISODES} эпизодов с итогом за 5 дней",
        "threshold": (
            f"Доля появится с {MIN_EPISODES} эпизодов и будет показана с доверительным диапазоном: на нескольких эпизодах процент "
            "ничего не значит. Главный срок — 5 дней: в согласии всегда участвуют слои, рассчитанные на дни и недели."
        ),
        "margin": "Рядом с долей — диапазон, в котором она лежит с доверием 95%; он сужается по мере накопления эпизодов.",
        "table_kicker": "Эпизоды согласия",
        "table": "Эпизоды согласия и изменение рынка после них",
        "cols": ("Начало", "Рынок", "Сигнал", "Слои", "Держалось"),
        "horizon": lambda h: f"{h} {plural_ru(h, 'день', 'дня', 'дней')}",
        "held": lambda n, live: f"{n} {plural_ru(n, 'день', 'дня', 'дней')}" + (" · идёт" if live else ""),
        "side": {"bull": "вверх", "bear": "вниз"},
        "wait": lambda done, h: f"ждём · {done} из {h}",
        "no_data": "нет данных",
        "empty": "Эпизодов согласия пока нет: журнал пополняется, когда слои сходятся.",
        "table_note": (
            "Зелёным — изменение в сторону сигнала, красным — против. От закрытия дня сигнала отсчитываем "
            "1 и 5 торговых сессий рынка; праздники пропускаем. Дневные изменения считаем по самому торгуемому "
            "контракту без скачка при его смене, поэтому итог может отличаться от непрерывного графика. "
            "Текущий день попадает в журнал после закрытия."
        ),
        "dates_kicker": "Матрица на дату",
        "dates": "Матрица на дату",
        "dates_note": "Выбранный день открывает матрицу в том виде, в каком она была на закрытии этого дня.",
        "day_title": lambda date: f"Матрица на {date} — InvestroLog × DataMatrix",
        "day_description": lambda date: f"Матрица согласия на закрытии {date}: стороны слоёв и согласие по каждому рынку.",
        "day_kicker": "Журнал · матрица на дату",
        "day_h1": lambda date: f"Матрица на {date}",
        "day_aligned": lambda n, total: f"согласие: {n} из {total}",
        "day_none": "согласия нет",
        "day_table": lambda date: f"Матрица на {date}",
        "market": "Рынок",
        "journal": "Журнал согласия",
        "earlier": "← раньше",
        "later": "позже →",
        "day_nav": "Соседние дни",
    },
    "en": {
        "base": "/en/track",
        "title": "Consensus journal: what the market did after the signal — InvestroLog × DataMatrix",
        "description": (
            "Every consensus episode of the matrix layers and the market change after it over 1 and 5 trading days. "
            "The hit rate is published from 30 episodes, with its confidence range."
        ),
        "kicker": "Journal · consensus check",
        "h1": "Consensus journal",
        "since": lambda date: f"kept since {date}",
        "lead": (
            "Every episode when at least 4 layers pointed one way and none pointed the other, and what the market "
            "did next: over 1 and over 5 trading days. Consensus that holds for several days in a row is one "
            "episode. Entries are never edited afterwards."
        ),
        "days": lambda n: plural_en(n, "finished trading day", "finished trading days"),
        "episodes": lambda n: plural_en(n, "consensus episode", "consensus episodes"),
        "of": lambda a, b: f"{a} of {b}",
        "toward": lambda h: f"with the signal after {h} {plural_en(h, 'day', 'days')}",
        "pending": lambda n: f"{n} pending",
        "mean": "average move with the signal",
        "progress": lambda n: f"Until the hit rate: {n} of {MIN_EPISODES} episodes with a 5-day result",
        "threshold": (
            f"The rate appears from {MIN_EPISODES} episodes and comes with its confidence range: over a few episodes a "
            "percentage means nothing. The main horizon is 5 days: consensus always includes layers built for days "
            "and weeks."
        ),
        "margin": "Next to the rate is the range it lies in at 95% confidence; it narrows as episodes accumulate.",
        "table_kicker": "Consensus episodes",
        "table": "Consensus episodes and the market change after them",
        "cols": ("Start", "Market", "Signal", "Layers", "Held"),
        "horizon": lambda h: f"{h} {plural_en(h, 'day', 'days')}",
        "held": lambda n, live: f"{n} {plural_en(n, 'day', 'days')}" + (" · ongoing" if live else ""),
        "side": {"bull": "up", "bear": "down"},
        "wait": lambda done, h: f"pending · {done} of {h}",
        "no_data": "no data",
        "empty": "No consensus episodes yet: the journal grows when the layers align.",
        "table_note": (
            "Green is a change with the signal, red is against it. We count 1 and 5 trading sessions for each market "
            "from the signal day's close, skipping holidays. Daily changes use the most traded contract and exclude "
            "roll gaps, so results can differ from a continuous futures chart. The current day enters the journal "
            "after the close."
        ),
        "dates_kicker": "Matrix by date",
        "dates": "Matrix by date",
        "dates_note": "A day opens the matrix as it stood at the close of that day.",
        "day_title": lambda date: f"Matrix on {date} — InvestroLog × DataMatrix",
        "day_description": lambda date: f"The consensus matrix at the close of {date}: layer sides and consensus for every market.",
        "day_kicker": "Journal · matrix by date",
        "day_h1": lambda date: f"Matrix on {date}",
        "day_aligned": lambda n, total: f"consensus: {n} of {total}",
        "day_none": "no consensus",
        "day_table": lambda date: f"Matrix on {date}",
        "market": "Market",
        "journal": "Consensus journal",
        "earlier": "← earlier",
        "later": "later →",
        "day_nav": "Neighbouring days",
    },
}


def finished(days):
    """Archive days oldest first, without the last one: its file is rewritten until the cut-off."""
    return sorted(days, key=lambda item: item[0])[:-1]


def market_consensus(market, voting):
    """Consensus of one market on one archived day; the stored one wins, as on the market pages."""
    market = market if isinstance(market, dict) else {}
    cells = market.get("cells") if isinstance(market.get("cells"), dict) else {}
    states = [bmp.cell_state(cells.get(layer), True)[0] for layer in voting]
    return bmp.archived_consensus(market, states)


def find_episodes(days, tickers, voting):
    """Consensus episodes over finished days, oldest first.

    `voting(votes)` gives the ids of the layers that voted on a day.
    """
    episodes = []
    for ticker in tickers:
        open_episode = None
        for index, (day, markets, votes) in enumerate(days):
            c = market_consensus(markets.get(ticker), voting(votes))
            if not c["aligned"]:
                open_episode = None
                continue
            if open_episode and open_episode["dir"] == c["dir"]:
                open_episode["held"] += 1
            else:
                open_episode = {
                    "start": day, "ticker": ticker, "dir": c["dir"], "lead": c["lead"], "total": c["total"], "held": 1,
                }
                episodes.append(open_episode)
            open_episode["live"] = index == len(days) - 1
    return sorted(episodes, key=lambda e: (e["start"], e["ticker"]))


def outcome(episode, sessions, horizon):
    """Result of an episode over `horizon` sessions of its market after the start day.

    ("done", change in percent with the signal), ("wait", sessions passed) or ("void", None)
    when a session inside the window has no measurable change. The change is counted from the
    first close of the market at or after the signal.
    """
    start = episode["start"].isoformat()
    # A holiday signal starts at the first subsequent close. Do not skip a
    # provisional session: that would shift the end of the window.
    dates = [date for date in sorted(sessions) if DAY_RE.fullmatch(date) and date >= start]
    if not dates or sessions[dates[0]] is PENDING:
        return "wait", 0
    after = [sessions[date] for date in dates[1:horizon + 1]]
    if PENDING in after:
        return "wait", after.index(PENDING)
    if any(type(change) not in (int, float) or not math.isfinite(change) for change in after):
        return "void", None
    if len(after) < horizon:
        return "wait", len(after)
    total = 1.0
    for change in after:
        total *= 1 + change / 100
    sign = 1 if episode["dir"] == "bull" else -1
    return "done", round(sign * (total - 1) * 100, 2)


def summary(results):
    """Counts of one horizon; the rate and its 95% interval only from MIN_EPISODES finished outcomes."""
    done = [value for status, value in results if status == "done"]
    hits = sum(value > 0 for value in done)
    stats = {"done": len(done), "hits": hits, "wait": sum(status == "wait" for status, _ in results)}
    if len(done) >= MIN_EPISODES:
        share = hits / len(done)
        stats["rate"] = round(share * 100)
        # Wilson interval: unlike the plain approximation it has a width at 0% and 100% and stays inside 0–100
        n, z = len(done), 1.96
        centre = (share + z * z / (2 * n)) / (1 + z * z / n)
        half = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n)) / (1 + z * z / n)
        stats["low"] = max(0, round((centre - half) * 100))
        stats["high"] = min(100, round((centre + half) * 100))
        stats["mean"] = round(sum(done) / len(done), 2)
    return stats


def percent(value, lang):
    body = f"{abs(value):.2f}"
    if lang == "ru":
        body = body.replace(".", ",")
    return ("+" if value > 0 else "−" if value < 0 else "") + body + "%"


def stat(number, label, sub=None, main=False):
    return (
        f'<div class="tk-stat{" tk-main" if main else ""}"><span class="tk-num">{number}</span>'
        f'<span class="tk-lbl">{bmp.esc(label)}</span>'
        + (f'<span class="tk-sub">{bmp.esc(sub)}</span>' if sub else "")
        + "</div>"
    )


def horizon_stat(stats, horizon, lang):
    t = TEXT[lang]
    label = t["toward"](horizon)
    main = horizon == HORIZONS[-1]
    if "rate" in stats:
        label += f" · {t['of'](stats['hits'], stats['done'])}"
        number = f'{stats["rate"]}% <small>{stats["low"]}–{stats["high"]}%</small>'
        return stat(number, label, f"{t['mean']} {percent(stats['mean'], lang)}", main)
    if stats["wait"]:
        label += f" · {t['pending'](stats['wait'])}"
    return stat(bmp.esc(t["of"](stats["hits"], stats["done"])), label, main=main)


def result_cell(result, horizon, lang):
    t = TEXT[lang]
    status, value = result
    if status == "done":
        side = "bull" if value > 0 else "bear" if value < 0 else "flat"
        return f'<span class="tk-res" data-s="{side}" role="cell">{percent(value, lang)}</span>'
    label = t["wait"](value, horizon) if status == "wait" else t["no_data"]
    return f'<span class="tk-res tk-pend" role="cell">{bmp.esc(label)}</span>'


def short_date(day, lang):
    return f"{day.day} {bmp.LANGS[lang]['months'][day.month - 1]}"


def full_date(day, lang):
    b = bmp.LANGS[lang]
    return b["full_date"](day, b["months_full"])


def day_links(days, lang, current=None):
    base = TEXT[lang]["base"]
    return "".join(
        f'<a{bmp.CURRENT if day == current else ""} class="mh-market" href="{base}/{day.isoformat()}/">'
        f"{day.day:02d}.{day.month:02d}</a>"
        for day in days
    )


def render_journal(days, episodes, names, moves, lang, head_links):
    t = TEXT[lang]
    results = {h: [outcome(e, moves.get(e["ticker"], {}), h) for e in episodes] for h in HORIZONS}
    stats = {h: summary(results[h]) for h in HORIZONS}
    main = stats[HORIZONS[-1]]
    rows = []
    for index in sorted(range(len(episodes)), key=lambda i: (episodes[i]["start"], episodes[i]["ticker"]), reverse=True):
        e = episodes[index]
        rows.append(
            '<div class="tk-row" role="row">'
            f'<span role="cell"><a href="{t["base"]}/{e["start"].isoformat()}/">{bmp.esc(short_date(e["start"], lang))}</a></span>'
            f'<span role="cell"><b>{bmp.esc(e["ticker"])}</b> <em>{bmp.esc(names.get(e["ticker"], ""))}</em></span>'
            f'<span class="tk-side" data-s="{e["dir"]}" role="cell">{bmp.GLYPH}{bmp.esc(t["side"][e["dir"]])}</span>'
            f'<span class="tk-wide" role="cell">{bmp.esc(t["of"](e["lead"], e["total"]))}</span>'
            f'<span class="tk-wide" role="cell">{bmp.esc(t["held"](e["held"], e["live"]))}</span>'
            + "".join(result_cell(results[h][index], h, lang) for h in HORIZONS)
            + "</div>"
        )
    head = "".join(
        f'<span{cls} role="columnheader">{bmp.esc(label)}</span>'
        for label, cls in zip(t["cols"], ("", "", "", ' class="tk-wide"', ' class="tk-wide"'))
    ) + "".join(f'<span class="tk-res" role="columnheader">{bmp.esc(t["horizon"](h))}</span>' for h in HORIZONS)
    body = [
        f'<span class="cmx-detail-kicker">{bmp.esc(t["kicker"])}</span>',
        f'<h1 class="mh-title"><span>{bmp.esc(t["h1"])}</span>'
        f'<span class="cmx-state">{bmp.esc(t["since"](full_date(days[0][0], lang)))}</span></h1>',
        f'<p class="mh-verdict">{bmp.esc(t["lead"])}</p>',
        '<div class="tk-stats">',
        stat(len(days), t["days"](len(days))),
        stat(len(episodes), t["episodes"](len(episodes))),
        *(horizon_stat(stats[h], h, lang) for h in HORIZONS),
        "</div>",
    ]
    if "rate" in main:
        body.append(f'<p class="mh-note">{bmp.esc(t["margin"])}</p>')
    else:
        width = round(main["done"] / MIN_EPISODES * 100, 1)
        body += [
            f'<div class="tk-wait"><span class="tk-lbl">{bmp.esc(t["progress"](main["done"]))}</span>'
            f'<span aria-hidden="true" class="tk-bar"><i style="width:{width}%"></i></span></div>',
            f'<p class="mh-note">{bmp.esc(t["threshold"])}</p>',
        ]
    body.append(f'<h2 class="cmx-detail-kicker tk-h">{bmp.esc(t["table_kicker"])}</h2>')
    if rows:
        body += [
            '<div class="cmx-wrap">',
            '<span class="cmx-bracket tl"></span>',
            '<span class="cmx-bracket tr"></span>',
            '<span class="cmx-bracket bl"></span>',
            '<span class="cmx-bracket br"></span>',
            f'<div aria-label="{bmp.esc(t["table"])}" class="tk-table" role="table">',
            f'<div class="tk-row tk-head" role="row">{head}</div>',
            *rows,
            "</div>",
            "</div>",
            f'<p class="mh-note">{bmp.esc(t["table_note"])}</p>',
        ]
    else:
        body.append(f'<p class="mh-note">{bmp.esc(t["empty"])}</p>')
    recent = [day for day, _, _ in days[-RECENT_DAYS:]]
    body += [
        f'<h2 class="cmx-detail-kicker tk-h">{bmp.esc(t["dates_kicker"])}</h2>',
        f'<nav aria-label="{bmp.esc(t["dates"])}" class="mh-markets tk-days">{day_links(recent, lang)}</nav>',
        f'<p class="mh-note">{bmp.esc(t["dates_note"])}</p>',
    ]
    return bmp.document(lang, t["title"], t["description"], "/track/", head_links, body, trail=((t["h1"], "/track/"),))


def render_day(position, days, layers, instruments, lang, head_links):
    t, b = TEXT[lang], bmp.LANGS[lang]
    day, markets, votes = days[position]
    date = full_date(day, lang)
    rows, aligned = [], 0
    for instrument in instruments:
        ticker = instrument["id"]
        name = bmp.text(instrument["name"], lang, 40)
        market = markets.get(ticker)
        head = (
            f'<a class="cmx-ticker" href="{b["base"]}/{ticker.lower()}/">{bmp.esc(ticker)}</a>'
            f'<span class="cmx-fullname">{bmp.esc(name)}</span>'
        )
        row, c = bmp.render_row(day, market if isinstance(market, dict) else {}, layers, lang, votes, head, name)
        rows.append(row)
        aligned += c["aligned"]
    chip = (
        f'<span class="cmx-state is-aligned">{bmp.esc(t["day_aligned"](aligned, len(instruments)))}</span>'
        if aligned
        else f'<span class="cmx-state">{bmp.esc(t["day_none"])}</span>'
    )
    legend = "".join(
        f'<span class="cmx-legend-item" data-s="{state}"><span class="cmx-glyph"></span>{bmp.esc(b["states"][state])}</span>'
        for state in ("bull", "bear", "flat", "na")
    )
    near = [d for d, _, _ in days[max(0, position - 3):position + 4]]
    step = "".join(
        f'<a class="mh-market" href="{t["base"]}/{days[index][0].isoformat()}/" rel="{rel}">{label}</a>'
        if 0 <= index < len(days) else ""
        for index, rel, label in ((position - 1, "prev", t["earlier"]), (position + 1, "next", t["later"]))
    )
    head_rows = bmp.render_head_rows(layers, lang).replace(
        f'<span class="mh-sr">{bmp.esc(b["day"])}</span>', f'<span class="mh-sr">{bmp.esc(t["market"])}</span>'
    )
    body = [
        f'<span class="cmx-detail-kicker">{bmp.esc(t["day_kicker"])}</span>',
        f'<h1 class="mh-title"><span>{bmp.esc(t["day_h1"](date))}</span>{chip}</h1>',
        f'<nav aria-label="{bmp.esc(t["day_nav"])}" class="mh-markets tk-days">{day_links(near, lang, day)}</nav>',
        '<div class="cmx-wrap">',
        '<span class="cmx-bracket tl"></span>',
        '<span class="cmx-bracket tr"></span>',
        '<span class="cmx-bracket bl"></span>',
        '<span class="cmx-bracket br"></span>',
        f'<div aria-label="{bmp.esc(t["day_table"](date))}" class="cmx" role="table">',
        head_rows,
        *rows,
        "</div>",
        f'<div class="cmx-legend">{legend}<span class="cmx-legend-rule">{bmp.esc(b["legend_rule"])}</span></div>',
        "</div>",
        f'<nav class="tk-step"><a class="mh-market" href="{t["base"]}/">{bmp.esc(t["journal"])}</a>{step}</nav>',
    ]
    return bmp.document(
        lang, t["day_title"](date), t["day_description"](date), f"/track/{day.isoformat()}/", head_links, body,
        robots="noindex, follow", trail=((t["h1"], "/track/"), (date, f"/track/{day.isoformat()}/")),
    )


def journal_moves(moves):
    """Keep provisional prices out of both the result table and the hit counts."""
    if not isinstance(moves, dict) or moves.get("unit") != "percent":
        return {}
    pending = moves.get("pending")
    result = {}
    for ticker, sessions in (moves.get("cells") or {}).items():
        if not isinstance(sessions, dict) or not sessions:
            continue
        # Before confirmation tracking, the latest quote of each market could be intraday.
        waiting = {max(sessions)} if pending is None else set(pending.get(ticker, []))
        result[ticker] = {d: PENDING if d in waiting else v for d, v in sessions.items()}
    return result


def build(snapshot, days, moves, head_source):
    """{path from the site root: page text} of the journal and of every finished day, both languages."""
    head_links = bmp.HEAD_LINKS_RE.findall(head_source)
    if len(head_links) != 2:
        raise ValueError("index.html no longer carries the font and stylesheet links")
    # Every finished day stays: a cut-off would move the start of old episodes and drop their pages
    days = finished(days)
    if not days:
        raise ValueError("the archive has no finished day")
    cells = journal_moves(moves)
    instruments = [i for i in snapshot["instruments"] if re.fullmatch(r"[A-Z0-9]{1,8}", str(i.get("id")))]
    tickers = [i["id"] for i in instruments]
    default_votes = {layer["id"]: layer.get("votes") is True for layer in snapshot["layers"]}
    order = [layer["id"] for layer in snapshot["layers"]]

    def voting(votes):
        return [layer for layer in order if votes.get(layer, default_votes[layer])]

    episodes = find_episodes(days, tickers, voting)
    pages = {}
    for lang, t in TEXT.items():
        layers = [
            {
                "id": layer["id"],
                "label": bmp.text(layer["label"], lang, 24),
                "short": bmp.text(layer.get("short"), lang, 6) or bmp.text(layer["label"], lang, 24),
                "horizon": layer["horizon"],
                "votes": layer.get("votes") is True,
                "scale": bmp.scale(layer.get("scale"), lang),
            }
            for layer in snapshot["layers"]
        ]
        names = {i["id"]: bmp.text(i["name"], lang, 40) for i in instruments}
        base = t["base"].lstrip("/")
        pages[f"{base}/index.html"] = render_journal(days, episodes, names, cells, lang, head_links)
        for position, (day, _, _) in enumerate(days):
            pages[f"{base}/{day.isoformat()}/index.html"] = render_day(position, days, layers, instruments, lang, head_links)
    return pages


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Fail if a journal page is not the current output.")
    args = parser.parse_args(argv)
    try:
        moves = json.loads(MOVES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        moves = None
    pages = build(
        json.loads(bmp.SNAPSHOT_PATH.read_text(encoding="utf-8")),
        bmp.load_days(),
        moves,
        bmp.HEAD_SOURCE.read_text(encoding="utf-8"),
    )
    stale = []
    for base in {t["base"].strip("/") for t in TEXT.values()}:
        for path in sorted((ROOT / base).glob("*/index.html")):
            relative = path.relative_to(ROOT).as_posix()
            if relative in pages or not DAY_RE.fullmatch(path.parent.name):
                continue
            stale.append(relative)
            if not args.check:
                shutil.rmtree(path.parent)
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
        print(f"Stale journal pages: {', '.join(stale)}; run python3 scripts/build_track.py", file=sys.stderr)
        return 1
    print(f"Journal pages: {len(pages)}, {'all current' if not stale else f'{len(stale) - removed} written, {removed} removed'}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
