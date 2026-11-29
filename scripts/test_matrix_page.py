"""Tests for the pure rules of js/matrix.js, run through node."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX_JS = (ROOT / "js" / "matrix.js").read_text(encoding="utf-8")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class EmptyCalendarDayTest(unittest.TestCase):
    def test_only_a_calendar_written_today_says_the_day_is_empty(self):
        source = "".join(re.search(pattern, MATRIX_JS, re.S).group(0) for pattern in (
            r"    const mskDate = .*?\n    const mskDay = \{.*?\n    \};\n",
            r"    function emptyDay\(events, writtenOn, now\) \{.*?\n    \}\n",
        ))
        pce = "2026-11-27T13:30:00Z"
        cases = [
            ([], "2026-11-27", "2026-11-27T12:00:00Z", "none"),
            ([], "2026-11-26", "2026-11-27T12:00:00Z", None),       # yesterday's file stays silent
            ([], None, "2026-11-27T12:00:00Z", None),               # no calendar at all
            ([pce], "2026-11-27", "2026-11-27T12:00:00Z", None),    # a release is still ahead
            ([pce], "2026-11-27", "2026-11-27T13:30:00Z", "done"),  # the last release of the day is out
            (["2026-11-26T13:30:00Z"], "2026-11-27", "2026-11-27T12:00:00Z", "none"),
            # 20:30 UTC of the 26th is still the 26th in Moscow, 21:30 UTC is already the 27th
            (["2026-11-26T20:30:00Z"], "2026-11-27", "2026-11-27T05:10:00Z", "none"),
            (["2026-11-26T21:30:00Z"], "2026-11-27", "2026-11-27T05:10:00Z", "done"),
            # after Moscow midnight the file of the past Moscow day no longer speaks for "today"
            ([], "2026-11-27", "2026-11-27T20:59:00Z", "none"),
            ([], "2026-11-27", "2026-11-27T21:00:00Z", None),
            ([pce], "2026-11-27", "2026-11-27T21:30:00Z", None),
        ]
        script = (
            "const MSK = 'Europe/Moscow';\n"
            f"{source}\n"
            "const out = JSON.parse(require('fs').readFileSync(0, 'utf8')).map(([events, day, now]) =>\n"
            "  emptyDay(events.map(at => ({ at: new Date(at) })), day, new Date(now).getTime()));\n"
            "console.log(JSON.stringify(out));\n"
        )
        done = subprocess.run(["node", "-e", script], input=json.dumps([c[:3] for c in cases]),
                              capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(done.stdout), [c[3] for c in cases])


class SiteFontsTest(unittest.TestCase):
    def test_every_face_has_a_site_file_first_and_a_google_fallback(self):
        sources = re.findall(r"src: (.*);", (ROOT / "css" / "fonts.css").read_text(encoding="utf-8"))
        self.assertTrue(sources)
        for source in sources:
            local, fallback = re.fullmatch(
                r"url\((/fonts/[\w.-]+\.woff2)\) format\('woff2'\), "
                r"url\((https://fonts\.gstatic\.com/[^)]+)\) format\('woff2'\)", source).groups()
            self.assertTrue((ROOT / local.lstrip("/")).is_file(), local)
            family = re.match(r"/fonts/(.+?)-\d", local).group(1)
            self.assertTrue((ROOT / "fonts" / f"{family}-OFL.txt").is_file(), family)

    def test_pages_take_fonts_from_the_site(self):
        # next/ holds only redirects from the old addresses
        pages = [p for p in ROOT.rglob("*.html") if ".git" not in p.parts and p.relative_to(ROOT).parts[0] != "next"]
        self.assertTrue(pages)
        for page in pages:
            html = page.read_text(encoding="utf-8")
            self.assertIn('href="/css/fonts.css', html, page)
            self.assertNotIn("fonts.googleapis.com", html, page)


if __name__ == "__main__":
    unittest.main()
