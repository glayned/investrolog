"""Run with Playwright and system Chrome. Save CI screenshots outside the site tree."""

import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from ng_card_autopost import ROOT, local_site


def header(page, output, lang, width):
    code = page.locator("#codeText")
    expect(code).to_have_text("hello(trader)" if width <= 1024 else "trade(data, noise=False)")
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


def fresh(route):
    # Use the checked-in layer schema but don't depend on today's publication dates.
    path = ROOT / urlsplit(route.request.url).path.lstrip("/")
    if not path.is_file():
        return route.continue_()
    data = json.loads(path.read_text())
    data["valid_until"] = "2099-01-01"
    route.fulfill(json=data)


def continuous_music(browser, origin, width):
    context = browser.new_context(locale="ru", viewport={"width": width, "height": 860})
    page = context.new_page()
    page.set_default_timeout(6000)
    requests, errors, actions = [], [], []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: requests.append(req.url) if req.url.endswith("/song.mp3") else None)
    page.route("https://**", lambda route: route.abort())
    page.route("**/next/layers/*.json", fresh)
    payment = "https://payment.example.test/checkout"

    def terminal(route):
        action = urlsplit(route.request.url).query.split("=")[-1]
        actions.append(action)
        if action == "checkout-config":
            route.fulfill(json={"enabled": True, "telegram": True})
        elif action in ("signin", "logout", "agent"):
            route.fulfill(json={"result": "ok"})
        elif action == "session":
            route.fulfill(json={"result": "ok", "access": {"active": True, "expires_at": "2099-01-01"}})
        elif action == "options":
            route.fulfill(json={"result": "limit"})
        elif action == "checkout-start":
            assert route.request.post_data_json["tariff"] == "s3"
            route.fulfill(json={"result": "redirect", "url": payment})
        else:
            route.abort()

    page.route("https://functions.yandexcloud.net/**", terminal)
    page.route(payment, lambda route: route.fulfill(content_type="text/html", body="Test checkout"))
    home = "/?utm_source=journal&utm_medium=link" if width == 1280 else "/"
    page.goto(origin + home)
    assert not requests
    expect(page.locator(".music-view")).to_have_count(0)
    page.evaluate("""() => {
        window.player = document.querySelector('#backgroundMusic');
        player.muted = true;
        window.interruptions = [];
        player.addEventListener('playing', () => {
            for (const type of ['pause', 'waiting', 'emptied', 'error', 'loadstart']) {
                player.addEventListener(type, () => interruptions.push(type));
            }
        }, {once:true});
    }""")
    page.locator(".sb-music-btn").click()
    page.wait_for_function("player.currentTime > 0")
    frame = page.frame_locator(".music-view.is-current")
    button = frame.locator(".sb-music-btn")

    def playing(path):
        expect(page).to_have_url(origin + path)
        expect(button).to_have_attribute("aria-pressed", "true")
        expect(frame.locator("html")).to_have_attribute("lang", "en" if path.startswith("/en/") else "ru")
        page.wait_for_function("""() => {
            const doc = document.querySelector('.music-view.is-current').contentDocument;
            return doc.URL === location.href && doc.title === document.title;
        }""")
        time = page.evaluate("player.currentTime")
        page.wait_for_function("t => player.currentTime > t + 0.1", arg=time)
        assert not page.evaluate("interruptions"), path
        assert len(requests) == 1, requests

    journal = '.sb-nav a[href="/track/"]' if width > 768 else '.sb-bnav a[href="/track/"]'
    page.locator(journal).click()
    playing("/track/")
    # Use a future release even when testing an older checkout.
    now = datetime.now(timezone.utc)
    release = now.replace(year=now.year + 1, day=1)
    page.route("**/next/radar/macro.json", lambda route: route.fulfill(json={
        "calendar": {"nfp": {"checked": now.date().isoformat(), "values": [release.isoformat()]}},
        "series": {},
    }))
    page.route("**/next/radar/fed.json", lambda route: route.abort())
    nav = ".sb-nav" if width > 768 else ".sb-bnav"
    frame.locator(nav + ' a[href="/radar/"]').click()
    playing("/radar/")
    frame.locator("#feature a").click()
    playing("/radar/metals/#nfp-before")
    expect(frame.locator("#report h2")).to_contain_text("NFP")
    frame.locator('[data-event="pce"]').click()
    playing("/radar/metals/#pce-before")
    frame.locator("#openCal").click()
    frame.locator('#slots a[href="/radar/metals/#nfp-before"]').click()
    playing("/radar/metals/#nfp-before")
    expect(frame.locator("#report h2")).to_contain_text("NFP")
    page.evaluate("history.back()")
    playing("/radar/metals/#pce-before")
    expect(frame.locator("#report h2")).to_contain_text("PCE")
    page.evaluate("history.go(-2)")
    playing("/track/")
    frame.locator('.ft-links a[href="/methodology/"]').click()
    playing("/methodology/")
    frame.locator('.doc-toc a[href="#layers"]').evaluate("a => a.click()")
    playing("/methodology/#layers")
    position = frame.locator("body").evaluate("() => { scrollBy(0, 150); return scrollY; }")
    assert position > 150
    frame.locator('.doc-toc a[href="#cell"]').evaluate("a => a.click()")
    playing("/methodology/#cell")
    page.evaluate("history.back()")
    playing("/methodology/#layers")
    assert frame.locator("body").evaluate("() => scrollY") == position
    offset = frame.locator("#layers").evaluate("e => e.getBoundingClientRect().top")
    frame.locator('[data-language-link][hreflang="en"]').click()
    playing("/en/methodology/")
    assert abs(frame.locator("#layers").evaluate("e => e.getBoundingClientRect().top") - offset) < 3
    page.evaluate("history.go(-3)")
    playing("/track/")
    frame.locator("[data-sb-theme]").click()
    expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", "#f2f0eb")
    page.evaluate("localStorage.setItem('ms-terminal-session', 'test.123.session')")
    frame.locator(".sb-cta").click()
    playing("/terminal/")
    expect(frame.locator("#terminal")).to_have_attribute("data-state", "ok")
    frame.locator('a[href="/terminal/options/"]').click()
    playing("/terminal/options/")
    expect(frame.locator("#options")).to_have_attribute("data-state", "limit")
    frame.locator('.od-markets a[href="?m=NG"]').click()
    playing("/terminal/options/?m=NG")
    frame.locator('.policy-nav a[href="/terminal/"]').click()
    playing("/terminal/")
    frame.locator("[data-logout]:visible").click()
    expect(frame.locator("#terminal")).to_have_attribute("data-state", "guest")
    assert not page.evaluate("localStorage.getItem('ms-terminal-session')")
    page.evaluate("history.go(-3)")
    playing("/terminal/")
    expect(frame.locator("#terminal")).to_have_attribute("data-state", "guest")
    for direction, path in (("back", "/track/"), ("back", home), ("forward", "/track/"), ("forward", "/terminal/")):
        page.evaluate(f"history.{direction}()")
        playing(path)
    frame.locator('.sb-lang [hreflang="en"]').click()
    playing("/en/terminal/")
    frame.locator(".sb-brand").click()
    playing("/en/")
    expect(frame.locator(".cmx-row[data-r]")).to_have_count(6)
    if width <= 768:
        frame.locator('.sb-bnav a[href="#matrix-table"]').click()
        playing("/en/#matrix-table")
    button.click()
    expect(button).to_have_attribute("aria-pressed", "false")
    paused = page.evaluate("player.currentTime")
    frame.locator(".sb-cta").click()
    expect(frame.locator("#terminal")).to_have_attribute("data-state", "guest")
    expect(button).to_have_attribute("aria-pressed", "false")
    assert abs(page.evaluate("player.currentTime") - paused) < 0.05
    assert page.evaluate("interruptions.splice(0)") == ["pause"]
    button.click()
    playing("/en/terminal/")

    frame.locator('a[href="#plan-preview"]').click()
    playing("/en/terminal/#plan-preview")
    expect(frame.locator("#plan-preview-title")).to_be_in_viewport()
    signin = frame.locator("[data-signin]:visible")
    signin.locator("input").fill("reader@example.test")
    signin.locator("button").click()
    expect(signin.locator("[data-mail-status]")).not_to_be_empty()
    assert "signin" in actions
    frame.locator('[data-period="3"]').click()
    active = frame.locator('.tms-period-btn[aria-pressed="true"]')
    expect(active).to_have_attribute("data-period", "3")
    pill = frame.locator(".tms-periods .ms-seg-pill")
    expect(active).not_to_have_css("color", pill.evaluate("e => getComputedStyle(e).backgroundColor"))
    plan = frame.locator('[data-plan="site"] [data-plan-cta]')
    plan.evaluate("a => a.scrollIntoView({block:'center', behavior:'instant'})")
    plan.click()
    playing("/en/terminal/#web-checkout")
    form = frame.locator("[data-checkout-form]")
    expect(form.locator("[name=period]")).to_have_value("3")
    form.locator("input").fill("reader@example.test")
    for path in ("/en/offer/", "/en/privacy/"):
        terms = form.locator(f'a[href="{path}"]')
        terms.evaluate("a => a.scrollIntoView({block:'center', behavior:'instant'})")
        with context.expect_page() as opened:
            terms.click()
        expect(opened.value).to_have_url(origin + path)
        opened.value.close()
        expect(form.locator("input")).to_have_value("reader@example.test")
        expect(form.locator("[name=period]")).to_have_value("3")
        expect(form.locator("[name=product]")).to_have_value("s")
        playing("/en/terminal/#web-checkout")
    form.locator("button").click()
    expect(page).to_have_url(payment)
    expect(page.locator("body")).to_have_text("Test checkout")
    assert not errors, errors
    context.close()


def jump(page, home):
    page.locator('.sb-bnav a[href$="#matrix-table"]').click()
    expect(page).to_have_url(home + "#matrix-table")
    expect(page.locator(".cmx-row[data-r]")).to_have_count(6)
    page.wait_for_function("""() => {
        const gap = document.querySelector('#matrix-table').getBoundingClientRect().top
                  - document.querySelector('.site-bar').getBoundingClientRect().bottom;
        return gap >= 0 && gap <= 20;
    }""")


def mobile_back_to_top(page):
    button = page.locator("#toTop")
    page.evaluate("scrollTo({top: innerHeight * 1.5, behavior: 'instant'})")
    expect(button).to_have_css("position", "fixed")
    expect(button).to_have_css("opacity", "1")
    expect(button).to_be_in_viewport(ratio=1)
    page.evaluate("scrollTo({top: document.body.scrollHeight, behavior: 'instant'})")
    assert button.evaluate("""button => {
        const arrow = button.getBoundingClientRect();
        const nav = document.querySelector('.sb-bnav').getBoundingClientRect();
        return arrow.bottom <= nav.top && arrow.left > innerWidth / 2;
    }""")
    button.click()
    page.wait_for_function("scrollY === 0")
    expect(button).to_be_hidden()
    page.locator('.cta-note a[href="#subscribe"]').click()
    page.wait_for_function("""() => {
        const form = document.querySelector('#subscribe').getBoundingClientRect();
        const arrow = document.querySelector('#toTop').getBoundingClientRect();
        return form.bottom <= arrow.top;
    }""")
    expect(page.locator("#subscribe .btn")).to_be_in_viewport(ratio=1)
    button.click()
    page.wait_for_function("scrollY === 0")


def availability(page, home, output, lang):
    def fail(route):
        route.fulfill(status=503)

    page.route("**/next/layers/*.json", fail)
    page.goto(home)
    notice = page.locator(".cmx-notice")
    expect(notice).to_be_visible()
    expect(page.locator(".cmx-row[data-r]")).to_have_count(0)
    expect(page.locator("#lenses button")).to_have_count(0)
    expect(page.locator("#headline")).to_contain_text("unavailable" if lang == "en" else "недоступны")
    expect(page.locator("#today")).not_to_contain_text("0/0")
    page.unroute("**/next/layers/*.json", fail)
    page.route("**/next/layers/cot.json", fail)
    page.locator("#todayGrid .cmx-retry").click()
    expect(notice).to_contain_text("COT")
    expect(page.locator('[data-lens="cot"]')).to_be_disabled()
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
    expect(page.locator('[data-lens="cot"]')).to_be_enabled()


def ng_demo(page, home):
    today = datetime.now(timezone.utc).date().isoformat()
    flow = {"schema": 1, "layer": "flow", "report_date": today,
            "cells": {"NG": {"signal": 1, "metric": "×8.7", "note": "NG test flow"}}}
    bridge = {"schema": 1, "layer": "ng_bridge", "report_date": today,
              "cme": {"symbol": "NGZ30", "settle": 2.85, "price_type": "settle",
                      "put_walls": [[2.5, 700]], "call_walls": [[3, 801]]}}

    def fixture(route):
        route.fulfill(json=bridge if "ng_bridge" in route.request.url else flow)

    for layer in ("flow", "ng_bridge"):
        page.route(f"**/next/layers/{layer}.json", fixture)
    page.goto(home)
    page.locator('.cta-buttons a[href="#demo"]').click()
    expect(page.locator("#lenses button")).to_have_count(8)
    page.locator("#explore").click()
    expect(page.locator("#directory p")).to_have_count(20)
    page.keyboard.press("Escape")
    page.locator('[data-lens="flow"]').click()
    expect(page.locator("#headline")).to_contain_text("×8.7")
    expect(page.locator("#reading")).to_have_text("NG test flow")
    page.locator('[data-view="site"]').click()
    expect(page.locator(".strike[aria-pressed=true]")).to_contain_text("801")
    page.locator('[data-mode="agentPreview"]').click()
    expect(page.locator("#answer")).to_contain_text("NGZ30")
    expect(page.locator("#answer")).to_contain_text("801")
    page.locator('[data-query="layers"]').click()
    expect(page.locator("#answer")).to_contain_text("Flow" if "/en/" in home else "Поток")

    # Simulate a returning visitor, then the same reports past their deadlines.
    flow["cells"]["NG"]["metric"] = "×3.4"
    bridge["cme"]["put_walls"] = [[2.4, 911]]
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(page.locator('[data-lens="flow"]')).to_contain_text("×3.4")
    page.locator('[data-query="walls"]').click()
    expect(page.locator("#answer")).to_contain_text("911")
    bridge["report_date"] = flow["valid_until"] = "2000-01-01"
    page.reload()
    expect(page.locator('[data-lens="flow"]')).to_be_disabled()
    expect(page.locator("#tg")).not_to_contain_text("×3.4")
    expect(page.locator(".strike")).to_have_count(0)
    expect(page.locator("#answer")).to_contain_text("No current" if "/en/" in home else "недоступен")
    for layer in ("flow", "ng_bridge"):
        page.unroute(f"**/next/layers/{layer}.json", fixture)


def member_plan(page, home):
    active = True

    def terminal(route):
        action = urlsplit(route.request.url).query.split("=")[-1]
        if action == "checkout-config":
            route.fulfill(json={"enabled": True, "telegram": True})
        elif action == "session":
            route.fulfill(json={"result": "ok", "access": {"active": active, "expires_at": "2099-01-01"}})
        else:
            route.abort()

    page.route("https://functions.yandexcloud.net/**", terminal)
    page.evaluate("localStorage.setItem('ms-terminal-session', 'test.123.session')")
    page.locator('[data-offer="bundle"]').click()
    page.locator("#continue").click()
    expect(page.locator("#terminal")).to_have_attribute("data-state", "ok")
    expect(page.locator("[data-checkout-form] [name=product]")).to_have_value("b")
    expect(page.locator("[data-checkout-form] button")).to_be_in_viewport()
    active = False
    page.evaluate("localStorage.setItem('ms-terminal-session', 'test.4503599627370496.session')")
    page.goto(home)
    page.locator("#continue").click()
    expect(page.locator(".tm-on-ended a[href$='start=buy_m1']")).to_be_in_viewport()
    page.evaluate("localStorage.removeItem('ms-terminal-session')")
    page.unroute("https://functions.yandexcloud.net/**", terminal)


def radar_layers(page, count):
    expect(page.locator("#cells tr")).to_have_count(count)
    # WebKit can collapse the data columns without causing page overflow.
    expect(page.locator("#review table")).to_have_css("table-layout", "fixed")
    widths = page.locator("#review th").evaluate_all("cells => cells.map(c => c.clientWidth)")
    assert len(widths) == 3 and min(widths) >= 70, widths
    assert page.locator("#cells td").evaluate_all("cells => cells.every(c => c.scrollWidth <= c.clientWidth)")


def trader_tools(browser, origin, output, width):
    page = browser.new_page(viewport={"width": width, "height": 880}, locale="en")
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("https://**", lambda route: route.abort())
    page.add_init_script("localStorage.setItem('ms-tz', 'MSK')")
    gas = json.loads((ROOT / "next/radar/gas.json").read_text())
    release = datetime.fromisoformat(gas["releases"][-1])
    page.clock.set_fixed_time(release - timedelta(hours=1))
    # Use the preceding release as the upcoming report, then publish the actual feed.
    pending = dict(gas, date=gas["weeks"][-2][0], weeks=gas["weeks"][:-1],
                   nextAverage=None if width == 390 else gas["weeks"][-1][2], next=gas["releases"][-1], releases=gas["releases"][:-1])
    gas_url = "**/next/radar/gas.json"
    page.route(gas_url, lambda route: route.fulfill(json=pending))
    page.goto(origin + "/en/radar/")
    expect(page.locator("#gasTrend polyline")).to_be_attached()
    page.locator("#openCal").click()
    expect(page.locator('#slots a[href="/en/radar/ng-storage/"]')).to_contain_text("EIA gas storage")
    page.keyboard.press("Escape")
    page.locator('.radar-switch a[href="/en/radar/ng-storage/"]').click()
    page.locator("#dates button").first.click()
    if pending["nextAverage"] is None:
        expect(page.locator("#threshold")).to_be_hidden()
        expect(page.locator("#over")).to_be_hidden()
        expect(page.locator("#balance")).to_be_visible()
    page.locator("#draw").fill("-120")
    page.locator("#saveScenario").click()
    expect(page.locator("#savedScenario")).to_contain_text("−120 Bcf")
    page.locator('[data-language-link][hreflang="ru"]').click()
    expect(page.locator("#draw")).to_have_value("-120")
    expect(page.locator("#saveScenario")).to_be_disabled()
    page.clock.set_fixed_time(release)
    page.reload()
    expect(page.locator("#gasPanels")).to_be_visible()
    expect(page.locator("#simulator")).to_be_hidden()
    expect(page.locator("#gasReminder")).to_be_hidden()
    expect(page.locator("#scenarioResult")).to_be_hidden()
    page.unroute(gas_url)
    page.locator('[data-language-link][hreflang="en"]').click()
    expect(page.locator("#dates button").nth(1)).to_contain_text("EIA actual")
    expect(page.locator("#expected")).to_have_text("−120")
    expect(page.locator("#scenarioResult")).to_be_visible()
    assert int(page.locator("#difference").inner_text().replace("−", "-")) == gas["weeks"][-1][3] + 120
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#scenarioResult").scroll_into_view_if_needed()
    page.screenshot(path=output / f"radar-gas-en-{width}.png")
    page.locator("#dates button").nth(2).click()
    expect(page.locator("#scenarioResult")).to_be_hidden()
    page.locator(".radar-switch a").nth(2).click()
    expect(page.locator("#yieldPlot polyline")).to_be_attached()
    page.locator('[data-topic="industry"]').click()
    page.locator('[data-event="pmi"]').click()
    expect(page.locator("#report")).to_contain_text("New orders")
    expect(page.locator("#gc")).not_to_be_empty()
    assert not re.search("[а-яА-ЯёЁ]", page.locator("main").inner_text())
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=output / f"radar-metals-en-{width}.png")
    page.locator('[data-mode="before"]').click()
    expect(page).to_have_url(re.compile("#pmi-before$"))
    page.locator('[data-event="ip"]').click()
    expect(page).to_have_url(re.compile("#ip-before$"))
    page.reload()
    expect(page.locator('[data-mode="before"]')).to_have_attribute("aria-pressed", "true")
    page.locator('[data-mode="after"]').click()
    expect(page).to_have_url(re.compile("#ip$"))
    page.locator('[data-mode="before"]').click()
    page.locator('[data-event="pmi"]').click()
    page.locator('[data-language-link][hreflang="ru"]').click()
    expect(page.locator("#report")).to_contain_text("Новые заказы")
    expect(page.locator('[data-mode="before"]')).to_have_attribute("aria-pressed", "true")

    event = {"at": gas["releases"][-1], "title": {"ru": "Запасы газа", "en": "Gas storage"}}
    page.clock.set_fixed_time(release - timedelta(hours=1))
    second = dict(event, title={"ru": "Отчёт COT", "en": "COT report"})
    page.route("**/next/layers/calendar.json", lambda route: route.fulfill(json={
        "schema": 1, "layer": "calendar", "events": [event, second]}))
    page.route("**/next/radar/fed.json", lambda route: route.abort())
    page.route("**/next/radar/gas.json", lambda route: route.fulfill(json={"next": event["at"]}))
    page.route("**/next/radar/macro.json", lambda route: route.fulfill(json={
        "calendar": {"nfp": {"checked": release.date().isoformat(), "values": [event["at"]]}}
    }))
    # Opposite votes ensure the consensus filter initially hides every row.
    def split_votes(route):
        layer = json.loads((ROOT / urlsplit(route.request.url).path.lstrip("/")).read_text())
        for cell in layer["cells"].values():
            cell["signal"] = 1 if layer["layer"] == "cot" else -1
        route.fulfill(json=layer)

    page.route("**/next/layers/{cot,levels}.json", split_votes)
    flow = json.loads((ROOT / "next/layers/flow.json").read_text())
    flow["cells"]["NG"]["signal"] = 1
    page.route("**/next/layers/flow.json", lambda route: route.fulfill(json=flow))
    page.goto(origin + "/en/")
    pin = page.locator(".ms-pin")
    expect(pin).to_have_count(1)
    expect(pin).to_have_attribute("aria-label", re.compile("NFP"))
    pin.click()
    expect(page.locator(".ms-release")).to_contain_text("EIA gas storage")
    expect(page.locator(".ms-release")).to_contain_text("COT report")
    assert pin.get_attribute("aria-label").lower().count("gas storage") == 1
    page.locator("#msTzBtn").click()
    page.locator(".ms-opt").last.click()
    expect(page.locator(".ms-release")).to_contain_text(release.astimezone(timezone.utc).strftime("%H:%M UTC"))
    page.screenshot(path=output / f"clock-{width}.png")
    pin.press("Escape")
    expect(page.locator(".ms-release")).to_be_hidden()
    page.locator("#cmx").scroll_into_view_if_needed()
    page.wait_for_function("""JSON.parse(localStorage.getItem('investrolog.matrix.visit.v1'))?.states['NG.flow'] === 'bull'""")
    flow["cells"]["NG"]["signal"] = -1
    page.clock.set_fixed_time(release)
    page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
    page.reload()
    expect(page.locator(".cmx-visit")).to_be_visible()
    # Apply the filter before scrolling the headers into view.
    page.locator('[data-filter="aligned"]').evaluate("button => button.click()")
    page.locator("#cmx").scroll_into_view_if_needed()
    expect(page.locator("#cmxStatus")).to_be_in_viewport()
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))")
    assert page.evaluate("""JSON.parse(localStorage.getItem('investrolog.matrix.visit.v1')).states['NG.flow']""") == "bull"
    page.reload()
    page.locator(".cmx-visit").click()
    expect(pin).to_have_count(0)
    expect(page.locator(".cmx-changes button")).to_have_count(1)
    expect(page.locator(".cmx-changes button")).to_contain_text("NG")
    page.locator("#cmx").scroll_into_view_if_needed()
    page.screenshot(path=output / f"visit-{width}.png")
    page.wait_for_function("""JSON.parse(localStorage.getItem('investrolog.matrix.visit.v1')).states['NG.flow'] === 'bear'""")
    page.evaluate("""() => new Promise(resolve => {
        document.addEventListener('matrixsnapshot', () => resolve(true), { once: true });
        document.dispatchEvent(new Event('visibilitychange'));
    })""")
    expect(page.locator(".cmx-changes button")).to_have_count(1)
    expect(page.locator(".cmx-changes")).to_be_visible()
    page.locator(".cmx-changes button").click()
    expect(page.locator('[data-market="NG"] .cmx-cell[data-layer="flow"]')).to_have_class(re.compile("is-active"))
    page.locator(".cmx-visit").click()
    expect(page.locator(".cmx-visit")).to_have_attribute("aria-expanded", "false")
    expect(page.locator(".cmx-changes")).to_be_hidden()
    expect(page.locator("button.cmx-col")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    page.close()


def radar(browser, origin, output):
    gas = json.loads((ROOT / "next/radar/gas.json").read_text())
    for width in (1280, 390):
        mobile = width == 390
        page = browser.new_page(viewport={"width": width, "height": 850}, has_touch=mobile)
        page.set_default_timeout(6000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("https://**", lambda route: route.abort())
        # Keep the simulator available even on a checkout older than the next release.
        page.clock.set_fixed_time(datetime.fromisoformat(gas["releases"][-1]))
        page.goto(origin + "/ng-moex/")
        dark_accent = page.locator(".ngb-accent").first.evaluate("el => getComputedStyle(el).color")
        button_style = """el => {
            const {backgroundImage, borderRadius, boxShadow} = getComputedStyle(el);
            return [backgroundImage, borderRadius, boxShadow];
        }"""
        standard_button = page.locator('a.btn[href="/terminal/"]').evaluate(button_style)
        nav = ".sb-bnav" if mobile else ".sb-nav"
        enter = page.locator(nav + ' a[href="/radar/"]')
        if mobile:
            expect(page.locator(".sb-bnav-item")).to_have_count(5)
            page.locator('[data-sb-bnav="markets"]').tap()
            expect(page.locator(".sb-sheet .sb-symbols a")).to_have_count(6)
            page.keyboard.press("Escape")
            enter.tap()
        else:
            expect(page.locator(".sb-nav .sb-tab")).to_have_count(5)
            enter.click()
        expect(page.locator("#gasTrend polyline")).to_be_attached()
        expect(page.locator("#metalTrend polyline")).to_be_attached()
        assert page.locator("#openCal").evaluate(button_style) == standard_button
        data_amber = "rgb(227, 169, 75)"
        expect(page.locator(".brief").first).to_have_css("background-color", "rgb(17, 18, 19)")
        expect(page.locator("#gasSpan")).to_have_css("color", "rgb(162, 165, 167)")
        expect(page.locator("#gasPct")).to_have_css("color", data_amber)
        expect(page.locator("#gasTrend polyline")).to_have_css("stroke", data_amber)
        expect(page.locator("#metalTrend polyline")).to_have_css("stroke", data_amber)
        expect(page.locator(".promo .btn-primary")).to_have_css("background-color", dark_accent)
        page.locator("#openCal").click()
        page.locator('#slots [data-code="ng"] svg[aria-hidden="true"]').click()
        with page.expect_download() as event:
            page.locator("#saveCal").click()
        content = event.value.path().read_text()
        assert "URL:https://investrolog.pro/radar/ng-storage/" in content
        assert "TRIGGER:-PT30M" in content
        page.keyboard.press("Escape")
        page.keyboard.press("Escape")
        tabs = page.locator(".radar-switch a")
        if mobile:
            tabs.nth(1).tap()
        else:
            tabs.nth(1).hover()
            content = tabs.evaluate_all("tabs => tabs.map(t => getComputedStyle(t, '::after').content)")
            assert content == ['""', 'none', 'none'], content
            tabs.nth(1).press("Enter")
        expect(page.locator("#graph circle").first).to_be_attached()
        expect(page.locator("#graph path[stroke-linejoin]")).to_have_css("stroke", data_amber)
        expect(page.locator("#released")).to_be_visible()
        expect(page.locator("#gasReminder .remind")).to_be_visible()
        page.locator("#dates button").first.click()
        expect(page.locator("#draw")).to_have_css("accent-color", dark_accent)
        page.locator("#plot").press("ArrowLeft")
        expect(page.locator("#tip")).to_be_visible()
        if gas["nextAverage"] is not None:
            page.locator("#threshold").click()
            expect(page.locator("#impact")).to_contain_text("сохранится")
        radar_layers(page, 3)
        page.locator("#expand").click()
        radar_layers(page, 7)
        page.locator("#expand").click()
        radar_layers(page, 3)
        page.locator("#dates button").nth(1).click()
        expect(page.locator("#eventFact")).to_contain_text("Изменение запасов" if gas["weeks"][-1][3]
                                                          else "Запасы не изменились")
        page.locator("#showReview").click()
        radar_layers(page, 7)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.locator("[data-sb-theme]").click()
        expect(page.locator("html")).to_have_attribute("data-accent", "cyan")
        expect(page.locator("html.is-theme-switching")).to_have_count(0)
        light_accent = page.locator('.radar-switch [aria-current]').evaluate("el => getComputedStyle(el).color")
        assert light_accent != dark_accent
        expect(page.locator("#surplus")).to_have_css("color", light_accent)
        expect(page.locator("#graph path[stroke-linejoin]")).to_have_css("stroke", light_accent)
        expect(page.locator('#period [aria-pressed="true"]')).to_have_css("color", light_accent)
        expect(page.locator(".promo .btn-primary")).to_have_css("background-image", re.compile(re.escape(light_accent)))
        # Keep the metals fixture independent of the weekly EIA schedule.
        macro = json.loads((ROOT / "next/radar/macro.json").read_text())
        page.clock.set_fixed_time(datetime.fromisoformat(macro["calendar"]["pce"]["recent"][-1]))
        tabs.nth(2).click()
        expect(page.locator("#yieldPlot polyline")).to_be_attached()
        expect(page.locator("#yieldPlot polyline")).to_have_css("stroke", light_accent)
        expect(page.locator('#reports [aria-pressed="true"]')).to_have_attribute("data-event", "pce")
        expect(page.locator("#report tbody tr")).to_have_count(4)
        page.locator("#comparison summary").click()
        expect(page.locator("#comparison thead th")).to_have_count(5)
        page.locator('[data-topic="industry"]').click()
        page.locator('[data-event="pmi"]').click()
        expect(page.locator("#report")).to_contain_text("Новые заказы")
        expect(page.locator("#report tbody tr")).to_have_count(3)
        page.locator('[data-rate="3"]').click()
        expect(page.locator("#shortRate")).to_have_css("color", light_accent)
        expect(page.locator("#effr")).to_contain_text("EFFR")
        page.locator('[data-rate="2"]').click()
        expect(page.locator("#nomRate")).to_have_css("color", light_accent)
        page.locator('[data-months="6"]').click()
        expect(page.locator("#gc")).not_to_be_empty()
        expect(page.locator("#si")).not_to_be_empty()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=output / f"radar-metals-{width}.png")
        assert not errors, errors
        page.close()


def portrait(browser, origin, output):
    page = browser.new_page(locale="ru", viewport={"width": 1148, "height": 820}, device_scale_factor=2)
    page.route("https://**", lambda route: route.abort())
    page.emulate_media(reduced_motion="no-preference")
    page.goto(origin + "/about/")
    photo = page.locator("[data-ascii-portrait]")
    expect(photo.locator("img")).to_have_js_property("naturalWidth", 480)
    expect(photo.locator("img")).to_have_css("width", "160px")
    expect(photo.locator("img")).to_have_css("filter", "grayscale(1)")
    page.wait_for_function("""() => {
        const root = document.querySelector('[data-ascii-portrait]');
        return parseFloat(root.style.getPropertyValue('--progress')) >= 0.68;
    }""", timeout=8000)
    page.screenshot(path=output / "about-ascii.png")
    expect(photo).not_to_have_class(re.compile("is-decoding"))
    expect(photo.locator("img")).to_have_css("filter", "none")
    page.screenshot(path=output / "about-portrait.png")

    for width in (1179, 900, 769):
        page.set_viewport_size({"width": width, "height": 820})
        before, after = page.evaluate("""() => {
            const portrait = document.querySelector('.about-portrait-wrap');
            const measure = () => [...document.querySelectorAll('.hero h1, .description, .cta-buttons .btn, #skills')]
                .map(el => [el.offsetLeft, el.offsetTop, el.offsetHeight]);
            portrait.style.display = 'none';
            const before = measure();
            portrait.style.display = '';
            return [before, measure()];
        }""")
        assert before == after, (width, before, after)
        copy = page.locator(".hero-content").bounding_box()
        box = photo.bounding_box()
        assert copy["x"] + copy["width"] < box["x"] and box["x"] + box["width"] <= width
        assert box["y"] + box["height"] <= page.locator("#skills").bounding_box()["y"]

    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(origin + "/en/about/")
    replay = photo.get_by_role("button", name="Replay ASCII reveal")
    expect(replay).to_be_visible()
    expect(photo).not_to_have_class(re.compile("is-decoding"))
    expect(photo.locator("img")).to_have_css("width", "144px")
    page.screenshot(path=output / "about-mobile.png")
    replay.press("Enter")
    expect(photo).to_have_class(re.compile("is-decoding"))
    expect(photo.locator("img")).to_have_css("filter", "grayscale(1)")
    assert photo.locator("canvas").evaluate("el => el.getContext('2d').getImageData(0, 0, 1, 1).data[3] > 0")
    expect(photo.locator("img")).to_have_css("filter", "none", timeout=7000)
    page.close()


def plan_preview(page, lang):
    preview = page.locator("#plan-preview")
    expect(preview.locator(".tms-pv-sample")).to_have_text("Пример" if lang == "ru" else "Sample")
    assert preview.locator(".tms-pv-shell").evaluate("e => e.scrollWidth <= e.clientWidth")
    academy = preview.locator('[data-pv-pin="4"]')
    expect(academy).to_contain_text("Academy")
    academy.locator("button").click()
    expect(preview.locator("[data-pv-title]")).to_contain_text("VIX")
    row = preview.locator(".tms-pv-oi tbody tr").nth(1)
    for mode, value in (("first", "20626"), ("second", "24437"), ("compare", "+3811")):
        preview.locator(f'[data-session="{mode}"]').click()
        assert "".join(row.locator("td").last.inner_text().split()).replace(",", "") == value
    price = preview.locator(".tms-pv-price")
    for plan, amount in (("tg", "2000"), ("bundle", "2500"), ("site", "1000")):
        preview.locator(f'[data-pv-plan="{plan}"]').click()
        expect(price).to_have_attribute("href", "#plan-" + plan)
        assert amount in "".join(price.inner_text().split())
        price.click()
        card = page.locator(f"#plan-{plan}:target")
        expect(card.locator("h3")).to_be_in_viewport()
        expect(card).to_have_css("outline-style", "none")
        expect(card).to_have_css("border-top-width", "1px")
    page.locator('[data-period="3"]').click()
    expect(page.locator("#plan-site:target")).to_have_css("outline-style", "none")
    assert "2500" in "".join(price.inner_text().split())
    for plan in ("bundle", "tg"):
        opener = page.locator(f'#plan-{plan} [aria-controls="topics"]')
        opener.click()
        dialog = page.locator("#topics")
        expect(dialog).to_be_visible()
        expect(dialog.locator("#directory p")).to_have_count(20)
        expect(dialog.locator(".topics-flow")).to_contain_text("AlgoPack")
        for symbol in ("NG", "CL", "GC", "SI", "CC", "KC"):
            expect(dialog).to_contain_text(f"({symbol})")
        assert dialog.evaluate("e => e.scrollWidth <= e.clientWidth")
        if plan == "bundle":
            page.keyboard.press("Escape")
        else:
            dialog.locator("button").click()
        expect(dialog).not_to_be_visible()
        expect(opener).to_be_focused()
        expect(page.locator('[data-period="3"]')).to_have_attribute("aria-pressed", "true")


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
            mobile_back_to_top(page)
            for sheet in ("markets", "more"):
                escape(page, f'[data-sb-bnav="{sheet}"]', f'[data-sb-sheet="{sheet}"]')
            page.goto(home + "methodology/")
            assert header_geometry(page) == geometry, (width, lang, "methodology")
            jump(page, home)
            page.evaluate("scrollBy(0, 105)")
            offset = page.locator("#matrix-table").evaluate("e => e.getBoundingClientRect().top")
            page.locator("[data-language-link]:not(.active)").click()
            expect(page.locator(".cmx-row[data-r]")).to_have_count(6)
            page.wait_for_function("""top => Math.abs(
                document.querySelector('#matrix-table').getBoundingClientRect().top - top
            ) < 3""", arg=offset)
            page.locator("[data-language-link]:not(.active)").click()
            expect(page.locator("html")).to_have_attribute("lang", lang)
        page.goto(home + "terminal/")
        assert header_geometry(page) == geometry, (width, lang, "terminal")
        page.locator(".site-bar").screenshot(path=output / f"{lang}-{width}-terminal.png")
        plan_preview(page, lang)
    assert not music_requests, music_requests
    music_controls(page)
    assert music_requests
    ng_demo(page, home)
    member_plan(page, home)
    availability(page, home, output, lang)

    page.evaluate("localStorage.setItem('ms-accent-light', 'amber')")
    for path, theme, color in (("", "light", "#f2f0eb"), ("terminal/", "dark", "#080808")):
        page.goto(home + path)
        page.locator("[data-sb-theme]").click()
        expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", color)
        expect(page.locator("html")).to_have_attribute("data-accent", "amber")
        assert page.evaluate("localStorage.getItem('ms-theme')") == theme
        expect(page.locator("html.is-theme-switching")).to_have_count(0)
        if theme == "light":
            mobile_back_to_top(page)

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
        expect(page.locator('.sb-bnav a[href="/en/radar/"]')).to_have_text("Radar")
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
        for width in (1280, 390):
            trader_tools(browser, origin, output, width)
        portrait(browser, origin, output)
        radar(browser, origin, output)
        print("Radar checks passed")
        for language in ("ru", "en"):
            check(browser, origin, output, language)
            print(f"{language}: browser checks passed")
        for width in (1280, 390):
            continuous_music(browser, origin, width)
            print(f"{width}: continuous music and simulated checkout passed")
        if not cdp:
            browser.close()
