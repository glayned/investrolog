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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NgCalculatorTest(unittest.TestCase):
    def test_snapshot_manual_input_and_missing_price(self):
        script = r"""
            const assert = require('node:assert/strict');
            const vm = require('node:vm');
            const elements = {};
            const element = id => elements[id] ??= {
                value: '', handlers: {}, classList: { add() {}, remove() {} },
                addEventListener(type, fn) { this.handlers[type] = fn; }
            };
            const snapshot = {
                report_date: '2026-12-18',
                cme: { symbol: 'NGF27', settle: 3.571, price_type: 'settle', dte: 10 },
                moex: { symbol: 'NGZ6', price: 3.582, price_type: 'last',
                    quote_date: '2026-12-18', quote_time: '16:20:31', last_trade_date: '2026-12-29' }
            };
            let copied;
            const context = {
                document: { readyState: 'complete', getElementById: element, querySelectorAll: () => [] },
                Date: class extends Date {
                    constructor(...args) { super(...(args.length ? args : ['2026-12-24T12:00:00Z'])); }
                    static now() { return Date.parse('2026-12-24T12:00:00Z'); }
                },
                fetch: async () => ({ ok: true, json: async () => snapshot }),
                navigator: { clipboard: { writeText: async text => { copied = text; } } },
                clearTimeout() {}, setTimeout() {}
            };
            const input = (id, value) => {
                const el = element(id);
                el.value = value;
                el.handlers.input({ target: el });
            };
            const source = require('fs').readFileSync(process.argv[1], 'utf8');
            (async () => {
                await vm.runInNewContext(source, context);
                await new Promise(setImmediate);
                assert.match(element('ngbWarning').textContent, /NGZ6 ↔ NGF27.*роллу/);
                assert.match(element('ngbMetaMoex').textContent, /Last.*18.12.2026.*16:20:31 МСК/);
                input('ngbConvMoex', '3,600');
                input('ngbCme', '3.500');
                assert.equal(element('ngbConvMoex').value, '3,600');
                assert.equal(element('ngbConvCme').value, '3.518');
                assert.equal(element('ngbMode').textContent, 'Ручной расчёт');
                await element('ngbCopy').handlers.click();
                assert.match(copied, /Ручной спред.*18.12.2026/);
                input('ngbMoex', '');
                assert.equal(element('ngbMetaSpread').textContent, 'нет данных');
                assert.equal(element('ngbConvCme').value, '');
                assert.equal(element('ngbCopy').disabled, true);
                assert.doesNotMatch(element('ngbRows').innerHTML, /3,582/);
                element('ngbReset').handlers.click();
                assert.equal(element('ngbMetaSpread').textContent, '+0,011');
                assert.equal(element('ngbConvMoex').value, '3,600');
                snapshot.moex = null;
                await vm.runInNewContext(source, context);
                await new Promise(setImmediate);
                assert.equal(element('ngbMoex').value, '');
                assert.equal(element('ngbMetaSpread').textContent, 'нет данных');
                input('ngbSpread', '0');
                assert.equal(element('ngbMode').textContent, 'Ручной расчёт');
                assert.equal(element('ngbMetaSpread').textContent, '0,000');

                snapshot.report_date = '2026-12-01';
                await vm.runInNewContext(source, context);
                await new Promise(setImmediate);
                const values = () => ['ngbCme', 'ngbMoex', 'ngbSpread'].map(id => element(id).value);
                input('ngbSpread', '0.011');
                input('ngbCme', '3.500');
                assert.deepEqual(values(), ['3.500', '3.511', '+0.011']);
                input('ngbMoex', '3.520');
                assert.deepEqual(values(), ['3.500', '3.520', '+0.020']);
                input('ngbSpread', '0.010');
                assert.deepEqual(values(), ['3.510', '3.520', '0.010']);
                element('ngbReset').handlers.click();
                input('ngbMoex', '3.511');
                input('ngbSpread', '0.011');
                assert.deepEqual(values(), ['3.500', '3.511', '0.011']);
                input('ngbMoex', '');
                assert.deepEqual(values(), ['', '', '+0.011']);
                element('ngbReset').handlers.click();
                input('ngbCme', '3.500');
                input('ngbSpread', '0.011');
                assert.deepEqual(values(), ['3.500', '3.511', '0.011']);
                input('ngbMoex', '');
                assert.deepEqual(values(), ['3.500', '', '+0.011']);
                input('ngbSpread', '0.012');
                assert.deepEqual(values(), ['3.500', '3.512', '0.012']);

                Object.assign(snapshot, {
                    schema: 1, layer: 'ng_bridge', source: 'CME Settle + MOEX ISS',
                    report_date: '2026-12-18',
                    cme: { symbol: 'NGF27', dte: 10, settle: 3.571, put_walls: [[3.5, 56673]],
                        call_walls: [[4, 30314]], gamma_flip: 3.774, em_1s: 0.472 },
                    moex: { symbol: 'NGZ6', price: 3.582, spread: 0.011 }
                });
                await vm.runInNewContext(source, context);
                await new Promise(setImmediate);
                assert.equal(element('ngbMetaCme').textContent, 'NGF27 (янв. 2027) · 3,571 · 18.12.2026');
                assert.equal(element('ngbMetaMoex').textContent, 'NGZ6 (дек. 2026) · 3,582');
                assert.equal(element('ngbMetaSpread').textContent, '+0,011');
                await element('ngbCopy').handlers.click();
                assert.doesNotMatch(copied, /не указан|Settle/);

                Object.assign(snapshot.moex, { cached: true, updated_time: '16:20:32' });
                await vm.runInNewContext(source, context);
                await new Promise(setImmediate);
                assert.equal(element('ngbMetaMoex').textContent,
                    'NGZ6 (дек. 2026) · 3,582 · обновлено в 16:20:32 МСК · устаревшая · из предыдущего снимка');
            })().catch(error => { console.error(error); process.exitCode = 1; });
        """
        result = subprocess.run(["node", "-e", script, str(ROOT / "js" / "ng-moex.js")],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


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
