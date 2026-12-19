"""Let a Terminal subscriber into the private part of the site.

The site sells nothing: subscriptions are bought and kept in the Telegram bot
(glayned/termbot). The bot gives a subscriber a one-time link to /terminal/,
the page posts the token from the link here, and this Yandex Cloud Function
answers with a session and with what the subscription covers.

    POST ?action=login    {"token"}    -> session, access
    POST ?action=session  {"session"}  -> access
    POST ?action=options  {"session", "market"}  -> access, data
    POST ?action=logout   {"session"}  -> the sign-in is closed
    POST ?action=agent    {"session", "do"}  -> the key of the subscriber's agent
    POST ?action=email    {"session", "do", "email", "lang"}  -> the address of the account
    POST ?action=bind     {"token", "session"}  -> the address is the account's
    POST ?action=signin   {"email", "lang"}  -> a letter with a one-time link

`options` gives a subscriber the options page of a market: the file that
`build_terminal_options.py` puts into `terminal/options/` of the bucket. The
site itself is public and static, so this is the only way to the numbers.

A login token is `login.<telegram id>.<expiry>.<nonce>.<signature>`, signed by
the bot with SITE_SHARED_SECRET and valid for ten minutes. Each nonce is let
in once: it is written to `limits/logins/` of the subscribers' bucket, whose
lifecycle rule deletes `limits/` after a day.

A session is `session.<telegram id>.<expiry>.<sign-in id>.<signature>`, signed
with SESSION_SECRET, kept by the page in localStorage for 30 days. It proves
who the visitor is, not that they have paid: the bot is asked about the
subscription on every request, so access ends when the subscription does.

A subscriber has at most MAX_SESSIONS sign-ins at a time: their ids are kept in
`sessions/<hash of the telegram id>.json` of the subscribers' bucket, and a new
sign-in pushes out the oldest one, whose session then answers "expired" with
`reason: "replaced"`. So links handed out to other people close the
subscriber's own devices.

`options` counts what a subscriber takes in a day (UTC) in
`usage/<date>/<hash>.json`: the number of answers with data and the networks
they went to (a hash of the address without its last part). After
DAILY_REQUESTS the answer is "limit" until the next day. Nothing deletes
`usage/`: it is the record the owner reads to see a shared sign-in.

`agent` gives a subscriber the key their own AI agent reads the matrix with
(`mcp_function.py`): `agent.<telegram id>.<key id>.<signature>`. The id of the
one key in force is kept in `agents/<hash>.json`; `do` is "create" (a new key,
the old one stops working), "revoke" or anything else to see whether there is
one. The key is shown once and is not stored. The agent's requests are counted
apart from the pages', in `usage/<date>/agent-<hash>.json`.

An account is the number subscriptions are kept under in the bot. Today it is
the Telegram id; numbers from 2**52 up to 2**53 are used for accounts opened on the site
without Telegram, so a session, a key and an address never need to know which
kind they belong to. An account has at most one e-mail address, for signing in
without Telegram. `email` with `do: "set"` sends a letter to the address
(link `/terminal/#bind=`, an hour); `bind` with its token writes
`accounts/email/<hash of the address>.json` -> the account and
`accounts/<hash of the account>.json` -> the hash and a masked hint; the
address itself is not stored. The request waits in
`limits/binds/<hash of the address>/<hash of the account>.json`, one per
account, so another account asking for the same address does not cancel it.
The link binds only in a browser signed in to the account that asked: the
letter does not say which account that is, so a link someone else asked for
cannot take the address. An address confirmed for another account moves to it.
`do: "remove"` deletes both.

`account` is not for the page: with the checkout secret in its header the
bot's admin asks which account an address signs in to and gets the number and
the masked hint.

`signin` answers "ok" whether or not the address belongs to an account, so the
form does not tell whose addresses are here. Neither does the time of the
answer: for any address it only counts the network, seals the address with the
checkout's KMS key and puts the request into `limits/signin-queue/`. The
minute timer of `terminal_checkout.tick` opens the queue: for a known address it
sends a login link signed exactly as the bot's, and `login` takes it from there:
the same sessions, the same MAX_SESSIONS. Letters are limited per network, per
address, per account and per day. A request the timer could not serve in
SIGNIN_WAIT is dropped; the lifecycle rule of `limits/` is the backstop.

It is released together with `subscribe_function.py` (it imports its bucket
client). Environment: SUBSCRIBERS_BUCKET, SITE_SHARED_SECRET, SESSION_SECRET,
BOT_API_URL (the bot's API Gateway, without a trailing slash).
"""

import base64
import datetime as dt
import hashlib
import hmac
import html
import http.client
import json
import os
import re
import urllib.error
import urllib.request

import subscribe_function as sub

SESSION_TTL = dt.timedelta(days=30)
# Sign-ins a subscriber keeps at once: a phone and a computer.
MAX_SESSIONS = 2
# Answers with data a subscriber gets in a day. Opening a page is one; the files change twice a day.
# The pages name the number in their "limit" message.
DAILY_REQUESTS = 200
# Networks remembered per subscriber and day.
NETWORKS_KEPT = 20
# Products of the bot that open the private part of the site: the Telegram subscription
# alone does not. The same list is SITE_PRODUCTS of termbot (app/tariffs.py).
SITE_PRODUCTS = ("site_terminal",)
# Markets with an options page; the same list as in build_terminal_options.py.
OPTIONS_MARKETS = ("NG", "CL", "GC", "SI", "CC", "KC")
# The overview of all of them is one more file next to their pages.
OPTIONS_OVERVIEW = "ALL"


# A link from a letter lives longer than the bot's: mail can be slow.
MAIL_LOGIN_TTL = dt.timedelta(minutes=20)
BIND_TTL = dt.timedelta(hours=1)
# Letters of this module per day. Postbox takes 200; the matrix mailing counts
# its own 150 (`sub.DAILY_LETTERS`). And confirmation letters one account may
# ask for in a day.
DAILY_LETTERS = 40
DAILY_BINDS = 5
# Sign-in letters one address gets in a day.
DAILY_PER_ADDRESS = 6
# Sign-in requests wait here for the timer; the address in them is sealed.
SIGNIN_QUEUE = "limits/signin-queue/"
# A request older than this gets no letter: the visitor has given up or asked again.
SIGNIN_WAIT = dt.timedelta(minutes=15)

LETTERS = {
    "ru": {
        "signin": ("Вход в закрытый раздел", "Вход в закрытый раздел",
                   "Кто-то запросил вход на investrolog.pro по этому адресу. Нажмите кнопку, чтобы войти.",
                   "Войти",
                   "Ссылка одноразовая и действует 20 минут. Если вход запросили не вы, ничего не делайте."),
        "bind": ("Подтвердите адрес для входа", "Подтвердите адрес",
                 "Этот адрес указали в закрытом разделе investrolog.pro как резервный способ входа без Telegram.",
                 "Подтвердить адрес",
                 "Откройте ссылку в течение часа в браузере, где вы вошли в кабинет. Если адрес указали не вы, ничего не делайте."),
        "paid": ("Оплата получена: доступ открыт", "Оплата получена",
                 "Доступ к закрытому разделу investrolog.pro оплачен на {days} дней. Нажмите кнопку, чтобы войти.",
                 "Войти",
                 "Ссылка одноразовая и действует 20 минут. Позже войдите по этому e-mail на странице Терминала: придёт новая ссылка."),
        "telegram": ("Оплата получена: откройте бота", "Оплата получена",
                     "Осталось открыть бота @DiTradeApp по кнопке. Он включит подписку на вашем аккаунте Telegram и пришлёт приглашение в группу.",
                     "Открыть в Telegram",
                     "Срок подписки начнётся, когда вы откроете бота. Ссылка работает один раз, не пересылайте её."),
    },
    "en": {
        "signin": ("Sign in to the private section", "Sign in to the private section",
                   "Someone asked to sign in to investrolog.pro with this address. Press the button to sign in.",
                   "Sign in",
                   "The link works once and for 20 minutes. If it was not you, do nothing."),
        "bind": ("Confirm your sign-in address", "Confirm the address",
                 "This address was entered in the private section of investrolog.pro as a way to sign in without Telegram.",
                 "Confirm the address",
                 "Open the link within an hour in the browser where you are signed in. If it was not you, do nothing."),
        "paid": ("Payment received: access is open", "Payment received",
                 "Access to the private section of investrolog.pro is paid for {days} days. Press the button to sign in.",
                 "Sign in",
                 "The link works once and for 20 minutes. Later, sign in with this e-mail on the Terminal page: a new link will arrive."),
        "telegram": ("Payment received: open the bot", "Payment received",
                     "One step left: open the @DiTradeApp bot with the button. It activates the subscription on your Telegram account and sends the group invite.",
                     "Open in Telegram",
                     "The subscription period starts when you open the bot. The link works once, do not forward it."),
    },
}


def _sign(secret, payload):
    return sub._b64(hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest())


def _read(secret, token, purpose, fields, now):
    """The fields between purpose and signature of a valid token, else None."""
    parts = token.split(".") if isinstance(token, str) and len(token) < 300 else []
    if len(parts) != fields + 2 or parts[0] != purpose:
        return None
    if not hmac.compare_digest(_sign(secret, ".".join(parts[:-1])), parts[-1]):
        return None
    if not (parts[1].isascii() and parts[1].isdigit() and parts[2].isascii() and parts[2].isdigit()):
        return None
    if now.timestamp() > int(parts[2]):
        return None
    return parts[1:-1]


def read_login(secret, token, now):
    """(telegram id, nonce) from a link issued by the bot; None if forged or expired."""
    found = _read(secret, token, "login", 3, now)
    if not found or not re.fullmatch(r"[0-9a-f]{16}", found[2]):
        return None
    return int(found[0]), found[2]


def make_session(secret, user_id, now, ident):
    payload = f"session.{user_id}.{int((now + SESSION_TTL).timestamp())}.{ident}"
    return f"{payload}.{_sign(secret, payload)}"


def read_session(secret, token, now):
    """(telegram id, sign-in id) of a session signed here and not expired, else None.
    A session from before sign-ins had ids is not one."""
    found = _read(secret, token, "session", 3, now)
    if not found or not re.fullmatch(r"[0-9a-f]{16}", found[2]):
        return None
    return int(found[0]), found[2]


def _owner(secret, user_id):
    """The name of a subscriber's objects in the bucket: not the Telegram id itself."""
    return _sign(secret, f"owner.{user_id}")[:32]


def _sessions(bucket, owner, now):
    """Sign-ins of a subscriber that have not expired, oldest first."""
    kept = (bucket.get(f"sessions/{owner}.json") or {}).get("sessions") or []
    return [item for item in kept if item.get("expires", 0) > now.timestamp()]


def open_session(bucket, secret, user_id, now, ident):
    """Add a sign-in; the oldest ones above MAX_SESSIONS are closed."""
    owner = _owner(secret, user_id)
    kept = _sessions(bucket, owner, now) + [{"id": ident, "expires": int((now + SESSION_TTL).timestamp())}]
    bucket.put(f"sessions/{owner}.json", {"sessions": kept[-MAX_SESSIONS:]})


def close_session(bucket, secret, token, now):
    found = read_session(secret, token, now)
    if not found:
        return
    owner = _owner(secret, found[0])
    kept = _sessions(bucket, owner, now)
    left = [item for item in kept if item.get("id") != found[1]]
    if len(left) != len(kept):
        bucket.put(f"sessions/{owner}.json", {"sessions": left})


def _network(source):
    """The address without its last part: devices of one home or office are one network."""
    if ":" in source:
        return ":".join(source.split(":")[:3])
    return ".".join(source.split(".")[:3])


def spend(bucket, secret, user_id, source, now, kind="", limit=None):
    """Count one answer with data for the subscriber today; False when the day is used up.
    Two requests at the same moment may count as one: the limit is far above a reader's day.
    `kind` keeps a count of its own, as the agent's does."""
    key = f"usage/{now:%Y-%m-%d}/{kind}{_owner(secret, user_id)}.json"
    used = bucket.get(key) or {}
    count = used.get("count", 0)
    if count >= (DAILY_REQUESTS if limit is None else limit):
        return False
    networks = used.get("networks") or []
    network = _sign(secret, f"network.{now:%Y-%m-%d}.{_network(source)}")[:16] if source else None
    if network and network not in networks and len(networks) < NETWORKS_KEPT:
        networks = networks + [network]
    bucket.put(key, {"user_id": user_id, "count": count + 1, "networks": networks})
    return True


def access(subscriptions):
    """What the bot's list of subscriptions means for the site."""
    mine = [item for item in subscriptions if item.get("product") in SITE_PRODUCTS]
    active = [item["expires_at"] for item in mine if item.get("active") and item.get("expires_at")]
    if active:
        return {"active": True, "expires_at": max(active)}
    ended = [item["expires_at"] for item in mine if item.get("expires_at")]
    return {"active": False, "expires_at": max(ended) if ended else None}


def ask_bot(base_url, secret, user_id):
    request = urllib.request.Request(
        f"{base_url.rstrip('/')}/site/subscription", method="POST",
        data=json.dumps({"user_id": user_id}).encode("utf-8"),
        headers={"X-Site-Secret": secret, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=sub.TIMEOUT_SEC) as response:
        return json.loads(response.read())["subscriptions"]


def claim(bucket, key, value):
    """Create the object unless it exists: True for the one caller that made
    it. The check and the write are one request, so two visitors who open
    the same link at the same moment cannot both pass."""
    request = urllib.request.Request(
        bucket.base + key, method="PUT", data=json.dumps(value).encode("utf-8"),
        headers={**bucket.headers, "Content-Type": "application/json", "If-None-Match": "*"})
    try:
        with urllib.request.urlopen(request, timeout=sub.TIMEOUT_SEC):
            return True
    except urllib.error.HTTPError as error:
        if error.code in (409, 412):
            return False
        raise


def login(token, now, bucket, subscriptions, shared_secret, session_secret, claim=claim):
    """Exchange a link from the bot for a session. `subscriptions(user_id)`
    asks the bot. A link that is forged, expired or already used is "expired"."""
    found = read_login(shared_secret, token, now)
    if not found:
        return {"result": "expired"}
    user_id, nonce = found
    key = f"limits/logins/{nonce}.json"
    if bucket.get(key):
        return {"result": "expired"}
    # Asked before the nonce is spent: if the bot does not answer, the same
    # link works on a retry.
    granted = access(subscriptions(user_id))
    if not claim(bucket, key, {"used_at": sub._stamp(now)}):
        return {"result": "expired"}
    ident = os.urandom(8).hex()
    open_session(bucket, session_secret, user_id, now, ident)
    return {"result": "ok", "session": make_session(session_secret, user_id, now, ident), "access": granted,
            "email": linked(bucket, session_secret, user_id)}


def make_login(secret, user_id, now):
    """A link token as the bot signs it (termbot, app/services/site.py)."""
    payload = f"login.{user_id}.{int((now + MAIL_LOGIN_TTL).timestamp())}.{os.urandom(8).hex()}"
    return f"{payload}.{_sign(secret, payload)}"


def _address(secret, email):
    """The name of an address in the bucket: not the address, and not a hash anyone can compute."""
    return hmac.new(secret.encode("utf-8"), f"email.{email.lower()}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def _mailbox(value):
    """The address as letters go to it and as it is hashed: in lower case, so
    the mailbox that confirmed is the one that gets the links."""
    address = sub.normalize_email(value)
    return address.lower() if address else None


def _hint(email):
    local, _, domain = email.rpartition("@")
    return f"{local[:1]}•••@{domain}"


def _letter(kind, lang, link, **values):
    subject, title, lead, button, note = LETTERS[lang][kind]
    lead = lead.format(**values)
    page = sub.LETTER.format(lang=lang, link=html.escape(link, quote=True), subject=html.escape(subject),
                             title=html.escape(title), lead=html.escape(lead), button=html.escape(button),
                             note=html.escape(note))
    return subject, f"{title}\n\n{lead}\n\n{button}: {link}\n\n{note}\n", page


def _recent(record, now):
    last = (record or {}).get("last_letter_at")
    return bool(last) and now - dt.datetime.fromisoformat(last.replace("Z", "+00:00")) < sub.RESEND_AFTER


def _page(lang):
    return f"{sub.SITE}{'/en' if lang == 'en' else ''}/terminal/"


def linked(bucket, secret, user_id):
    """The masked address the account signs in with, or None."""
    return (bucket.get(f"accounts/{_owner(secret, user_id)}.json") or {}).get("hint")


def account(email, bucket, secret):
    """The account an address signs in to and its masked hint, for the bot's admin."""
    address = _mailbox(email)
    ident = _address(secret, address) if address else None
    found = (bucket.get(f"accounts/email/{ident}.json") or {}).get("account") if ident else None
    if found is None:
        return {"result": "unknown"}
    kept = bucket.get(f"accounts/{_owner(secret, found)}.json") or {}
    if kept.get("email") != ident:
        return {"result": "unknown"}
    return {"result": "ok", "account": found, "hint": kept.get("hint") or _hint(address)}


def is_site_account(user_id):
    return (1 << 52) <= user_id < (1 << 53)


def _unlink(bucket, secret, user_id):
    place = f"accounts/{_owner(secret, user_id)}.json"
    kept = bucket.get(place) or {}
    if kept.get("email"):
        path = f"accounts/email/{kept['email']}.json"
        current, etag = bucket.read(path)
        if (current or {}).get("account") == user_id:
            bucket.replace(path, {}, etag)
        bucket.put(place, {})


def email(token, do, address, lang, now, bucket, send, session_secret):
    """See, set or remove the address of the signed-in account. "set" only
    sends the letter: the address is the account's once its link is opened."""
    user_id, refused = _visitor(token, now, bucket, session_secret)
    if refused:
        return refused
    if is_site_account(user_id) and do in ("remove", "set"):
        return {"result": "protected", "email": linked(bucket, session_secret, user_id)}
    if do == "remove":
        _unlink(bucket, session_secret, user_id)
    elif do == "set":
        address = _mailbox(address)
        if not address:
            return {"result": "invalid"}
        ident = _address(session_secret, address)
        key = _pending(session_secret, ident, user_id)
        asked = bucket.get(key) or {}
        if asked.get("account") != user_id or not _recent(asked, now):
            if not sub._count(bucket, f"limits/{now:%Y-%m-%d}/bind-{_owner(session_secret, user_id)}.json", DAILY_BINDS):
                return {"result": "limit"}
            if not sub._count(bucket, f"limits/{now:%Y-%m-%d}/terminal-letters.json", DAILY_LETTERS):
                return {"result": "limit"}
            payload = f"bind.{user_id}.{int((now + BIND_TTL).timestamp())}.{ident}"
            # Written before the letter: the link is good only for the request it came from.
            bucket.put(key, {"account": user_id, "hint": _hint(address), "last_letter_at": sub._stamp(now)})
            try:
                send(address, *_letter("bind", lang, f"{_page(lang)}#bind={payload}.{_sign(session_secret, payload)}"))
            except Exception:
                bucket.delete(key)
                raise
        return {"result": "ok", "email": linked(bucket, session_secret, user_id), "sent": True}
    return {"result": "ok", "email": linked(bucket, session_secret, user_id)}


def _pending(secret, ident, user_id):
    """Where an account's request to bind an address waits for its letter."""
    return f"limits/binds/{ident}/{_owner(secret, user_id)}.json"


def bind(token, session, now, bucket, session_secret):
    """Follow the link of a confirmation letter: the address becomes the account's.
    Only in a browser signed in to that account: whose link it is, the letter does not say."""
    found = _read(session_secret, token, "bind", 3, now)
    if not found or not re.fullmatch(r"[0-9a-f]{32}", found[2]):
        return {"result": "expired"}
    user_id, ident = int(found[0]), found[2]
    pending = _pending(session_secret, ident, user_id)
    asked = bucket.get(pending) or {}
    if asked.get("account") != user_id:
        return {"result": "expired"}
    viewer, refused = _visitor(session, now, bucket, session_secret)
    if refused or viewer != user_id:
        return {"result": "elsewhere"}
    if is_site_account(user_id):
        return {"result": "protected"}
    path = f"accounts/email/{ident}.json"
    previous, etag = bucket.read(path)
    was = (previous or {}).get("account")
    if was is not None and is_site_account(was):
        return {"result": "protected"}
    if not bucket.replace(path, {"account": user_id, "linked_at": sub._stamp(now)}, etag):
        return {"result": "expired"}
    if was is not None and was != user_id:
        place = f"accounts/{_owner(session_secret, was)}.json"
        kept, tag = bucket.read(place)
        # Confirmed again meanwhile, the address is theirs once more: their record stays.
        if (kept or {}).get("email") == ident and (bucket.get(path) or {}).get("account") != was:
            bucket.replace(place, {}, tag)
    old = bucket.get(f"accounts/{_owner(session_secret, user_id)}.json") or {}
    if old.get("email") != ident:
        _unlink(bucket, session_secret, user_id)
    bucket.put(f"accounts/{_owner(session_secret, user_id)}.json",
               {"email": ident, "hint": asked.get("hint"), "linked_at": sub._stamp(now)})
    bucket.delete(pending)
    return {"result": "ok", "email": asked.get("hint")}


def signin(address, lang, source, now, bucket, seal):
    """Queue a login letter for the timer. The work and the answer are the same
    for every address: whether an account has it is decided by the timer.
    `seal(request id, address)` encrypts the address."""
    address = _mailbox(address)
    if not address:
        return {"result": "invalid"}
    origin = hashlib.sha256(f"{now:%Y-%m-%d}:{source}".encode("utf-8")).hexdigest()[:32]
    if not sub._count(bucket, f"limits/{now:%Y-%m-%dT%H}/signin-{origin}.json", sub.PER_SOURCE_HOURLY):
        return {"result": "limit"}
    request = os.urandom(16).hex()
    bucket.put(f"{SIGNIN_QUEUE}{request}.json",
               {"ciphertext": seal(request, address), "lang": lang, "asked_at": sub._stamp(now)})
    return {"result": "ok"}


def deliver_signin(request, now, bucket, unseal, send, shared_secret, session_secret):
    """Serve one queued request: a login link to the address if an account has it.
    A request whose letter did not leave stays for the next run."""
    place = f"{SIGNIN_QUEUE}{request}.json"
    asked = bucket.get(place)
    if not asked:
        return
    when = asked.get("asked_at")
    if when and now - dt.datetime.fromisoformat(when.replace("Z", "+00:00")) <= SIGNIN_WAIT:
        address = _mailbox(unseal(request, asked.get("ciphertext", "")))
        if address:
            lang = "en" if asked.get("lang") == "en" else "ru"
            _signin_letter(address, lang, now, bucket, send, shared_secret, session_secret)
    bucket.delete(place)


def _signin_letter(address, lang, now, bucket, send, shared_secret, session_secret):
    ident = _address(session_secret, address)
    account = (bucket.get(f"accounts/email/{ident}.json") or {}).get("account")
    key = f"limits/signins/{ident}.json"
    if account is None or _recent(bucket.get(key), now):
        return
    # The account's own record decides: an address it no longer names does not sign in.
    if (bucket.get(f"accounts/{_owner(session_secret, account)}.json") or {}).get("email") != ident:
        return
    # One mailbox cannot use up the day of everyone's letters.
    mailbox = f"limits/{now:%Y-%m-%d}/signin-{ident}.json"
    if not sub._count(bucket, mailbox, DAILY_PER_ADDRESS):
        return
    day = f"limits/{now:%Y-%m-%d}/terminal-letters.json"
    if not sub._count(bucket, day, DAILY_LETTERS):
        _refund(bucket, mailbox)
        print("signin: the day's letters are used up")
        return
    bucket.put(key, {"last_letter_at": sub._stamp(now)})
    try:
        send(address, *_letter("signin", lang, f"{_page(lang)}#login={make_login(shared_secret, account, now)}"))
    except Exception:
        # The request stays queued: its retry is charged again, so this try is not.
        bucket.delete(key)
        _refund(bucket, mailbox)
        _refund(bucket, day)
        raise


def _refund(bucket, key):
    used = (bucket.get(key) or {}).get("count", 0)
    if used > 0:
        bucket.put(key, {"count": used - 1})


def _visitor(token, now, bucket, session_secret):
    """(telegram id, None) for a sign-in that is still open, else (None, the answer)."""
    found = read_session(session_secret, token, now)
    if not found:
        return None, {"result": "expired"}
    user_id, ident = found
    if all(item.get("id") != ident for item in _sessions(bucket, _owner(session_secret, user_id), now)):
        # Signed here and not expired, yet not in the list: newer sign-ins pushed it out.
        return None, {"result": "expired", "reason": "replaced"}
    return user_id, None


def resume(token, now, bucket, subscriptions, session_secret):
    user_id, refused = _visitor(token, now, bucket, session_secret)
    return refused or {"result": "ok", "access": access(subscriptions(user_id)),
                       "email": linked(bucket, session_secret, user_id)}


def options(token, market, now, bucket, subscriptions, session_secret, source=""):
    """The options page of a market, or the overview of all, for a signed-in visitor whose
    subscription is active. `data` is None until the first upload."""
    if market not in OPTIONS_MARKETS and market != OPTIONS_OVERVIEW:
        return {"result": "unknown"}
    user_id, refused = _visitor(token, now, bucket, session_secret)
    if refused:
        return refused
    answer = {"result": "ok", "access": access(subscriptions(user_id))}
    if answer["access"]["active"]:
        data = bucket.get(f"terminal/options/{market}.json")
        # A page that is not uploaded yet takes nothing from the day.
        if data is not None and not spend(bucket, session_secret, user_id, source, now):
            return {"result": "limit", "access": answer["access"]}
        answer["data"] = data
    return answer


def make_agent_key(secret, user_id, ident):
    payload = f"agent.{user_id}.{ident}"
    return f"{payload}.{_sign(secret, payload)}"


def read_agent_key(secret, key):
    """(telegram id, key id) of a key signed here, else None. It has no expiry:
    the subscription and the key in force are checked on every request."""
    parts = key.split(".") if isinstance(key, str) and len(key) < 300 else []
    if len(parts) != 4 or parts[0] != "agent" or not (parts[1].isascii() and parts[1].isdigit()):
        return None
    if not re.fullmatch(r"[0-9a-f]{16}", parts[2]):
        return None
    if not hmac.compare_digest(_sign(secret, ".".join(parts[:3])), parts[3]):
        return None
    return int(parts[1]), parts[2]


def agent_key(bucket, secret, user_id):
    """The record of the subscriber's key in force: {"id", "created"}, or None."""
    kept = bucket.get(f"agents/{_owner(secret, user_id)}.json") or {}
    return kept if kept.get("id") else None


def agent(token, do, now, bucket, subscriptions, session_secret):
    """See, create or revoke the key of the subscriber's agent. A key is made
    for an active subscription only; revoking needs none."""
    user_id, refused = _visitor(token, now, bucket, session_secret)
    if refused:
        return refused
    answer = {"result": "ok", "access": access(subscriptions(user_id))}
    place = f"agents/{_owner(session_secret, user_id)}.json"
    if do == "create" and answer["access"]["active"]:
        ident = os.urandom(8).hex()
        bucket.put(place, {"id": ident, "created": sub._stamp(now)})
        answer["key"] = make_agent_key(session_secret, user_id, ident)
    elif do == "revoke":
        bucket.put(place, {})
    kept = agent_key(bucket, session_secret, user_id)
    answer["agent"] = {"created": kept.get("created")} if kept else None
    return answer


ACTIONS = ("login", "session", "options", "logout", "agent", "email", "bind", "signin",
           "checkout-config", "checkout-start", "checkout-status", "account")


def handler(event, context):
    now = dt.datetime.now(dt.timezone.utc)
    method = event.get("httpMethod", "GET")
    action = (event.get("queryStringParameters") or {}).get("action", "")
    origin = sub._header(event, "origin")
    if method == "OPTIONS":
        return sub._answer(204, {}, origin)
    if method != "POST" or action not in ACTIONS:
        return sub._answer(404, {"ok": False, "error": "unknown"}, origin)
    try:
        raw = event.get("body") or ""
        if action.startswith("checkout-") and len(raw) > 4096:
            raise ValueError
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw).decode("utf-8")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError
    except ValueError:
        return sub._answer(400, {"ok": False, "error": "invalid"}, origin)

    shared_secret = os.environ["SITE_SHARED_SECRET"]
    session_secret = os.environ["SESSION_SECRET"]
    if action == "account":
        # For the bot's admin only: the account an address signs in to.
        key = os.environ.get("SITE_CHECKOUT_SECRET", "")
        given = sub._header(event, "x-site-checkout-secret")
        if not key or not hmac.compare_digest(key.encode("utf-8"), given.encode("utf-8")):
            return sub._answer(403, {"ok": False, "error": "forbidden"}, origin)

    def subscriptions(user_id):
        return ask_bot(os.environ["BOT_API_URL"], shared_secret, user_id)

    lang = "en" if payload.get("lang") == "en" else "ru"
    source = ((event.get("requestContext") or {}).get("identity") or {}).get("sourceIp", "")

    def send(to, subject, plain, page):
        sub.send_letter(context.token["access_token"], os.environ.get("MAIL_FROM", sub.MAIL_FROM),
                        to, subject, plain, page)

    try:
        bucket = sub.Bucket(os.environ["SUBSCRIBERS_BUCKET"], context.token["access_token"])
        if action.startswith("checkout-"):
            import terminal_checkout
            answer = terminal_checkout.public(action, payload, source, lang, now, bucket, context)
        elif action == "account":
            answer = account(payload.get("email"), bucket, session_secret)
        elif action == "email":
            answer = email(payload.get("session", ""), payload.get("do"), payload.get("email"), lang, now,
                           bucket, send, session_secret)
        elif action == "bind":
            answer = bind(payload.get("token", ""), payload.get("session", ""), now, bucket, session_secret)
        elif action == "signin":
            import terminal_checkout
            answer = signin(payload.get("email"), lang, source, now, bucket,
                            lambda request, address: terminal_checkout.crypt(
                                context.token["access_token"], request, address))
        elif action == "login":
            answer = login(payload.get("token", ""), now, bucket, subscriptions, shared_secret, session_secret)
        elif action == "options":
            answer = options(payload.get("session", ""), payload.get("market"), now, bucket,
                             subscriptions, session_secret, source)
        elif action == "agent":
            answer = agent(payload.get("session", ""), payload.get("do"), now, bucket, subscriptions, session_secret)
        elif action == "logout":
            close_session(bucket, session_secret, payload.get("session", ""), now)
            answer = {"result": "ok"}
        else:
            answer = resume(payload.get("session", ""), now, bucket, subscriptions, session_secret)
    except (OSError, http.client.HTTPException, ValueError, KeyError) as error:
        # No Telegram id in the log: only the kind of failure.
        print(f"{action} failed: {type(error).__name__}")
        return sub._answer(502, {"ok": False, "error": "unavailable"}, origin)
    result = sub._answer(200, {"ok": True, **answer}, origin)
    if action.startswith("checkout-"):
        result["headers"]["Cache-Control"] = "no-store"
    return result
