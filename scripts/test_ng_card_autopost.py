import datetime as dt
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import call, patch

import ng_card_autopost as card


class NgCardAutopostTest(unittest.TestCase):
    snapshot = {"report_date": "2026-12-18", "cme": {"symbol": "NGF27"}, "moex": {"symbol": "NGZ6", "price": 3.512}}
    day = dt.date(2026, 12, 18)
    fresh = dt.datetime(2026, 12, 21, 5, tzinfo=dt.timezone.utc)

    def test_only_fresh_newer_reports_are_posted(self):
        self.assertTrue(card.should_post(self.day, {}, self.fresh))
        self.assertTrue(card.should_post(self.day, {"report_date": "2026-12-17"}, self.fresh))
        self.assertFalse(card.should_post(self.day, {"report_date": "2026-12-18"}, self.fresh))
        self.assertFalse(card.should_post(self.day, {"report_date": "2026-12-19"}, self.fresh))
        self.assertFalse(card.should_post(dt.date(2026, 12, 22), {}, self.fresh))
        limit = dt.datetime(2026, 12, 24, 23, 59, 59, tzinfo=dt.timezone.utc)
        self.assertTrue(card.is_fresh(self.day, limit))
        self.assertFalse(card.is_fresh(self.day, limit + dt.timedelta(milliseconds=1)))
        self.assertFalse(card.should_post(self.day, {}, self.fresh + dt.timedelta(days=1)))
        self.assertTrue(card.should_post(self.day, {}, self.fresh - dt.timedelta(days=1)))
        self.assertFalse(card.should_post(self.day, {}, dt.datetime(2026, 12, 21, 22, tzinfo=dt.timezone.utc)))
        self.assertTrue(card.should_post(dt.date(2026, 12, 21), {}, self.fresh + dt.timedelta(days=1)))

    def test_invalid_moex_snapshot_is_not_rendered_or_posted(self):
        for moex, reason in (
            (None, "missing or invalid"),
            ({"symbol": "NGF7", "price": 3.5}, "incompatible"),
            ({**self.snapshot["moex"], "cached": True}, "stale"),
            ({**self.snapshot["moex"], "quote_date": "2026-12-17"}, "stale"),
        ):
            for mode in ("post", "check", "render"):
                with self.subTest(moex=moex, mode=mode), \
                        patch.object(card, "SNAPSHOT") as path, patch.object(card, "check_bot"), \
                        patch.object(card, "render") as render, patch.object(card, "telegram") as telegram, \
                        patch("sys.argv", ["ng_card_autopost.py", mode]), \
                        patch.dict(card.os.environ, {card.TOKEN_NAME: "test-token"}):
                    path.read_bytes.return_value = json.dumps({**self.snapshot, "moex": moex}).encode()
                    if mode == "post":
                        with patch("builtins.print") as notice:
                            card.main()
                        self.assertIn(reason, notice.call_args.args[0])
                        self.assertTrue(notice.call_args.args[0].startswith("::notice::"))
                    else:
                        with self.assertRaisesRegex(RuntimeError, reason):
                            card.main()
                    render.assert_not_called()
                    telegram.assert_not_called()

    def test_caption_uses_report_date_and_pair(self):
        self.assertEqual(card.caption(self.snapshot), (
            "NG ↔ MOEX · уровни на 18.12.2026\n"
            "NGF27 ↔ NGZ6\n"
            "Калькулятор: https://investrolog.pro/ng-moex/"
            "?utm_source=telegram&utm_medium=channel&utm_campaign=ng_card"
        ))

    def test_check_requires_publish_permission_and_does_not_send(self):
        bot = {"id": 123, "username": "test_bot"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ng_bridge.json"
            path.write_text(json.dumps(self.snapshot), encoding="utf-8")
            with patch.object(card, "SNAPSHOT", path), patch.object(card, "is_fresh", return_value=True), \
                    patch("sys.argv", ["ng_card_autopost.py", "check"]), \
                    patch.dict(card.os.environ, {card.TOKEN_NAME: "test-token"}), \
                    patch.object(card, "render") as render, patch.object(card, "telegram") as telegram:
                telegram.side_effect = [bot, {"status": "administrator", "can_post_messages": True}]
                card.main()
                self.assertEqual(telegram.call_args_list, [
                    call("test-token", "getMe"),
                    call("test-token", "getChatMember", {"chat_id": "@investrolog", "user_id": 123}),
                ])
                render.assert_called_once_with(self.snapshot, Path("ng-card.png"))
        with patch.object(card, "telegram", side_effect=[bot, {"status": "administrator"}]):
            with self.assertRaisesRegex(RuntimeError, "Post messages"):
                card.check_bot("test-token")

    def test_manual_check_requires_secret(self):
        with patch("sys.argv", ["ng_card_autopost.py", "check"]), patch.dict(card.os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "NG_CARD_BOT_TOKEN"):
                card.main()

    def test_rejected_send_restores_state_but_ambiguous_send_stays_pending(self):
        state = {"report_date": "2026-12-17", "message_id": 12}
        cases = (
            ("HTTP 403", urllib.error.HTTPError("", 403, "", {}, None), None, True),
            ("ok false", None, b'{"ok": false}', True),
            ("HTTP 503", urllib.error.HTTPError("", 503, "", {}, None), None, False),
            ("timeout", TimeoutError(), None, False),
            ("invalid response", None, b'{}', False),
        )
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "ng_bridge.json"
            snapshot.write_text(json.dumps(self.snapshot), encoding="utf-8")
            photo = Path(directory) / "card.png"
            photo.write_bytes(b"png")
            for name, error, body, rejected in cases:
                with self.subTest(name=name), patch.object(card, "SNAPSHOT", snapshot), \
                        patch.object(card, "should_post", return_value=True), patch.object(card, "check_bot"), \
                        patch.object(card, "render"), patch.object(card, "read_state", return_value=state), \
                        patch.object(card, "save_state") as save, patch.object(card.subprocess, "run"), \
                        patch.object(card.subprocess, "check_output", return_value=""), \
                        patch("sys.argv", ["ng_card_autopost.py", "post", "--output", str(photo)]), \
                        patch.dict(card.os.environ, {card.TOKEN_NAME: "test-token"}), \
                        patch.object(card.urllib.request, "urlopen", side_effect=error,
                                     return_value=io.BytesIO(body or b"")):
                    with self.assertRaises(RuntimeError) as raised:
                        card.main()
                    self.assertEqual(isinstance(raised.exception, card.TelegramRejected), rejected)
                    writes = [call({**state, "pending_report_date": self.day.isoformat()})]
                    if rejected:
                        writes.append(call(state))
                    self.assertEqual(save.call_args_list, writes)

    def test_post_skips_when_snapshot_changes_during_pending_write(self):
        state = {"report_date": "2026-12-17", "message_id": 12}
        with tempfile.TemporaryDirectory() as directory:
            snapshot = Path(directory) / "ng_bridge.json"
            snapshot.write_text(json.dumps(self.snapshot), encoding="utf-8")

            def save_state(value):
                if "pending_report_date" in value:
                    revised = {**self.snapshot, "moex": {**self.snapshot["moex"], "price": 3.582}}
                    snapshot.write_text(json.dumps(revised), encoding="utf-8")

            with patch.object(card, "SNAPSHOT", snapshot), patch.object(card, "should_post", return_value=True), \
                    patch.object(card, "check_bot"), patch.object(card, "render") as render, \
                    patch.object(card, "read_state", return_value=state), \
                    patch.object(card, "save_state", side_effect=save_state) as save, \
                    patch.object(card.subprocess, "run"), patch.object(card.subprocess, "check_output", return_value=""), \
                    patch("sys.argv", ["ng_card_autopost.py", "post"]), \
                    patch.dict(card.os.environ, {card.TOKEN_NAME: "test-token"}), patch.object(card, "telegram") as telegram:
                card.main()
                render.assert_called_once_with(self.snapshot, Path("ng-card.png"))
                telegram.assert_not_called()
                self.assertEqual(save.call_args_list, [
                    call({**state, "pending_report_date": self.day.isoformat()}), call(state),
                ])


if __name__ == "__main__":
    unittest.main()
