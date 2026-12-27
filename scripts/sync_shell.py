#!/usr/bin/env python3
"""Synchronize the shared <header class="site-bar"> and versioned /css/*, /js/* ?v= tags across all HTML pages.

Usage:
    python3 scripts/sync_shell.py          # update stale headers and ?v= versions in place
    python3 scripts/sync_shell.py --check  # exit 1 if any page is stale or references an unknown versioned asset
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from site_header import ASSET_VERSIONS, render_footer, render_header

HEADER_RE = re.compile(r'<header\b[^>]*\bclass="[^"]*\bsite-bar\b[^"]*"[^>]*>.*?</header>', re.S)
FOOTER_RE = re.compile(r"<footer>.*?</footer>", re.S)
ASSET_VER_RE = re.compile(r'(/(?:css|js)/[a-z0-9._-]+)\?v=([0-9]+)')
NO_SHELL_PAGES = frozenset({
    "terminal/options/index.html",
    "en/terminal/options/index.html",
})


def iter_html_pages(root: Path = ROOT) -> list[Path]:
    pages = []
    for path in sorted(root.rglob("*.html")):
        rel = path.relative_to(root).as_posix()
        if rel.startswith("next/") or rel.startswith(".git/"):
            continue
        pages.append(path)
    return pages


def header_params_for(rel_posix: str) -> dict:
    is_en = rel_posix.startswith("en/")
    lang = "en" if is_en else "ru"
    if rel_posix == "index.html":
        norm = "/"
    elif rel_posix.endswith("/index.html"):
        norm = "/" + rel_posix[: -len("index.html")]
    else:
        norm = "/" + rel_posix

    ru_path = norm[3:] if is_en else norm
    if not ru_path:
        ru_path = "/"
    en_path = norm if is_en else ("/en" + norm)

    if ru_path == "/404.html":
        return {
            "lang": lang,
            "active": "",
            "ru_href": "/",
            "en_href": "/en/",
            "current_path": norm,
            "home_intro": False,
            "show_music": False,
        }
    if rel_posix == "ng-moex/index.html":
        return {
            "lang": "ru",
            "active": "markets",
            "ru_href": "/ng-moex/",
            "en_href": "/en/",
            "current_path": "/ng-moex/",
            "home_intro": False,
            "show_music": False,
        }
    if rel_posix in ("index.html", "en/index.html"):
        return {
            "lang": lang,
            "active": "home",
            "ru_href": "/",
            "en_href": "/en/",
            "current_path": norm,
            "home_intro": True,
            "show_music": True,
        }
    if rel_posix in ("about/index.html", "en/about/index.html"):
        return {
            "lang": lang,
            "active": "about",
            "ru_href": "/about/",
            "en_href": "/en/about/",
            "current_path": norm,
            "home_intro": False,
            "show_music": False,
        }

    if ru_path.startswith("/markets/"):
        active = "markets"
    elif ru_path.startswith("/track/"):
        active = "track"
    elif ru_path.startswith("/methodology/"):
        active = "methodology"
    elif ru_path.startswith("/terminal/"):
        active = "terminal"
    else:
        active = ""

    return {
        "lang": lang,
        "active": active,
        "ru_href": ru_path,
        "en_href": en_path,
        "current_path": norm,
        "home_intro": False,
        "show_music": False,
    }


def sync_page_text(
    rel_posix: str, text: str, versions: dict[str, int] = ASSET_VERSIONS
) -> tuple[str, list[str], bool, bool]:
    unknown: list[str] = []

    def replace_asset(match: re.Match[str]) -> str:
        asset = match.group(1)
        if asset not in versions:
            unknown.append(asset)
            return match.group(0)
        return f"{asset}?v={versions[asset]}"

    updated = ASSET_VER_RE.sub(replace_asset, text)

    missing_header = missing_footer = False
    if rel_posix not in NO_SHELL_PAGES:
        sections = [updated]
        marker = '<template id="not-found-en">'
        if rel_posix == "404.html":
            sections = updated.split(marker, 1)
            if len(sections) != 2:
                return updated, sorted(set(unknown)), True, True
        for i, section in enumerate(sections):
            params = header_params_for(("en/" if i else "") + rel_posix)
            section, headers = HEADER_RE.subn(lambda _: render_header(**params), section, count=1)
            sections[i], footers = FOOTER_RE.subn(lambda _: render_footer(params["lang"]), section, count=1)
            missing_header |= not headers
            missing_footer |= not footers
        updated = marker.join(sections)

    return updated, sorted(set(unknown)), missing_header, missing_footer


def verify_assets_exist(root: Path = ROOT, versions: dict[str, int] = ASSET_VERSIONS) -> list[str]:
    missing = []
    for asset in sorted(versions):
        target = root / asset.lstrip("/")
        if not target.is_file():
            missing.append(asset)
    return missing


def sync_all(root: Path = ROOT, check: bool = False, versions: dict[str, int] = ASSET_VERSIONS) -> int:
    missing = verify_assets_exist(root, versions)
    if missing:
        for asset in missing:
            print(f"Missing asset listed in ASSET_VERSIONS: {asset}", file=sys.stderr)
        return 1

    pages = iter_html_pages(root)
    stale: list[str] = []
    unknown_refs: list[tuple[str, list[str]]] = []
    missing_headers: list[str] = []
    missing_footers: list[str] = []
    changed = 0

    for path in pages:
        rel = path.relative_to(root).as_posix()
        original = path.read_text(encoding="utf-8")
        updated, unknown, missing_header, missing_footer = sync_page_text(rel, original, versions)
        if unknown:
            unknown_refs.append((rel, unknown))
        if missing_header:
            missing_headers.append(rel)
        if missing_footer:
            missing_footers.append(rel)
        if updated != original:
            if check:
                stale.append(rel)
            else:
                path.write_text(updated, encoding="utf-8")
                changed += 1

    if unknown_refs:
        for rel, assets in unknown_refs:
            print(f"{rel}: versioned asset not in ASSET_VERSIONS: {', '.join(assets)}", file=sys.stderr)
        return 1

    if missing_headers:
        for rel in missing_headers:
            print(f'{rel}: missing <header class="site-bar">', file=sys.stderr)
        return 1

    if missing_footers:
        for rel in missing_footers:
            print(f"{rel}: missing <footer>", file=sys.stderr)
        return 1

    if check:
        if stale:
            print(f"Stale header or ?v= asset version in {len(stale)} file(s):", file=sys.stderr)
            for rel in stale:
                print(f"  {rel}", file=sys.stderr)
            print("Run: python3 scripts/sync_shell.py", file=sys.stderr)
            return 1
        print(f"Shared headers and asset versions are current across {len(pages)} HTML pages.")
        return 0

    print(f"Updated {changed} of {len(pages)} HTML pages.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync shared site header and ?v= asset versions across HTML pages.")
    parser.add_argument("--check", action="store_true", help="Check whether all HTML pages are current without writing.")
    args = parser.parse_args(argv)
    return sync_all(ROOT, check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
