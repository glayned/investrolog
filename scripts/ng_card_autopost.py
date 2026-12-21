"""Render the calculator card and optionally publish it to Telegram."""

import argparse
import contextlib
import datetime as dt
import functools
import http.server
import json
import math
import os
import re
import shutil
import struct
import subprocess
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from ng_live_function import _pair

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "next/layers/ng_bridge.json"
STATE = ROOT / ".github/ng_card_post_state.json"
CHANNEL = "@investrolog"
LINK = "https://investrolog.pro/ng-moex/?utm_source=telegram&utm_medium=channel&utm_campaign=ng_card"
TOKEN_NAME = "NG_CARD_BOT_TOKEN"


def snapshot_date(snapshot):
    value = snapshot["report_date"]
    day = dt.date.fromisoformat(value)
    if value != day.isoformat():
        raise ValueError("Invalid report_date")
    return day


def is_fresh(day, now):
    end = dt.datetime.combine(day, dt.time(23, 59, 59), dt.timezone.utc)
    return now.date() >= day and now - end <= dt.timedelta(days=6)


def should_post(day, state, now):
    last = state.get("report_date")
    previous = now.astimezone(ZoneInfo("Europe/Moscow")).date() - dt.timedelta(days=1)
    while previous.weekday() >= 5:
        previous -= dt.timedelta(days=1)
    return is_fresh(day, now) and day >= previous and (last is None or day > dt.date.fromisoformat(last))


def snapshot_problem(snapshot, now):
    moex = snapshot.get("moex")
    price = moex.get("price") if isinstance(moex, dict) else None
    if type(price) not in (int, float) or not math.isfinite(price) or price <= 0:
        return "MOEX price is missing or invalid"
    try:
        _pair(snapshot)
    except (KeyError, TypeError, ValueError):
        return "CME and MOEX contract pair is incompatible"
    quote_date = moex.get("quote_date")
    if moex.get("cached"):
        return "MOEX quote is stale"
    if quote_date:
        try:
            end = dt.datetime.combine(dt.date.fromisoformat(quote_date), dt.time(23, 59, 59), dt.timezone.utc)
        except (TypeError, ValueError):
            return "MOEX quote date is invalid"
        if quote_date < snapshot["report_date"] or now - end > dt.timedelta(days=6):
            return "MOEX quote is stale"
    return None


def caption(snapshot):
    day = snapshot_date(snapshot)
    cme, moex = (snapshot[leg]["symbol"] for leg in ("cme", "moex"))
    if not re.fullmatch(r"NG[FGHJKMNQUVXZ][0-9]{2}", cme) or not re.fullmatch(r"NG[FGHJKMNQUVXZ][0-9]", moex):
        raise ValueError("Invalid NG card symbols")
    return f"NG ↔ MOEX · уровни на {day:%d.%m.%Y}\n{cme} ↔ {moex}\nКалькулятор: {LINK}"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@contextlib.contextmanager
def local_site():
    handler = functools.partial(QuietHandler, directory=ROOT)
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


def render(snapshot, output):
    from playwright.sync_api import expect, sync_playwright

    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        raise RuntimeError("Google Chrome or Chromium must be on PATH")
    with local_site() as origin, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chrome, headless=True)
        try:
            page = browser.new_page(accept_downloads=True)
            page.route("**/*", lambda route: route.continue_() if
                       route.request.url.startswith(origin + "/") else route.abort())
            page.goto(origin + "/ng-moex/", wait_until="load")
            expect(page.locator("#ngbMetaDate")).to_have_text(snapshot_date(snapshot).strftime("%d.%m.%Y"))
            expect(page.locator("#ngbMode")).to_have_text("Расчёт по снимку")
            page.locator("#ngbCardFormat").select_option("portrait")
            with page.expect_download() as download:
                page.locator("#ngbSaveCard").click()
            download.value.save_as(output)
        finally:
            browser.close()
    with output.open("rb") as png:
        header = png.read(24)
    if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or struct.unpack(">II", header[16:]) != (1080, 1350):
        raise RuntimeError("Downloaded card is not a 1080 × 1350 PNG")
    print(f"Rendered {output}: 1080 × 1350, snapshot {snapshot_date(snapshot)}")


class TelegramRejected(RuntimeError):
    pass


def telegram(token, method, fields=None, photo=None):
    headers = {"Content-Type": "application/json"}
    body = json.dumps(fields or {}).encode()
    if photo is not None:
        boundary = uuid.uuid4().hex
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
            for name, value in fields.items()
        ]
        parts.extend([
            f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="ng-card.png"\r\n'
            'Content-Type: image/png\r\n\r\n'.encode(),
            photo.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        body = b"".join(parts)
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", body, headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        failure = TelegramRejected if 400 <= error.code < 500 else RuntimeError
        raise failure(f"Telegram {method} returned HTTP {error.code}") from None
    except (OSError, ValueError):
        raise RuntimeError(f"Telegram {method} failed or returned an invalid response") from None
    if isinstance(result, dict) and result.get("ok") is False:
        raise TelegramRejected(f"Telegram {method} did not succeed")
    if not isinstance(result, dict) or result.get("ok") is not True or "result" not in result:
        raise RuntimeError(f"Telegram {method} returned an invalid response")
    return result["result"]


def check_bot(token):
    bot = telegram(token, "getMe")
    member = telegram(token, "getChatMember", {"chat_id": CHANNEL, "user_id": bot["id"]})
    if member.get("status") != "administrator" or member.get("can_post_messages") is not True:
        raise RuntimeError(f"Bot must be an administrator with 'Post messages' in {CHANNEL}")
    print(f"Telegram bot @{bot['username']} can post in {CHANNEL}")


def read_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def save_state(state):
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", str(STATE)], cwd=ROOT, check=True)
    subprocess.run(["git", "commit", "-m", "data: record NG card publication"], cwd=ROOT, check=True)
    for _ in range(3):
        if subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=ROOT).returncode == 0:
            return
        subprocess.run(["git", "pull", "--rebase", "origin", "main"], cwd=ROOT, check=True)
    raise RuntimeError("Could not push NG card publication state")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("render", "check", "post"))
    parser.add_argument("--output", type=Path, default=Path("ng-card.png"))
    args = parser.parse_args()
    token = os.environ.pop(TOKEN_NAME, "")
    if args.mode != "render" and not token:
        raise RuntimeError(f"Missing required repository secret {TOKEN_NAME}")
    if args.mode == "check":
        check_bot(token)

    if args.mode == "post" and not SNAPSHOT.exists():
        print("::notice::No NG bridge snapshot; skipping the NG card")
        return
    snapshot_content = SNAPSHOT.read_bytes()
    snapshot = json.loads(snapshot_content)
    day = snapshot_date(snapshot)
    now = dt.datetime.now(dt.timezone.utc)
    problem = snapshot_problem(snapshot, now)
    if problem:
        if args.mode == "post":
            print(f"::notice::{problem}; skipping the NG card")
            return
        raise RuntimeError(problem)
    if args.mode == "post":
        state = read_state()
        if state.get("pending_report_date"):
            raise RuntimeError("Unresolved NG card publication; reconcile .github/ng_card_post_state.json before retrying")
        if not should_post(day, state, now):
            print(f"::notice::NG card snapshot {day} predates the previous Moscow weekday, "
                  "is outside the freshness window, or was already posted; skipping")
            return
        message = caption(snapshot)
        check_bot(token)
    else:
        if not is_fresh(day, now):
            raise RuntimeError(f"NG card snapshot {day} is stale or future-dated")

    render(snapshot, args.output)
    if args.mode == "post":
        subprocess.run(["git", "fetch", "origin", "main"], cwd=ROOT, check=True)
        changed = subprocess.check_output(
            ["git", "diff", "--name-only", "HEAD", "FETCH_HEAD", "--", str(SNAPSHOT), str(STATE)],
            cwd=ROOT, text=True,
        )
        if changed:
            print("::notice::NG bridge or publication state changed during rendering; skipping this card")
            return
        if not should_post(day, state, dt.datetime.now(dt.timezone.utc)):
            print("::notice::NG card became stale during rendering; skipping")
            return
        save_state({**state, "pending_report_date": day.isoformat()})
        try:
            same_snapshot = SNAPSHOT.read_bytes() == snapshot_content
        except FileNotFoundError:
            same_snapshot = False
        if not same_snapshot:
            save_state(state)
            print("::notice::NG bridge changed while reserving publication; skipping this card")
            return
        try:
            posted = telegram(token, "sendPhoto", {"chat_id": CHANNEL, "caption": message}, args.output)
        except TelegramRejected:
            save_state(state)
            raise
        message_id = posted["message_id"]
        print(f"Telegram confirmed message {message_id} for {day}")
        save_state({"report_date": day.isoformat(), "message_id": message_id})


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(f"NG card: {error}") from None
