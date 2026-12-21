"""Release a new version of the site's cloud function from this checkout.

Run by .github/workflows/release-function.yml: the function's cloud is not
always reachable from where the code is written, GitHub's runners reach it.
The new version takes every setting of the current one (environment,
secrets, service account, resources) and only replaces the code, then the
live function is asked what a visitor without a sign-in would ask.

Environment: YC_AUTHORIZED_KEY_JSON, the authorized key of a service account
that may release versions of the function. Nothing of the key or of the
function's environment is printed: the log of a public repository is public.
"""

import base64
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

SCRIPTS = pathlib.Path(__file__).resolve().parent
IAM_URL = "https://iam.api.cloud.yandex.net/iam/v1/tokens"
FUNCTIONS_API = "https://serverless-functions.api.cloud.yandex.net/functions/v1"
OPERATIONS_API = "https://operation.api.cloud.yandex.net/operations"
INVOKE_URL = "https://functions.yandexcloud.net"
TIMEOUT_SEC = 60
WAIT_SEC = 180

# The functions released from here: the cloud's id and the files of the archive.
# README names the same files.
FUNCTIONS = {
    "matrix-subscribe": ("d4e10a35209hoff21u3p",
                         ("subscribe_function.py", "terminal_function.py", "terminal_checkout.py",
                          "mcp_function.py", "archive_matrix.py", "ng_live_function.py")),
    "ng-live": (None, ("ng_live_function.py",)),
}
# What a new version takes from the current one, besides the code.
KEPT = ("runtime", "entrypoint", "resources", "executionTimeout", "serviceAccountId", "environment", "secrets",
        "connectivity", "namedServiceAccounts", "logOptions", "storageMounts", "asyncInvocationConfig", "tmpfsSize",
        "concurrency", "mounts", "metadataOptions")


class Failed(Exception):
    pass


def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def sign_pss(private_key, message):
    """RSA-PSS with SHA-256 by the runner's openssl: the standard library has no RSA."""
    with tempfile.TemporaryDirectory() as folder:
        place = pathlib.Path(folder) / "key.pem"
        place.touch(mode=0o600)
        place.write_text(private_key, encoding="ascii")
        done = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32",
             "-sign", str(place)], input=message, capture_output=True, check=False)
    if done.returncode:
        raise Failed("the key could not sign")
    return done.stdout


def make_jwt(key, now):
    """The token the cloud's IAM exchanges for an IAM token."""
    head = {"typ": "JWT", "alg": "PS256", "kid": key["id"]}
    claims = {"aud": IAM_URL, "iss": key["service_account_id"], "iat": int(now), "exp": int(now) + 600}
    signed = ".".join(_b64(json.dumps(part, separators=(",", ":")).encode("utf-8")) for part in (head, claims))
    # The key file of the console starts with a line of comment before the PEM.
    pem = key["private_key"][key["private_key"].index("-----BEGIN"):]
    return f"{signed}.{_b64(sign_pss(pem, signed.encode('ascii')))}"


def archive(files, folder=SCRIPTS):
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as out:
        for name in files:
            out.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), (folder / name).read_bytes(),
                         zipfile.ZIP_DEFLATED)
    return packed.getvalue()


def new_version(function_id, current, content, description):
    body = {name: current[name] for name in KEPT if name in current}
    for name in ("runtime", "entrypoint", "resources", "executionTimeout"):
        if name not in body:
            raise Failed(f"the current version has no {name}")
    return {**body, "functionId": function_id, "description": description[:256],
            "content": base64.b64encode(content).decode("ascii")}


def call(url, token=None, body=None):
    """(status, JSON) of a request. A refusal is an answer, not an exception."""
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode("utf-8"),
                                     headers=headers, method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SEC) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    try:
        found = json.loads(raw or b"{}")
    except ValueError:
        found = {}
    return status, found if isinstance(found, dict) else {}


def _must(status, found, what, *, include_message=True):
    if status != 200:
        # The cloud's message names no secret; its details may.
        message = f" {str(found.get('message', ''))[:200]}" if include_message else ""
        raise Failed(f"{what}: HTTP {status}{message}")
    return found


def checks(name, function_id, ask=call):
    """What the live function answers to a visitor without a sign-in, as (what, passed)."""
    url = f"{INVOKE_URL}/{function_id}"
    if name == "ng-live":
        status, found = ask(url)
        valid = isinstance(found, dict) and (found.get("status") == "ok" or (
            found.get("status") == "stale" and found.get("reason") in ("quote_age", "quote_skew")
        ))
        return [("ng-live returns quotes or a known stale status", status == 200 and valid)]
    status, found = ask(f"{url}?action=session", body={"session": "none"})
    done = [("session without a sign-in is refused", status == 200 and found.get("result") == "expired")]
    if name == "matrix-subscribe":
        status, found = ask(f"{url}?action=logout", body={"session": "none"})
        done.append(("logout is known", status == 200))
        status, found = ask(f"{url}?action=agent", body={"session": "none"})
        done.append(("agent key without a sign-in is refused", status == 200 and found.get("result") == "expired"))
        status, found = ask(f"{url}?action=mcp", body={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        done.append(("MCP without a key is refused", status == 401))
    return done


def release(name, key, description, now=time.time, sleep=time.sleep, ask=call):
    function_id, files = FUNCTIONS[name]
    ng_live = name == "ng-live"
    if ng_live:
        function_id = os.environ.get("NG_LIVE_FUNCTION_ID", "")
        if not function_id.isalnum():
            raise Failed("set NG_LIVE_FUNCTION_ID to the new ng-live function ID")
    token = _must(*ask(IAM_URL, body={"jwt": make_jwt(key, now())}), "IAM token").get("iamToken")
    if not token:
        raise Failed("IAM gave no token")
    current = _must(*ask(f"{FUNCTIONS_API}/versions:byTag?functionId={function_id}&tag=%24latest", token),
                    "current version", include_message=not ng_live)
    if ng_live:
        if current.get("entrypoint") != "ng_live_function.handler":
            raise Failed("ng-live must have the entrypoint ng_live_function.handler")
        finam_token = (current.get("environment") or {}).get("FINAM_API_TOKEN")
        if not isinstance(finam_token, str) or not finam_token.strip():
            raise Failed("set FINAM_API_TOKEN in the current ng-live version's environment before releasing")
    version_description = "" if ng_live else f": {current.get('description', '')!r}"
    print(f"current version {current.get('id')}{version_description}, "
          f"settings {sorted(current.get('environment') or {})}")
    operation = _must(*ask(f"{FUNCTIONS_API}/versions", token,
                           new_version(function_id, current, archive(files), description)), "new version",
                      include_message=not ng_live)
    until = now() + WAIT_SEC
    while not operation.get("done"):
        if now() > until or not operation.get("id"):
            raise Failed("the cloud did not finish the version in time")
        sleep(3)
        operation = _must(*ask(f"{OPERATIONS_API}/{operation['id']}", token), "operation",
                          include_message=not ng_live)
    if operation.get("error"):
        if ng_live:
            raise Failed("the ng-live version was not made; check the operation in Yandex Cloud")
        raise Failed(f"the version was not made: {str(operation['error'].get('message', ''))[:200]}")
    made = (operation.get("response") or {}).get("id")
    print(f"new version {made}: {description!r}")
    # The first call of a new version starts it: give it a moment.
    sleep(5)
    failed = False
    for what, passed in checks(name, function_id, ask):
        print(("ok    " if passed else "FAILED") + " " + what)
        failed = failed or not passed
    if failed:
        raise Failed(f"version {made} is live and does not answer as expected; "
                     f"the one before it was {current.get('id')}")
    return made


def main(argv):
    name = argv[1] if len(argv) > 1 else ""
    if name not in FUNCTIONS:
        print(f"usage: release_function.py <{'|'.join(FUNCTIONS)}> [description]")
        return 2
    try:
        key = json.loads(os.environ.get("YC_AUTHORIZED_KEY_JSON") or "")
        if not all(isinstance(key.get(field), str) for field in ("id", "service_account_id", "private_key")):
            raise ValueError
    except (ValueError, AttributeError):
        print("YC_AUTHORIZED_KEY_JSON is not the authorized key of a service account")
        return 1
    try:
        release(name, key, argv[2] if len(argv) > 2 else "released from the repository")
    except (Failed, OSError) as error:
        print(f"release failed: {error if isinstance(error, Failed) else type(error).__name__}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
