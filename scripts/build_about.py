#!/usr/bin/env python3
"""Generate the English About page (en/about/index.html) from about/index.html.

The About page keeps what the home page showed before the matrix took its
place: skills, projects, contacts and the order form.
"""

import argparse
import json
import re
import sys

from build_locales import FOOTER_RE, ROOT, SITE_BAR_RE, replace_once
from site_header import render_footer, render_header


SOURCE_PATH = ROOT / "about" / "index.html"
LOCALE_PATH = ROOT / "locales" / "en.json"
OUTPUT_PATH = ROOT / "en" / "about" / "index.html"
LANGUAGE_REDIRECT_RE = re.compile(r"<script data-lang-redirect>.*?</script>\n", re.S)
TITLE = "About — InvestroLog × DataMatrix"
DESCRIPTION = (
    "About InvestroLog × DataMatrix and its author Dmitry Maltsev: capabilities, working modules "
    "of the trading system, contacts and custom development."
)
STRUCTURAL_REPLACEMENTS = (
    ('<html data-theme="dark" lang="ru" translate="no">', '<html data-theme="dark" lang="en" translate="no">'),
    ('<link href="https://investrolog.pro/about/" rel="canonical"/>',
     '<link href="https://investrolog.pro/en/about/" rel="canonical"/>'),
    ('<meta content="https://investrolog.pro/about/" property="og:url"/>',
     '<meta content="https://investrolog.pro/en/about/" property="og:url"/>'),
    ('<meta content="ru_RU" property="og:locale"/>', '<meta content="en_US" property="og:locale"/>'),
    ('<meta content="en_US" property="og:locale:alternate"/>', '<meta content="ru_RU" property="og:locale:alternate"/>'),
    ('<meta content="https://investrolog.pro/og.jpg" property="og:image"/>',
     '<meta content="https://investrolog.pro/og-en.jpg" property="og:image"/>'),
    ('<meta content="https://investrolog.pro/og.jpg" name="twitter:image"/>',
     '<meta content="https://investrolog.pro/og-en.jpg" name="twitter:image"/>'),
    ('"url": "https://investrolog.pro/",\n      "sameAs"', '"url": "https://investrolog.pro/en/",\n      "sameAs"'),
    ('"name": "Дмитрий Мальцев"', '"name": "Dmitry Maltsev"'),
    ('"alternateName": [\n        "Dmitry Maltsev",', '"alternateName": [\n        "Дмитрий Мальцев",'),
    ('<p class="hero-eyebrow"><a href="/">', '<p class="hero-eyebrow"><a href="/en/">'),
    ("<h1>О проекте</h1>", "<h1>About</h1>"),
    ('<script type="application/ld+json">{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": 1, "name": "InvestroLog × DataMatrix", "item": "https://investrolog.pro/"}, {"@type": "ListItem", "position": 2, "name": "О проекте", "item": "https://investrolog.pro/about/"}]}</script>',
     '<script type="application/ld+json">{"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": 1, "name": "InvestroLog × DataMatrix", "item": "https://investrolog.pro/en/"}, {"@type": "ListItem", "position": 2, "name": "About", "item": "https://investrolog.pro/en/about/"}]}</script>'),
    ('<a class="btn" href="#projects">Проекты</a>', '<a class="btn" href="#projects">Projects</a>'),
    ('<a class="btn" href="/terminal/">Терминал</a>', '<a class="btn" href="/en/terminal/">Terminal</a>'),
)
META_RE = (
    (r"<title>.*?</title>", f"<title>{TITLE}</title>"),
    (r'<meta content="[^"]*" name="description"/>', f'<meta content="{DESCRIPTION}" name="description"/>'),
    (r'<meta content="[^"]*" property="og:title"/>', f'<meta content="{TITLE}" property="og:title"/>'),
    (r'<meta content="[^"]*" property="og:description"/>', f'<meta content="{DESCRIPTION}" property="og:description"/>'),
    (r'<meta content="[^"]*" property="og:image:alt"/>', f'<meta content="{TITLE}" property="og:image:alt"/>'),
    (r'<meta content="[^"]*" name="twitter:title"/>', f'<meta content="{TITLE}" name="twitter:title"/>'),
    (r'<meta content="[^"]*" name="twitter:description"/>', f'<meta content="{DESCRIPTION}" name="twitter:description"/>'),
)


def render_english(source, locale):
    html, redirects = LANGUAGE_REDIRECT_RE.subn("", source)
    if redirects != 1:
        raise ValueError(f"Expected one language redirect script, found {redirects}")
    html, bars = SITE_BAR_RE.subn(
        lambda _: render_header(
            lang="en",
            active="about",
            ru_href="/about/",
            en_href="/en/about/",
            current_path="/en/about/",
        ),
        html,
    )
    if bars != 1:
        raise ValueError(f"Expected one site-bar header, found {bars}")
    html, footers = FOOTER_RE.subn(lambda _: render_footer("en"), html)
    if footers != 1:
        raise ValueError(f"Expected one footer, found {footers}")
    for source_text, target_text in STRUCTURAL_REPLACEMENTS:
        html = replace_once(html, source_text, target_text)
    for pattern, target_text in META_RE:
        html, count = re.subn(pattern, lambda _: target_text, html)
        if count != 1:
            raise ValueError(f"Expected one match of {pattern!r}, found {count}")
    html = replace_once(
        html,
        '"description": "Дмитрий Мальцев — трейдер-исследователь, Python-разработчик и автор проекта InvestroLog × DataMatrix."',
        f'"description": "{locale["person_description"]}"',
    )
    html = replace_once(
        html,
        '"jobTitle": "Трейдер-исследователь, Python-разработчик, AI Automation Specialist"',
        f'"jobTitle": "{locale["job_title"]}"',
    )
    for source_text in sorted(locale["replacements"], key=len, reverse=True):
        html = html.replace(source_text, locale["replacements"][source_text])
    return html


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if en/about/index.html is stale.")
    args = parser.parse_args()

    english = render_english(
        SOURCE_PATH.read_text(encoding="utf-8"),
        json.loads(LOCALE_PATH.read_text(encoding="utf-8")),
    )
    if args.check:
        if not OUTPUT_PATH.exists() or OUTPUT_PATH.read_text(encoding="utf-8") != english:
            print("en/about/index.html is stale; run python3 scripts/build_about.py", file=sys.stderr)
            return 1
        print("The English About page is current.")
        return 0
    OUTPUT_PATH.write_text(english, encoding="utf-8")
    print("Generated en/about/index.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
