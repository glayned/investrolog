#!/usr/bin/env python3
"""Canonical unified site header (<header class="site-bar">) and asset versions shared by pages and builders."""

ASSET_VERSIONS = {
    "/css/fonts.css": 1,
    "/css/about-portrait.css": 4,
    "/css/btn-primary.css": 1,
    "/css/home.css": 18,
    "/js/ascii-portrait.js": 2,
    "/js/home-demo.js": 2,
    "/css/telegram-topics.css": 2,
    "/js/telegram-topics.js": 1,
    "/css/matrix.css": 24,
    "/css/ng-moex.css": 20,
    "/css/styles.css": 44,
    "/css/radar.css": 12,
    "/css/terminal-options.css": 15,
    "/css/terminal-showcase.css": 24,
    "/js/main.js": 42,
    "/js/matrix.js": 19,
    "/js/mcp-demo.js": 4,
    "/js/nav.js": 15,
    "/js/radar-calendar.js": 1,
    "/js/radar.js": 11,
    "/js/ng-moex-card.js": 5,
    "/js/ng-moex.js": 26,
    "/js/terminal-options.js": 21,
    "/js/terminal.js": 36,
}

NAV_SCRIPT_TAG = f'<script defer src="/js/nav.js?v={ASSET_VERSIONS["/js/nav.js"]}"></script>'

LOGO_SVG = (
    '<svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 32 32">'
    '<rect height="10" rx="1" width="4" x="4" y="14"></rect>'
    '<line stroke-linecap="round" x1="6" x2="6" y1="10" y2="14"></line>'
    '<line stroke-linecap="round" x1="6" x2="6" y1="24" y2="27"></line>'
    '<rect height="12" rx="1" width="4" x="14" y="8"></rect>'
    '<line stroke-linecap="round" x1="16" x2="16" y1="4" y2="8"></line>'
    '<line stroke-linecap="round" x1="16" x2="16" y1="20" y2="24"></line>'
    '<rect height="9" rx="1" width="4" x="24" y="11"></rect>'
    '<line stroke-linecap="round" x1="26" x2="26" y1="7" y2="11"></line>'
    '<line stroke-linecap="round" x1="26" x2="26" y1="20" y2="23"></line>'
    '</svg>'
)

CHEV_SVG = (
    '<svg aria-hidden="true" class="sb-chev" fill="none" stroke="currentColor" '
    'stroke-width="1.8" viewBox="0 0 16 16"><path d="M4 6l4 4 4-4"></path></svg>'
)

SUN_SVG = (
    '<svg aria-hidden="true" class="sb-icon-sun" fill="none" height="16" stroke="currentColor" '
    'stroke-width="1.8" viewBox="0 0 24 24" width="16">'
    '<circle cx="12" cy="12" r="4"></circle>'
    '<path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41"></path>'
    '</svg>'
)

MOON_SVG = (
    '<svg aria-hidden="true" class="sb-icon-moon" fill="none" height="15" stroke="currentColor" '
    'stroke-width="1.8" viewBox="0 0 24 24" width="15">'
    '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>'
    '</svg>'
)

MUSIC_PLAY_SVG = (
    '<svg aria-hidden="true" class="play-icon" fill="none" height="15" stroke="currentColor" '
    'stroke-linecap="round" stroke-linejoin="round" stroke-width="2" viewBox="0 0 24 24" width="15">'
    '<polygon points="6 4 20 12 6 20 6 4"></polygon></svg>'
)

MUSIC_PAUSE_SVG = (
    '<svg aria-hidden="true" class="pause-icon" fill="none" height="15" stroke="currentColor" '
    'stroke-linecap="round" stroke-linejoin="round" stroke-width="2" style="display:none;" viewBox="0 0 24 24" width="15">'
    '<line x1="8" x2="8" y1="5" y2="19"></line><line x1="16" x2="16" y1="5" y2="19"></line></svg>'
)

LABELS = {
    "ru": {
        "nav_label": "Разделы",
        "lang_label": "Язык сайта",
        "markets": "Рынки",
        "radar": "Радар",
        "matrix": "Общая матрица",
        "history": "История по инструментам",
        "journal": "Журнал",
        "methodology": "Методика",
        "about": "О проекте",
        "terminal": "Terminal",
        "theme_label": "Переключить тему",
        "music_label": "Включить или выключить музыку",
        "home": "/",
        "base": "",
        "items": (
            ("NG", "Нат газ", "NYMEX · COT, опционы, уровни", "/markets/ng/"),
            ("CL", "Нефть WTI", "NYMEX · позиционирование и сентимент", "/markets/cl/"),
            ("GC", "Золото", "COMEX · слои согласия", "/markets/gc/"),
            ("SI", "Серебро", "COMEX · волатильность и поток", "/markets/si/"),
            ("CC", "Какао", "ICE · история сигналов", "/markets/cc/"),
            ("KC", "Кофе", "ICE · история сигналов", "/markets/kc/"),
        ),
        "moex": ("MOEX", "Калькулятор NG ↔ MOEX", "Спред базиса CME и Мосбиржи", "/ng-moex/"),
    },
    "en": {
        "nav_label": "Sections",
        "lang_label": "Site language",
        "markets": "Markets",
        "radar": "Radar",
        "matrix": "Consensus matrix",
        "history": "History by instrument",
        "journal": "Journal",
        "methodology": "Methodology",
        "about": "About",
        "terminal": "Terminal",
        "theme_label": "Toggle theme",
        "music_label": "Toggle music",
        "home": "/en/",
        "base": "/en",
        "items": (
            ("NG", "Natural Gas", "NYMEX · COT, options, levels", "/en/markets/ng/"),
            ("CL", "WTI Crude Oil", "NYMEX · positioning & sentiment", "/en/markets/cl/"),
            ("GC", "Gold", "COMEX · consensus layers", "/en/markets/gc/"),
            ("SI", "Silver", "COMEX · volatility & flow", "/en/markets/si/"),
            ("CC", "Cocoa", "ICE · signal history", "/en/markets/cc/"),
            ("KC", "Coffee", "ICE · signal history", "/en/markets/kc/"),
        ),
        "moex": ("MOEX", "NG ↔ MOEX Calculator (RU)", "CME vs MOEX basis spread", "/ng-moex/"),
    },
}


def render_header(
    lang="ru",
    active="home",
    ru_href="/",
    en_href="/en/",
    current_path="",
    home_intro=False,
):
    """Render the unified fixed top bar HTML."""
    t = LABELS[lang]
    base = t["base"]

    if home_intro:
        brand = (
            f'<a class="sb-brand" href="{t["home"]}" onclick="event.preventDefault();triggerCodeAnimation(true)" title="InvestroLog">'
            f'<span class="sb-brand-mark">{LOGO_SVG}<span>InvestroLog</span></span>'
            f'<span class="sb-brand-code" id="codeText"></span>'
            '</a>'
        )
    else:
        brand = (
            f'<a class="sb-brand" href="{t["home"]}">'
            f'<span class="sb-brand-mark">{LOGO_SVG}<span>InvestroLog</span></span>'
            '</a>'
        )

    dd_rows = [
        f'<a class="sb-dd-item" href="{base}/#matrix-table" role="menuitem">'
        f'<span class="sb-dd-title">{t["matrix"]}</span></a>',
        '<div class="sb-dd-sep" role="separator"></div>',
        f'<div class="sb-history">{t["history"]}</div>',
        '<div class="sb-symbols" role="group">',
    ]
    for sym, title, desc, href in t["items"]:
        cur = " is-cur" if current_path and current_path.rstrip("/") == href.rstrip("/") else ""
        dd_rows.append(
            f'<a class="sb-dd-item{cur}" href="{href}" role="menuitem" title="{desc}">'
            f'<span class="sb-dd-title"><span class="sb-dd-sym">{sym}</span> {title}</span>'
            f'</a>'
        )
    dd_rows.append('</div>')
    msym, mtitle, mdesc, mhref = t["moex"]
    mcur = " is-cur" if current_path and current_path.rstrip("/") == mhref.rstrip("/") else ""
    dd_rows.append('<div class="sb-dd-sep" role="separator"></div>')
    dd_rows.append(
        f'<a class="sb-dd-item{mcur}" href="{mhref}" role="menuitem">'
        f'<span class="sb-dd-left">'
        f'<span class="sb-dd-title"><span class="sb-dd-sym">{msym}</span> {mtitle}</span>'
        f'<span class="sb-dd-desc">{mdesc}</span>'
        f'</span></a>'
    )

    m_act = " is-active" if active == "markets" else ""
    radar_act = " is-active" if active == "radar" else ""
    tr_act = " is-active" if active == "track" else ""
    me_act = " is-active" if active == "methodology" else ""
    ab_act = " is-active" if active == "about" else ""
    tm_act = " is-active" if active == "terminal" else ""

    if lang == "ru":
        ru_link = f'<a aria-current="page" class="language-link active" data-language-link href="{ru_href}" hreflang="ru" lang="ru">RU</a>'
        hint = ' aria-label="English home page" title="English home page"' if en_href == "/en/" and ru_href != "/" else ""
        en_link = f'<a class="language-link" data-language-link href="{en_href}" hreflang="en" lang="en"{hint}>EN</a>'
    else:
        ru_link = f'<a class="language-link" data-language-link href="{ru_href}" hreflang="ru" lang="ru">RU</a>'
        en_link = f'<a aria-current="page" class="language-link active" data-language-link href="{en_href}" hreflang="en" lang="en">EN</a>'

    theme_btn = f'<button aria-label="{t["theme_label"]}" class="sb-icon-btn theme-toggle" data-sb-theme title="{t["theme_label"]}" type="button">{SUN_SVG}{MOON_SVG}</button>'
    music_btn = (
        f'<button aria-label="{t["music_label"]}" aria-pressed="false" '
        f'class="sb-icon-btn sb-music-btn music-toggle" '
        f'title="{t["music_label"]}" type="button">{MUSIC_PLAY_SVG}{MUSIC_PAUSE_SVG}</button>'
    )

    return "\n".join((
        f'<header class="site-bar" data-active="{active}">',
        '<div class="sb-inner">',
        brand,
        f'<nav aria-label="{t["nav_label"]}" class="sb-nav">',
        '<div class="sb-dd-wrap">',
        f'<button aria-expanded="false" aria-haspopup="menu" class="sb-tab{m_act}" data-sb-markets-btn type="button">{t["markets"]} {CHEV_SVG}</button>',
        '<div class="sb-dd" data-sb-markets-menu role="menu">',
        *dd_rows,
        '</div>',
        '</div>',
        f'<a class="sb-tab{radar_act}" href="{base}/radar/">{t["radar"]}</a>',
        f'<a class="sb-tab{tr_act}" href="{base}/track/">{t["journal"]}</a>',
        f'<a class="sb-tab{me_act}" href="{base}/methodology/">{t["methodology"]}</a>',
        f'<a class="sb-tab{ab_act}" href="{base}/about/">{t["about"]}</a>',
        '</nav>',
        '<div class="sb-actions">',
        f'<a class="sb-cta{tm_act}" href="{base}/terminal/">{t["terminal"]}</a>',
        f'<nav aria-label="{t["lang_label"]}" class="sb-lang">',
        ru_link,
        en_link,
        '</nav>',
        theme_btn,
        music_btn,
        '<audio id="backgroundMusic" loop preload="none" data-src="/song.mp3"></audio>',
        "</div>",
        "</div>",
        "</header>",
    ))


FOOTER_LABELS = {
    "ru": {
        "home": "/",
        "nav_label": "Навигация в подвале",
        "desc": "Матрица согласия, опционные уровни и макро-календарь по шести сырьевым рынкам.",
        "sections_title": "Разделы",
        "markets_title": "Рынки",
        "project_title": "Проект",
        "links": (
            ("Матрица", "/"),
            ("Радар", "/radar/"),
            ("Журнал", "/track/"),
            ("Методика", "/methodology/"),
            ("Терминал", "/terminal/"),
        ),
        "markets": (
            ("NG", "Газ", "/markets/ng/"),
            ("CL", "Нефть", "/markets/cl/"),
            ("GC", "Золото", "/markets/gc/"),
            ("SI", "Серебро", "/markets/si/"),
            ("CC", "Какао", "/markets/cc/"),
            ("KC", "Кофе", "/markets/kc/"),
        ),
        "legal": (
            ("О проекте", "/about/"),
            ("Контакты", "/about/#contact"),
            ("Оферта", "/offer/"),
            ("Приватность", "/privacy/"),
        ),
        "tagline": "Трейдинг, словно симфония чисел.",
    },
    "en": {
        "home": "/en/",
        "nav_label": "Footer navigation",
        "desc": "Consensus matrix, options structure, and macro calendar across six commodity markets.",
        "sections_title": "Sections",
        "markets_title": "Markets",
        "project_title": "Project",
        "links": (
            ("Matrix", "/en/"),
            ("Radar", "/en/radar/"),
            ("Journal", "/en/track/"),
            ("Methodology", "/en/methodology/"),
            ("Terminal", "/en/terminal/"),
        ),
        "markets": (
            ("NG", "Gas", "/en/markets/ng/"),
            ("CL", "Oil", "/en/markets/cl/"),
            ("GC", "Gold", "/en/markets/gc/"),
            ("SI", "Silver", "/en/markets/si/"),
            ("CC", "Cocoa", "/en/markets/cc/"),
            ("KC", "Coffee", "/en/markets/kc/"),
        ),
        "legal": (
            ("About", "/en/about/"),
            ("Contacts", "/en/about/#contact"),
            ("Terms", "/en/offer/"),
            ("Privacy", "/en/privacy/"),
        ),
        "tagline": "Trading, like a symphony of numbers.",
    },
}


def render_footer(lang="ru"):
    """Render the unified site footer HTML."""
    f = FOOTER_LABELS[lang]

    def links(group):
        return "".join(f'<a href="{href}">{label}</a>' for label, href in f[group])

    markets = "".join(
        f'<a href="{href}"><span class="ft-sym">{sym}</span><span class="ft-mkt-name">{name}</span></a>'
        for sym, name, href in f["markets"]
    )

    return "\n".join((
        "<footer>",
        '<div class="ft-grid">',
        '<div class="ft-brand-col">',
        f'<a class="ft-brand" href="{f["home"]}">{LOGO_SVG}<span>InvestroLog</span></a>',
        f'<p class="ft-desc">{f["desc"]}</p>',
        '<span class="ft-exchanges">CME · ICE · CBOE · MOEX</span>',
        "</div>",
        f'<nav aria-label="{f["nav_label"]}" class="ft-nav">',
        '<div class="ft-col ft-col-sections">',
        f'<div class="ft-heading">{f["sections_title"]}</div>',
        f'<div class="ft-links">{links("links")}</div>',
        "</div>",
        '<div class="ft-col ft-col-markets">',
        f'<div class="ft-heading">{f["markets_title"]}</div>',
        f'<div class="ft-markets">{markets}</div>',
        "</div>",
        '<div class="ft-col ft-col-legal">',
        f'<div class="ft-heading">{f["project_title"]}</div>',
        f'<div class="ft-legal">{links("legal")}</div>',
        "</div>",
        "</nav>",
        "</div>",
        '<div class="ft-meta">',
        "<span>© 2027 InvestroLog × DataMatrix</span>",
        f'<span class="footer-tagline">{f["tagline"]}</span>',
        "</div>",
        "</footer>",
    ))
