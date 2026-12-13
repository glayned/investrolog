#!/usr/bin/env python3

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "index.html"
LOCALE_PATH = ROOT / "locales" / "en.json"
HOME_LOCALE_PATH = ROOT / "locales" / "home.en.json"
OUTPUT_PATH = ROOT / "en" / "index.html"
LANGUAGE_REDIRECT_RE = re.compile(r"<script data-lang-redirect>.*?</script>\n", re.S)
CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]+[^<>\n\"]*")


class VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden_depth = 0
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden_depth += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"}:
            self.hidden_depth -= 1

    def handle_data(self, data):
        if not self.hidden_depth:
            self.text.append(data)


def replace_once(html, source, target):
    count = html.count(source)
    if count != 1:
        raise ValueError(f"Expected one occurrence of {source!r}, found {count}")
    return html.replace(source, target)


def render_english(source, locale, own):
    html, redirects = LANGUAGE_REDIRECT_RE.subn("", source)
    if redirects != 1:
        raise ValueError(f"Expected one language redirect script, found {redirects}")
    structural_replacements = (
        ('<html data-theme="dark" lang="ru" translate="no">', '<html data-theme="dark" lang="en" translate="no">'),
        (
            '<link href="https://investrolog.pro/" rel="canonical"/>',
            '<link href="https://investrolog.pro/en/" rel="canonical"/>',
        ),
        (
            '<meta content="https://investrolog.pro/" property="og:url"/>',
            '<meta content="https://investrolog.pro/en/" property="og:url"/>',
        ),
        (
            '<meta content="ru_RU" property="og:locale"/>',
            '<meta content="en_US" property="og:locale"/>',
        ),
        (
            '<meta content="en_US" property="og:locale:alternate"/>',
            '<meta content="ru_RU" property="og:locale:alternate"/>',
        ),
        (
            '<meta content="https://investrolog.pro/og.jpg" property="og:image"/>',
            '<meta content="https://investrolog.pro/og-en.jpg" property="og:image"/>',
        ),
        (
            '<meta content="https://investrolog.pro/og.jpg" name="twitter:image"/>',
            '<meta content="https://investrolog.pro/og-en.jpg" name="twitter:image"/>',
        ),
        ('"url": "https://investrolog.pro/",\n      "sameAs"', '"url": "https://investrolog.pro/en/",\n      "sameAs"'),
        ('"name": "Дмитрий Мальцев"', '"name": "Dmitry Maltsev"'),
        (
            '"alternateName": [\n        "Dmitry Maltsev",',
            '"alternateName": [\n        "Дмитрий Мальцев",',
        ),
        (
            '<a aria-current="page" class="language-link active" data-language-link href="/" hreflang="ru" lang="ru">RU</a>\n'
            '<a class="language-link" data-language-link href="/en/" hreflang="en" lang="en">EN</a>',
            '<a class="language-link" data-language-link href="/" hreflang="ru" lang="ru">RU</a>\n'
            '<a aria-current="page" class="language-link active" data-language-link href="/en/" hreflang="en" lang="en">EN</a>',
        ),
        ('<a class="site-nav-link" href="/about/">', '<a class="site-nav-link" href="/en/about/">'),
        ('<a class="site-nav-link" href="/methodology/">', '<a class="site-nav-link" href="/en/methodology/">'),
        ('<a class="site-nav-link" href="/markets/ng/">', '<a class="site-nav-link" href="/en/markets/ng/">'),
        ('<a href="/privacy/">', '<a href="/en/privacy/">'),
        ('<a href="/methodology/">', '<a href="/en/methodology/">'),
        ('<a class="site-nav-link" href="/track/">', '<a class="site-nav-link" href="/en/track/">'),
        ('<a href="/track/">', '<a href="/en/track/">'),
        ('<a class="nav-cta" href="/terminal/">', '<a class="nav-cta" href="/en/terminal/">'),
        ('<a class="btn btn-primary" href="/terminal/">', '<a class="btn btn-primary" href="/en/terminal/">'),
        (
            '<span>© 2026 InvestroLog × DataMatrix · ИНН 774332568101 · <a href="/offer/">Оферта и реквизиты</a></span>',
            '<span>© 2026 InvestroLog × DataMatrix · INN 774332568101 · <a href="/en/offer/">Offer &amp; details</a></span>',
        ),
    )
    for source_text, target_text in structural_replacements:
        html = replace_once(html, source_text, target_text)

    metadata_replacements = {
        '<title>InvestroLog × DataMatrix — матрица согласия по сырьевым рынкам</title>':
            f'<title>{locale["title"]}</title>',
        '<meta content="Открытая матрица согласия по шести рынкам: газ, нефть, золото, серебро, какао, кофе. Семь слоёв данных — COT, опционы, сентимент, поток объёма, уровни. Проект Дмитрия Мальцева." name="description"/>':
            f'<meta content="{locale["description"]}" name="description"/>',
        '<meta content="InvestroLog × DataMatrix — матрица согласия по сырьевым рынкам" property="og:title"/>':
            f'<meta content="{locale["og_title"]}" property="og:title"/>',
        '<meta content="Открытая матрица согласия по шести рынкам: газ, нефть, золото, серебро, какао, кофе. Семь слоёв данных — COT, опционы, сентимент, поток объёма, уровни. Проект Дмитрия Мальцева." property="og:description"/>':
            f'<meta content="{locale["og_description"]}" property="og:description"/>',
        '<meta content="InvestroLog × DataMatrix — Дмитрий Мальцев" property="og:image:alt"/>':
            f'<meta content="{locale["og_image_alt"]}" property="og:image:alt"/>',
        '<meta content="InvestroLog × DataMatrix — матрица согласия по сырьевым рынкам" name="twitter:title"/>':
            f'<meta content="{locale["og_title"]}" name="twitter:title"/>',
        '<meta content="Открытая матрица согласия по шести рынкам: газ, нефть, золото, серебро, какао, кофе. Семь слоёв данных — COT, опционы, сентимент, поток объёма, уровни. Проект Дмитрия Мальцева." name="twitter:description"/>':
            f'<meta content="{locale["og_description"]}" name="twitter:description"/>',
        '"description": "Дмитрий Мальцев — трейдер-исследователь, Python-разработчик и автор проекта InvestroLog × DataMatrix."':
            f'"description": "{locale["person_description"]}"',
        '"description": "Открытая матрица согласия по шести сырьевым рынкам: семь слоёв данных. Пять голосуют — позиционирование COT, опционы, сентимент, поток объёма и уровни; два дают контекст — MOEX и волатильность. Исследовательский проект Дмитрия Мальцева."':
            '"description": "An open consensus matrix for six commodity markets: seven data layers. Five vote — COT positioning, options, sentiment, volume flow and levels; two give context — MOEX and volatility. A research project by Dmitry Maltsev."',
        '"jobTitle": "Трейдер-исследователь, Python-разработчик, AI Automation Specialist"':
            f'"jobTitle": "{locale["job_title"]}"',
    }
    for source_text, target_text in metadata_replacements.items():
        html = replace_once(html, source_text, target_text)

    # locales/en.json is shared with the About page; locales/home.en.json belongs to this page alone.
    for source_text in own:
        if source_text not in html:
            raise ValueError(f"Translation source is missing: {source_text!r}")
    replacements = {key: value for key, value in locale["replacements"].items() if key in html}
    replacements.update(own)
    for source_text in sorted(replacements, key=len, reverse=True):
        html = html.replace(source_text, replacements[source_text])

    leftover = CYRILLIC_RE.search(html.split("</head>", 1)[1])
    if leftover:
        raise ValueError(f"Untranslated text remains on the English page: {leftover.group(0)!r}")
    return html


def validate(source, english):
    required_source = (
        'lang="ru"',
        'rel="canonical"',
        'hreflang="ru"',
        'hreflang="en"',
        'hreflang="x-default"',
        'href="/en/"',
        'src="/js/main.js',
        'href="/css/styles.css',
        '<script data-lang-redirect>',
    )
    required_english = (
        'lang="en"',
        '<link href="https://investrolog.pro/en/" rel="canonical"/>',
        '<meta content="https://investrolog.pro/en/" property="og:url"/>',
        '<meta content="en_US" property="og:locale"/>',
        'href="/" hreflang="ru"',
        'href="/en/" hreflang="en"',
        'src="/js/main.js',
        'href="/css/styles.css',
    )
    for marker in required_source:
        if marker not in source:
            raise ValueError(f"RU page is missing required marker: {marker}")
    for marker in required_english:
        if marker not in english:
            raise ValueError(f"EN page is missing required marker: {marker}")
    if "data-lang-redirect" in english:
        raise ValueError("EN page must not contain the language redirect")
    for relative_asset in ('href="css/', 'src="js/', 'src="song.mp3"'):
        if relative_asset in source or relative_asset in english:
            raise ValueError(f"Locale-dependent asset path found: {relative_asset}")

    parser = VisibleTextParser()
    parser.feed(english)
    visible_cyrillic = re.findall(r"[А-Яа-яЁё]", " ".join(parser.text))
    if visible_cyrillic:
        raise ValueError("Visible Cyrillic text remains on the English page")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail if en/index.html is not the current generated output.",
    )
    args = parser.parse_args()

    source = SOURCE_PATH.read_text(encoding="utf-8")
    locale = json.loads(LOCALE_PATH.read_text(encoding="utf-8"))
    own = json.loads(HOME_LOCALE_PATH.read_text(encoding="utf-8"))["replacements"]
    english = render_english(source, locale, own)
    validate(source, english)

    if args.check:
        if not OUTPUT_PATH.exists() or OUTPUT_PATH.read_text(encoding="utf-8") != english:
            print("en/index.html is stale; run python3 scripts/build_locales.py", file=sys.stderr)
            raise SystemExit(1)
        print("Localized pages and SEO markers are current.")
        return

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(english, encoding="utf-8")
    print(f"Generated {OUTPUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
