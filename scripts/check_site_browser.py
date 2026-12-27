"""Run with Playwright and system Chrome. Save CI screenshots outside the site tree."""

import json
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from ng_card_autopost import ROOT, local_site


def header(page, output, lang, width):
    code = page.locator("#codeText")
    expect(code).to_have_text("signals()" if width <= 1024 else "signals = parse(report)")
    page.evaluate("document.fonts.ready")
    for state, mark in (("typing", code), ("logo", page.locator(".sb-brand-mark"))):
        expect(mark).to_have_css("opacity", "1")
        page.locator(".site-bar").screenshot(path=output / f"{lang}-{width}-{state}.png")
        expect(mark).to_be_visible()
        assert mark.evaluate("e => e.scrollWidth <= e.clientWidth"), (width, state)
        box = mark.bounding_box()
        right = box["x"] + box["width"]
        selectors = [".sb-cta", ".sb-lang", "[data-sb-theme]", ".sb-music-btn"]
        if width > 768:
            selectors.insert(0, ".sb-nav")
        for selector in selectors:
            box = page.locator(selector).bounding_box()
            assert box and box["width"] >= 28 and right <= box["x"] + 0.5, (width, state, selector, box)
            right = box["x"] + box["width"]
        assert right <= width, (width, state, right)


def escape(page, trigger, menu):
    button = page.locator(trigger)
    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    page.locator(menu + " a").first.focus()
    page.keyboard.press("Escape")
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(button).to_be_focused()


def header_geometry(page):
    page.evaluate("document.fonts.ready")
    return page.locator(".sb-brand, .sb-nav, .sb-cta, .sb-lang, [data-sb-theme], .sb-music-btn").evaluate_all(
        "items => items.map(e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })"
    )


def music_controls(page):
    button = page.locator(".sb-music-btn")
    expect(button).to_have_attribute("aria-pressed", "false")
    page.evaluate("document.querySelector('#backgroundMusic').muted = true")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "true")
    page.wait_for_function("document.querySelector('#backgroundMusic').currentTime > 0")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "false")
    assert page.locator("#backgroundMusic").evaluate("audio => audio.paused")


def jump(page, home):
    page.locator('.sb-bnav a[href$="#matrix-table"]').click()
    expect(page).to_have_url(home + "#matrix-table")
    expect(page.locator(".cmx-row[data-r]")).to_have_count(6)
    page.wait_for_function("""() => {
        const gap = document.querySelector('#matrix-table').getBoundingClientRect().top
                  - document.querySelector('.site-bar').getBoundingClientRect().bottom;
        return gap >= 0 && gap <= 20;
    }""")


def availability(page, home, output, lang):
    def fail(route):
        route.fulfill(status=503)

    page.route("**/next/layers/*.json", fail)
    page.goto(home)
    notice = page.locator(".cmx-notice")
    expect(notice).to_be_visible()
    expect(page.locator(".cmx-row[data-r]")).to_have_count(0)
    expect(page.locator("#today")).not_to_contain_text("0/0")
    page.unroute("**/next/layers/*.json", fail)
    page.route("**/next/layers/cot.json", fail)
    page.locator("#todayGrid .cmx-retry").click()
    expect(notice).to_contain_text("COT")
    jump(page, home)
    assert notice.evaluate("""e => {
        const message = e.querySelector('span');
        return message.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(message).lineHeight))
            && e.scrollWidth <= e.clientWidth && e.offsetHeight <= 40;
    }""")
    expect(page.locator("#codeText")).to_be_hidden()
    expect(page.locator(".sb-brand-mark")).to_have_css("opacity", "1")
    page.screenshot(path=output / f"{lang}-partial.png")
    page.unroute("**/next/layers/cot.json", fail)
    notice.locator("button").click()
    expect(notice).to_be_hidden()
    expect(page.locator(".cmx-row[data-r]")).to_have_count(6)


def check(browser, origin, output, lang):
    prefix = "/en/" if lang == "en" else "/"
    home = origin + prefix
    context = browser.new_context(locale=lang)
    page = context.new_page()
    page.set_default_timeout(6000)
    errors = []
    music_requests = []
    page.on("request", lambda req: music_requests.append(req.url) if req.url.endswith("/song.mp3") else None)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**", lambda route: route.abort())
    page.add_init_script(f"localStorage.setItem('ms-lang', '{lang}')")

    # Use the checked-in layer schema but don't depend on today's publication dates.
    def fresh(route):
        path = ROOT / urlsplit(route.request.url).path.lstrip("/")
        if not path.is_file():
            return route.continue_()
        data = json.loads(path.read_text())
        data["valid_until"] = "2099-01-01"
        route.fulfill(json=data)

    page.route("**/next/layers/*.json", fresh)
    for width in (1280, 390, 320):
        page.set_viewport_size({"width": width, "height": 860})
        page.goto(home, wait_until="domcontentloaded")
        header(page, output, lang, width)
        geometry = header_geometry(page)
        if width == 1280:
            escape(page, "[data-sb-markets-btn]", "[data-sb-markets-menu]")
            for path in ("track/", "markets/ng/", "about/"):
                page.goto(home + path)
                assert header_geometry(page) == geometry, (width, lang, path)
        if width == 390:
            for sheet in ("markets", "more"):
                escape(page, f'[data-sb-bnav="{sheet}"]', f'[data-sb-sheet="{sheet}"]')
            page.goto(home + "methodology/")
            assert header_geometry(page) == geometry, (width, lang, "methodology")
            jump(page, home)
        page.goto(home + "terminal/")
        assert header_geometry(page) == geometry, (width, lang, "terminal")
        page.locator(".site-bar").screenshot(path=output / f"{lang}-{width}-terminal.png")
    assert not music_requests, music_requests
    music_controls(page)
    assert music_requests
    availability(page, home, output, lang)

    page.evaluate("localStorage.setItem('ms-accent-light', 'amber')")
    for path, theme, color in (("", "light", "#f2f0eb"), ("terminal/", "dark", "#080808")):
        page.goto(home + path)
        page.locator("[data-sb-theme]").click()
        expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", color)
        expect(page.locator("html")).to_have_attribute("data-accent", "amber")
        assert page.evaluate("localStorage.getItem('ms-theme')") == theme
        expect(page.locator("html.is-theme-switching")).to_have_count(0)

    # GitHub Pages returns the same 404 body at any unknown URL, without a redirect.
    missing = home + "missing/nested/"
    page.add_init_script("delete Element.prototype.replaceChildren")
    page.route(missing, lambda route: route.fulfill(status=404, path=ROOT / "404.html"))
    assert page.goto(missing).status == 404
    expect(page.locator("html")).to_have_attribute("lang", lang)
    expect(page.locator("h1")).to_have_text("Page not found" if lang == "en" else "Страница не найдена")
    expect(page.locator(".nf-actions a").first).to_be_visible()
    expect(page.locator(".sb-brand")).to_have_attribute("href", prefix)
    expect(page.locator(".sb-bnav a").first).to_have_attribute("href", prefix + "#matrix-table")
    if lang == "en":
        expect(page.locator('[data-sb-sheet] a[href="/ng-moex/"]')).to_contain_text("(RU)")
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    with local_site() as origin, sync_playwright() as pw:
        cdp = os.environ.get("CHROME_CDP")
        if cdp:
            browser = pw.chromium.connect_over_cdp(cdp)
        else:
            browser = pw.chromium.launch(executable_path=shutil.which("google-chrome") or shutil.which("chromium"))
        for language in ("ru", "en"):
            check(browser, origin, output, language)
            print(f"{language}: browser checks passed")
        if not cdp:
            browser.close()
