#!/usr/bin/env python3
"""Canonical unified site header (<header class="site-bar">) and asset versions shared by pages and builders."""

ASSET_VERSIONS = {
    "/css/fonts.css": 1,
    "/css/home.css": 11,
    "/css/matrix.css": 17,
    "/css/ng-moex.css": 20,
    "/css/styles.css": 34,
    "/css/terminal-options.css": 15,
    "/css/terminal-showcase.css": 14,
    "/js/main.js": 30,
    "/js/matrix.js": 7,
    "/js/mcp-demo.js": 3,
    "/js/nav.js": 3,
    "/js/ng-moex-card.js": 5,
    "/js/ng-moex.js": 26,
    "/js/terminal-options.js": 21,
    "/js/terminal.js": 27,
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
        "journal": "Журнал",
        "methodology": "Методика",
        "about": "О проекте",
        "terminal": "Терминал",
        "theme_label": "Переключить тему",
        "music_label": "Включить или выключить музыку",
        "home": "/",
        "base": "",
        "items": (
            ("NG", "Натуральный газ", "NYMEX · COT, опционы, уровни", "/markets/ng/"),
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
        "moex": ("MOEX", "NG ↔ MOEX Calculator", "CME vs MOEX basis spread", "/ng-moex/"),
    },
}


def render_header(
    lang="ru",
    active="home",
    ru_href="/",
    en_href="/en/",
    current_path="",
    home_intro=False,
    show_music=False,
    theme_mode="nav",
):
    """Render the unified fixed top bar HTML.

    theme_mode:
      - 'main': uses onclick="toggleTheme()" (main.js)
      - 'nav': uses data-sb-theme (nav.js standalone crossfade)
    """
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

    dd_rows = []
    for sym, title, desc, href in t["items"]:
        cur = " is-cur" if current_path and current_path.rstrip("/") == href.rstrip("/") else ""
        dd_rows.append(
            f'<a class="sb-dd-item{cur}" href="{href}" role="menuitem">'
            f'<span class="sb-dd-left">'
            f'<span class="sb-dd-title"><span class="sb-dd-sym">{sym}</span> {title}</span>'
            f'<span class="sb-dd-desc">{desc}</span>'
            f'</span></a>'
        )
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
    tr_act = " is-active" if active == "track" else ""
    me_act = " is-active" if active == "methodology" else ""
    ab_act = " is-active" if active == "about" else ""
    tm_act = " is-active" if active == "terminal" else ""

    if lang == "ru":
        ru_link = f'<a aria-current="page" class="language-link active" data-language-link href="{ru_href}" hreflang="ru" lang="ru">RU</a>'
        en_link = f'<a class="language-link" data-language-link href="{en_href}" hreflang="en" lang="en">EN</a>'
    else:
        ru_link = f'<a class="language-link" data-language-link href="{ru_href}" hreflang="ru" lang="ru">RU</a>'
        en_link = f'<a aria-current="page" class="language-link active" data-language-link href="{en_href}" hreflang="en" lang="en">EN</a>'

    if theme_mode == "main":
        theme_btn = f'<button aria-label="{t["theme_label"]}" class="sb-icon-btn theme-toggle" onclick="toggleTheme()" title="{t["theme_label"]}" type="button">{SUN_SVG}{MOON_SVG}</button>'
    else:
        theme_btn = f'<button aria-label="{t["theme_label"]}" class="sb-icon-btn" data-sb-theme title="{t["theme_label"]}" type="button">{SUN_SVG}{MOON_SVG}</button>'

    music_btn = ""
    if show_music:
        music_btn = (
            f'\n<button aria-label="{t["music_label"]}" aria-pressed="false" '
            f'class="sb-icon-btn sb-music-btn music-toggle" onclick="toggleMusic()" '
            f'title="{t["music_label"]}" type="button">{MUSIC_PLAY_SVG}{MUSIC_PAUSE_SVG}</button>'
            '\n<audio id="backgroundMusic" loop="" preload="none">'
            '\n<source src="/song.mp3" type="audio/mpeg"/>'
            '\n</audio>'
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
        theme_btn + music_btn,
        "</div>",
        "</div>",
        "</header>",
    ))


FOOTER_LABELS = {
    "ru": {
        "nav_label": "Навигация в подвале",
        "links": (
            ("Матрица", "/"),
            ("Журнал", "/track/"),
            ("Методика", "/methodology/"),
            ("NG ↔ MOEX", "/ng-moex/"),
            ("Терминал", "/terminal/"),
            ("О проекте", "/about/"),
        ),
        "legal": (
            ("Telegram", "https://t.me/investrolog", True),
            ("Оферта", "/offer/", False),
            ("Приватность", "/privacy/", False),
        ),
        "tagline": "Трейдинг, словно симфония чисел.",
    },
    "en": {
        "nav_label": "Footer navigation",
        "links": (
            ("Matrix", "/en/"),
            ("Journal", "/en/track/"),
            ("Methodology", "/en/methodology/"),
            ("NG ↔ MOEX", "/ng-moex/"),
            ("Terminal", "/en/terminal/"),
            ("About", "/en/about/"),
        ),
        "legal": (
            ("Telegram", "https://t.me/investrolog", True),
            ("Terms", "/en/offer/", False),
            ("Privacy", "/en/privacy/", False),
        ),
        "tagline": "Trading, like a symphony of numbers.",
    },
}


def render_footer(lang="ru"):
    """Render the unified site footer HTML."""
    f = FOOTER_LABELS[lang]
    nav_links = "".join(f'<a href="{href}">{label}</a>' for label, href in f["links"])
    legal_links = "".join(
        f'<a href="{href}" rel="noopener" target="_blank">{label} ↗</a>'
        if ext
        else f'<a href="{href}">{label}</a>'
        for label, href, ext in f["legal"]
    )
    return "\n".join((
        "<footer>",
        f'<nav aria-label="{f["nav_label"]}" class="ft-top">',
        f'<div class="ft-links">{nav_links}</div>',
        f'<div class="ft-legal">{legal_links}</div>',
        "</nav>",
        '<div class="ft-meta">',
        "<span>© 2026 InvestroLog × DataMatrix</span>",
        f'<span class="footer-tagline">{f["tagline"]}</span>',
        "</div>",
        "</footer>",
    ))
