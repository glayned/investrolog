import base64
import contextlib
import io
import json
import pathlib
import subprocess
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import release_function as rel

ROOT = pathlib.Path(__file__).resolve().parents[1]
CURRENT = {"id": "old", "functionId": "f", "runtime": "python312", "entrypoint": "subscribe_function.handler",
           "resources": {"memory": "134217728"}, "executionTimeout": "10s", "serviceAccountId": "sa",
           "environment": {"TOKEN_SECRET": "do-not-print"}, "secrets": [{"id": "s", "environmentVariable": "X"}],
           "metadataOptions": {"gceHttpEndpoint": "DISABLED"}, "status": "ACTIVE", "createdAt": "2026-12-01T00:00:00Z", "imageSize": "1", "tags": ["$latest"],
           "description": "before"}


def key_pair():
    pem = subprocess.run(["openssl", "genrsa", "2048"], capture_output=True, check=True).stdout.decode("ascii")
    return {"id": "key-id", "service_account_id": "sa-id",
            "private_key": "PLEASE DO NOT REMOVE THIS LINE! Yandex.Cloud SA Key ID <key-id>\n" + pem}, pem


class Cloud:
    """The cloud's answers to `call`, with what was asked."""

    def __init__(self, live=None, error=None):
        self.asked, self.live, self.error = [], live or {}, error

    def __call__(self, url, token=None, body=None):
        self.asked.append((url, token, body))
        if url == rel.IAM_URL:
            return 200, {"iamToken": "iam"}
        if "versions:byTag" in url:
            return 200, CURRENT
        if url.endswith("/versions"):
            return 200, {"id": "op", "done": False}
        if url.startswith(rel.OPERATIONS_API):
            return 200, {"id": "op", "done": True, **({"error": {"message": self.error}} if self.error
                                                      else {"response": {"id": "new"}})}
        action = url.split("action=")[1]
        return self.live.get(action, (401, {}) if action == "mcp" else (200, {"ok": True, "result": "expired"}))


class Release(unittest.TestCase):
    def setUp(self):
        self.key, self.pem = key_pair()

    def release(self, cloud):
        clock = iter(range(1000, 100000, 10))
        return rel.release("matrix-subscribe", self.key, "main abc1234", now=lambda: next(clock),
                           sleep=lambda seconds: None, ask=cloud)

    def test_jwt_is_signed_by_the_key(self):
        token = rel.make_jwt(self.key, 1000)
        head, claims, signature = token.split(".")
        pad = lambda part: base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
        self.assertEqual(json.loads(pad(head)), {"typ": "JWT", "alg": "PS256", "kid": "key-id"})
        self.assertEqual(json.loads(pad(claims)), {"aud": rel.IAM_URL, "iss": "sa-id", "iat": 1000, "exp": 1600})
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            (folder / "key.pem").write_text(self.pem)
            (folder / "sig").write_bytes(pad(signature))
            subprocess.run(["openssl", "rsa", "-in", "key.pem", "-pubout", "-out", "pub.pem"], cwd=folder,
                           capture_output=True, check=True)
            checked = subprocess.run(
                ["openssl", "dgst", "-sha256", "-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32",
                 "-verify", "pub.pem", "-signature", "sig"], cwd=folder, input=f"{head}.{claims}".encode("ascii"),
                capture_output=True, check=False)
        self.assertEqual(checked.returncode, 0, checked.stdout)

    def test_new_version_keeps_the_settings_and_replaces_the_code(self):
        cloud = Cloud()
        self.assertEqual(self.release(cloud), "new")
        url, token, body = next(asked for asked in cloud.asked if asked[0].endswith("/versions"))
        self.assertEqual(token, "iam")
        self.assertEqual(body["functionId"], "d4e10a35209hoff21u3p")
        self.assertEqual(body["description"], "main abc1234")
        for name in ("runtime", "entrypoint", "resources", "executionTimeout", "serviceAccountId", "environment",
                     "secrets", "metadataOptions"):
            self.assertEqual(body[name], CURRENT[name], name)
        # What the cloud tells about a version and does not take for a new one.
        for name in ("id", "status", "createdAt", "imageSize", "tags"):
            self.assertNotIn(name, body)
        packed = zipfile.ZipFile(io.BytesIO(base64.b64decode(body["content"])))
        self.assertEqual(tuple(packed.namelist()), rel.FUNCTIONS["matrix-subscribe"][1])
        self.assertEqual(packed.read("mcp_function.py"), (ROOT / "scripts" / "mcp_function.py").read_bytes())

    def test_function_that_answers_wrong_fails_the_release(self):
        for live in ({"mcp": (200, {})}, {"session": (200, {"ok": True, "result": "ok"})}, {"agent": (404, {})}):
            with self.assertRaises(rel.Failed) as caught:
                self.release(Cloud(live))
            self.assertIn("old", str(caught.exception))

    def test_version_the_cloud_did_not_make(self):
        with self.assertRaises(rel.Failed):
            self.release(Cloud(error="quota"))

    def test_ng_live_releases_only_its_handler_to_the_configured_function(self):
        cloud = Cloud()
        environment = {"FINAM_API_TOKEN": "finam-test-value", "OTHER_SETTING": "keep"}
        out = io.StringIO()

        def ask(url, token=None, body=None):
            if "versions:byTag" in url:
                cloud.asked.append((url, token, body))
                return 200, {**CURRENT, "entrypoint": "ng_live_function.handler", "environment": environment}
            if url == f"{rel.INVOKE_URL}/liveid":
                self.assertIsNone(body)
                return 200, {"status": "stale", "reason": "quote_age"}
            return cloud(url, token, body)

        with patch.dict("os.environ", NG_LIVE_FUNCTION_ID="liveid"), contextlib.redirect_stdout(out):
            self.assertEqual(rel.release("ng-live", self.key, "test", now=lambda: 1000,
                                         sleep=lambda seconds: None, ask=ask), "new")
        _, _, body = next(c for c in cloud.asked if c[0].endswith("/versions"))
        self.assertEqual(body["functionId"], "liveid")
        self.assertEqual(body["environment"], environment)
        self.assertNotIn(environment["FINAM_API_TOKEN"], out.getvalue())
        packed = zipfile.ZipFile(io.BytesIO(base64.b64decode(body["content"])))
        self.assertEqual(packed.namelist(), ["ng_live_function.py"])

    def test_ng_live_smoke_rejects_provider_errors(self):
        for code, payload, passed in (
            (200, {"status": "ok"}, True),
            (200, {"status": "stale", "reason": "quote_skew"}, True),
            (200, {"status": "unavailable", "reason": "finam_unavailable"}, False),
            (200, {"status": "stale", "reason": "unknown"}, False),
            (500, {"status": "ok"}, False),
        ):
            with self.subTest(code=code, payload=payload):
                self.assertEqual(rel.checks("ng-live", "liveid", lambda url: (code, payload))[0][1], passed)

    def test_ng_live_requires_nonblank_environment_token_before_creating_version(self):
        for environment in ({}, {"FINAM_API_TOKEN": " "}):
            with self.subTest(environment=environment), patch.dict("os.environ", NG_LIVE_FUNCTION_ID="liveid"):
                cloud = Cloud()
                version = {**CURRENT, "entrypoint": "ng_live_function.handler", "environment": environment}

                def ask(url, token=None, body=None):
                    return (200, version) if "versions:byTag" in url else cloud(url, token, body)

                with self.assertRaisesRegex(rel.Failed, "set FINAM_API_TOKEN"):
                    rel.release("ng-live", self.key, "test", now=lambda: 1000, ask=ask)
                self.assertFalse(any(url.endswith("/versions") for url, _, _ in cloud.asked))

    def test_ng_live_hides_reflected_environment_value_in_create_errors(self):
        cloud = Cloud()
        value = "finam-test-value"
        version = {**CURRENT, "entrypoint": "ng_live_function.handler", "environment": {"FINAM_API_TOKEN": value}}

        def ask(url, token=None, body=None):
            if "versions:byTag" in url:
                return 200, version
            if url.endswith("/versions"):
                return 400, {"message": f"invalid value {value}"}
            return cloud(url, token, body)

        with patch.dict("os.environ", NG_LIVE_FUNCTION_ID="liveid"):
            with self.assertRaisesRegex(rel.Failed, "^new version: HTTP 400$"):
                rel.release("ng-live", self.key, "test", now=lambda: 1000, ask=ask)

    def test_no_secret_in_the_log(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.release(Cloud())
        self.assertNotIn("do-not-print", out.getvalue())
        self.assertIn("TOKEN_SECRET", out.getvalue())

    def test_files_are_the_ones_the_function_imports(self):
        # A module of the repository imported by a released file must be released with it.
        files = rel.FUNCTIONS["matrix-subscribe"][1]
        local = {path.stem for path in (ROOT / "scripts").glob("*.py")}
        for name in files:
            source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
            for module in local:
                if f"import {module}" in source:
                    self.assertIn(module + ".py", files, f"{name} imports {module}")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in files + ("release_function.py", "release-function.yml", "SITE_YC_AUTHORIZED_KEY_JSON"):
            self.assertIn(name, readme)


if __name__ == "__main__":
    unittest.main()
