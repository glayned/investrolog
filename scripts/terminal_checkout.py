"""Terminal web checkout and the private delivery timer."""
import base64
import datetime as dt
import hashlib
import hmac
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import subscribe_function as sub
import terminal_function as terminal

ORDER = re.compile(r"[0-9a-f]{12}a[0-9a-f]{19}")
NONCE = re.compile(r"[0-9a-f]{32}")
TARIFF = re.compile(r"[smb](1|3|6|12)")
# Days the letter about a payment names; the same periods as the plans of the page.
DAYS = {"1": 30, "3": 90, "6": 180, "12": 365}
QUEUE = "checkout/queue/"
MAIL = "checkout/mail/"
ORDERS = "checkout/orders/"
CURSOR = "checkout/cursor.json"
TIMER_TYPE = "yandex.cloud.events.serverless.triggers.TimerMessage"
MAIL_TTL = dt.timedelta(days=3)
QUEUE_TTL = dt.timedelta(days=7)
BOT_LINK = "https://t.me/DiTradeApp?start=web_"


def digest(secret, value):
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()


def limit(bucket, key, maximum):
    for _ in range(3):
        current, etag = bucket.read(key)
        count = (current or {}).get("count", 0)
        if count >= maximum:
            return False
        if bucket.replace(key, {"count": count + 1}, etag):
            return True
    return False


def api(path, body, headers):
    request = urllib.request.Request(path, method="POST", data=json.dumps(body).encode(),
                                     headers={**headers, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read())


def bot(data, *, status=False):
    return api(os.environ["BOT_API_URL"].rstrip("/") + "/site/checkout" + ("/status" if status else ""),
               data, {"X-Site-Checkout-Secret": os.environ["SITE_CHECKOUT_SECRET"]})


def crypt(iam, order_id, text, *, decrypt=False):
    key = os.environ["SITE_CHECKOUT_KMS_KEY_ID"]
    action = "decrypt" if decrypt else "encrypt"
    field = "ciphertext" if decrypt else "plaintext"
    result = api(f"https://kms.yandex/kms/v1/keys/{urllib.parse.quote(key, safe='')}:{action}",
                 {"aadContext": base64.b64encode(order_id.encode()).decode(),
                  field: text if decrypt else base64.b64encode(text.encode()).decode()},
                 {"Authorization": f"Bearer {iam}"})
    if decrypt:
        return base64.b64decode(result["plaintext"]).decode()
    return result["ciphertext"]


def enabled():
    return os.environ.get("SITE_CHECKOUT_ENABLED") == "1" and all(
        os.environ.get(name) for name in ("SITE_CHECKOUT_SECRET", "SITE_CHECKOUT_KMS_KEY_ID",
                                          "SITE_CHECKOUT_TIMER_ID", "BOT_API_URL"))


def guest_telegram():
    """Whether a visitor who is not signed in may buy the Telegram products here."""
    return os.environ.get("SITE_CHECKOUT_TELEGRAM") == "1"


def public(action, payload, source, lang, now, bucket, context):
    if action == "checkout-config":
        return {"result": "ok", "enabled": enabled(), "telegram": enabled() and guest_telegram()}
    if action == "checkout-status":
        token = payload.get("order")
        if not isinstance(token, str) or not ORDER.fullmatch(token):
            return {"result": "unknown"}
        record = bucket.get(f"{ORDERS}{token}.json")
        return {"result": (record or {}).get("status", "unknown")}
    if not enabled():
        return {"result": "disabled"}
    return start(payload, source, lang, now, bucket, context.token["access_token"],
                 os.environ["SESSION_SECRET"])


def start(payload, source, lang, now, bucket, iam, secret):
    nonce, tariff = payload.get("nonce"), payload.get("tariff")
    if (not isinstance(nonce, str) or not NONCE.fullmatch(nonce)
            or not isinstance(tariff, str) or not TARIFF.fullmatch(tariff)):
        return {"result": "invalid"}
    account = 0
    address = ident = None
    if payload.get("session"):
        account, denied = terminal._visitor(payload["session"], now, bucket, secret)
        if denied:
            return {"result": "signin"}
    else:
        address = terminal._mailbox(payload.get("email"))
        if not address:
            return {"result": "invalid"}
        ident = terminal._address(secret, address)
    if (terminal.is_site_account(account) or (not account and not guest_telegram())) and not tariff.startswith("s"):
        return {"result": "telegram"}
    principal = ident or str(account)
    seed = digest(secret, f"checkout.{principal}.{nonce}")
    order_id = seed[:12] + "a" + seed[13:32]
    path = f"{ORDERS}{order_id}.json"
    args = {"order_id": order_id, "tariff": tariff, "account": account, "lang": lang}
    record = bucket.get(path)
    if record is None:
        hour = f"{now:%Y%m%d%H}"
        network = digest(secret, f"checkout.source.{terminal._network(source)}")[:32]
        for key, cap in ((f"{hour}.source.{network}", 6),
                         (f"{now:%Y%m%d}.principal.{digest(secret, principal)[:32]}", 8),
                         (f"{hour}.global", 60)):
            if not limit(bucket, f"limits/checkout/{key}.json", cap):
                return {"result": "limit"}
        record = {**args, "email": ident, "status": "pending", "created": int(now.timestamp())}
        if not bucket.replace(path, record, None):
            record = bucket.get(path) or {}
    if (any(record.get(field) != args[field] for field in args) or record.get("status") != "pending"
            or now.timestamp() - record["created"] > 90 * 60):
        return {"result": "closed"}
    if not limit(bucket, f"limits/checkout/{now:%Y%m%d%H%M}.retry.{order_id}.json", 3):
        return {"result": "limit"}
    if address:
        mail_path = f"{MAIL}{order_id}.json"
        if bucket.get(mail_path) is None:
            bucket.replace(mail_path, {"ciphertext": crypt(iam, order_id, address)}, None)
    bucket.replace(f"{QUEUE}{order_id}.json", {}, None)
    try:
        return {"result": "redirect", "url": bot(args)["url"]}
    except urllib.error.HTTPError as error:
        if error.code == 409:
            return {"result": "closed"}
        raise


def owner_for_paid(bucket, secret, ident, now):
    path = f"accounts/email/{ident}.json"
    for attempt in range(8):
        bound, etag = bucket.read(path)
        if bound:
            return bound["account"]
        value = digest(secret, f"checkout.owner.{ident}.{attempt}")
        owner = (1 << 52) + int(value[:13], 16)
        reserved = f"checkout/owners/{terminal._owner(secret, owner)}.json"
        if not bucket.replace(reserved, {"email": ident}, None):
            if (bucket.get(reserved) or {}).get("email") != ident:
                continue
        if bucket.replace(path, {"account": owner, "linked_at": sub._stamp(now)}, etag):
            return owner
    raise RuntimeError("could not allocate checkout account")


def finish(bucket, iam, order_id, now, send, session_secret, shared_secret):
    path = f"{ORDERS}{order_id}.json"
    record, etag = bucket.read(path)
    queue = f"{QUEUE}{order_id}.json"
    if not record or record["status"] == "paid" or "created" not in record:
        bucket.delete(queue)
        return
    if record.get("lease", 0) > now.timestamp():
        return
    age = now - dt.datetime.fromtimestamp(record["created"], dt.timezone.utc)
    mail_path = f"{MAIL}{order_id}.json"
    if age >= MAIL_TTL and record["email"] and bucket.get(mail_path):
        bucket.delete(mail_path)
    data = {"order_id": order_id}
    status = bot(data, status=True)["status"]
    if status not in ("verified", "paid"):
        if age >= QUEUE_TTL:
            if bucket.replace(path, {"status": "expired"}, etag):
                bucket.delete(queue)
        elif status == "expired" and record["status"] != "expired":
            bucket.replace(path, {**record, "status": "expired"}, etag)
        return
    record["lease"] = int(now.timestamp()) + 120
    if not bucket.replace(path, record, etag):
        return
    if record["email"] and not record["tariff"].startswith("s"):
        # Telegram products are granted to a Telegram account: the one this address
        # already signs in to, or the one that opens the order's link in the bot.
        ident = record["email"]
        owner = (bucket.get(f"accounts/email/{ident}.json") or {}).get("account")
        granted = status == "paid"  # already opened in the bot
        if not granted and owner and not terminal.is_site_account(owner):
            try:
                granted = bot({**data, "claim": owner}, status=True)["status"] == "paid"
            except urllib.error.HTTPError as error:
                if error.code != 409:
                    raise
        mailbox = bucket.get(mail_path) if age < MAIL_TTL else None
        if not granted and mailbox:
            # The page shows the bot link at once; the letter may still be retried.
            bucket.put(path, {**record, "status": "link"})
            address = crypt(iam, order_id, mailbox["ciphertext"], decrypt=True)
            if terminal._address(session_secret, address) != ident:
                raise RuntimeError("checkout address mismatch")
            send(address, *terminal._letter("telegram", record["lang"], BOT_LINK + order_id))
        if mailbox:
            bucket.delete(mail_path)
        bucket.put(path, {"status": "paid" if granted else "link"})
        bucket.delete(queue)
        return
    if record["email"]:
        ident = record["email"]
        owner = record.get("owner") or owner_for_paid(bucket, session_secret, ident, now)
        record["owner"] = owner
        bucket.put(path, record)
        reverse = f"accounts/{terminal._owner(session_secret, owner)}.json"
        site = terminal.is_site_account(owner)
        # The bot's admin tells website accounts apart by the masked address.
        known = (bucket.get(reverse) or {}).get("hint") if site else None
        claim = {**data, "claim": owner, **({"hint": known} if known else {})}
        if bot(claim, status=True)["status"] != "paid":
            raise RuntimeError("checkout grant not completed")
        mailbox = bucket.get(mail_path) if age < MAIL_TTL else None
        address = crypt(iam, order_id, mailbox["ciphertext"], decrypt=True) if mailbox else None
        if address and terminal._address(session_secret, address) != ident:
            raise RuntimeError("checkout address mismatch")
        if site:
            hint = terminal._hint(address) if address else known
            if hint and hint != known:  # a new account: its mask follows the grant
                bot({**data, "claim": owner, "hint": hint}, status=True)
            bucket.put(reverse, {"email": ident, "hint": hint, "linked_at": sub._stamp(now)})
        canonical = bucket.get(f"accounts/email/{ident}.json") or {}
        if (address and canonical.get("account") == owner
                and (bucket.get(reverse) or {}).get("email") == ident):
            lang = record["lang"]
            link = f"{terminal._page(lang)}#login={terminal.make_login(shared_secret, owner, now)}"
            days = DAYS[record["tariff"][1:]]
            send(address, *terminal._letter("paid", lang, link, days=days))
        if mailbox:
            bucket.delete(mail_path)
    bucket.put(path, {"status": "paid"})
    bucket.delete(queue)


def timer_event(event):
    trigger = os.environ.get("SITE_CHECKOUT_TIMER_ID")
    if not trigger or "httpMethod" in event or "requestContext" in event:
        return False
    messages = event.get("messages")
    return isinstance(messages, list) and bool(messages) and all(
        isinstance(msg, dict) and (msg.get("event_metadata") or {}).get("event_type") == TIMER_TYPE
        and (msg.get("details") or {}).get("trigger_id") == trigger for msg in messages)


def queue_page(bucket, after, prefix=QUEUE):
    query = urllib.parse.urlencode({"list-type": 2, "prefix": prefix, "max-keys": 12, "start-after": after})
    request = urllib.request.Request(bucket.base + "?" + query, headers=bucket.headers)
    with urllib.request.urlopen(request, timeout=5) as response:
        page = ET.fromstring(response.read())
    return [node.text for node in page.findall("{*}Contents/{*}Key") if node.text]


def deliver_signins(bucket, iam, now, send, deadline):
    """Sign-in letters first: a visitor is waiting for them."""
    try:
        keys = queue_page(bucket, "", terminal.SIGNIN_QUEUE)
    except (OSError, http.client.HTTPException, ET.ParseError) as error:
        print(f"signin letters deferred: {type(error).__name__}")
        return
    for key in keys:
        if time.monotonic() >= deadline:
            break
        request = key.removeprefix(terminal.SIGNIN_QUEUE).removesuffix(".json")
        if not NONCE.fullmatch(request):
            continue
        try:
            terminal.deliver_signin(request, now, bucket,
                                    lambda name, sealed: crypt(iam, name, sealed, decrypt=True), send,
                                    os.environ["SITE_SHARED_SECRET"], os.environ["SESSION_SECRET"])
        except (OSError, http.client.HTTPException, ValueError, KeyError, RuntimeError) as error:
            print(f"signin letter deferred: {type(error).__name__}")


def tick(context, now):
    iam = context.token["access_token"]
    bucket = sub.Bucket(os.environ["SUBSCRIBERS_BUCKET"], iam)
    started = time.monotonic()
    deliver_signins(bucket, iam, now, lambda *args: sub.send_letter(
        iam, os.environ.get("MAIL_FROM", sub.MAIL_FROM), *args), started + 4)
    cursor = (bucket.get(CURSOR) or {}).get("after", "")
    keys = queue_page(bucket, cursor)
    next_key = ""
    deadline = min(time.monotonic() + 12, started + 15)
    for key in keys:
        if time.monotonic() >= deadline:
            break
        next_key = key
        order_id = key.removeprefix(QUEUE).removesuffix(".json")
        if not ORDER.fullmatch(order_id):
            continue
        try:
            finish(bucket, iam, order_id, now, lambda *args: sub.send_letter(
                iam, os.environ.get("MAIL_FROM", sub.MAIL_FROM), *args),
                os.environ["SESSION_SECRET"], os.environ["SITE_SHARED_SECRET"])
        except (OSError, http.client.HTTPException, ValueError, KeyError, RuntimeError) as error:
            print(f"checkout delivery deferred: {type(error).__name__}")
    bucket.put(CURSOR, {"after": next_key})
    return {"ok": True}
