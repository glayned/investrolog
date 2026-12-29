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
class MatrixAvailabilityTest(unittest.TestCase):
    def test_failed_layers_and_comparable_signals(self):
        functions = ("text", "scale", "layerPath", "httpsUrl", "normalizeCell", "normalizeSnapshot",
                     "normalizeEvents", "normalizeRegime", "expired", "applyLayer", "consensus",
                     "scoreText", "applyPrevious", "loadSnapshot")
        source = "\n".join(re.search(
            rf"    (?:async )?function {name}\([^\n]*\) \{{(?:[^\n]+|.*?\n    \}})", MATRIX_JS, re.S
        ).group(0) for name in functions)
        script = r"""
            const assert = require('node:assert/strict');
            const LANG = 'en', MIN_ALIGNED = 4, HORIZONS = { days: 'Days' }, SNAPSHOT_URL = 'snapshot';
            const layers = ['a', 'b'].map(id => ({
                id, label: id, source: `/next/layers/${id}.json`, horizon: 'days', votes: true
            }));
            const files = { snapshot: { schema: 1, layers, instruments: [{ id: 'NG', name: 'Gas' }] } };
            async function fetchJson(url) {
                if (!files[url]) throw Error('offline');
                return files[url];
            }
        """ + source + r"""
            (async () => {
                await assert.rejects(loadSnapshot(), /No voting data/);
                const layer = { schema: 1, layer: 'a', report_date: '2026-01-01',
                    cells: { NG: { signal: 0, metric: 'bears 58%' } } };
                files[layers[0].source] = layer;
                files[layers[1].source] = { ...layer, layer: 'b', valid_until: '2001-01-01' };
                const partial = await loadSnapshot();
                assert.deepEqual(partial.missing, ['b']);
                assert.equal(scoreText(partial.instruments[0].consensus), '0/1');
                applyPrevious(partial, { markets: { NG: {
                    cells: { a: { signal: 1 }, b: { signal: 1 } },
                    consensus: { aligned: true, dir: 'bull' }
                } } });
                const gas = partial.instruments[0];
                assert.equal(gas.cells.a.was.state, 'bull');
                assert.equal(gas.cells.b.was, undefined);
                assert.equal(gas.alignedBefore, undefined);
                files[layers[1].source] = { ...layer, layer: 'b' };
                const data = await loadSnapshot();
                assert.equal(data.partial, false);
                assert.equal(scoreText(data.instruments[0].consensus), '0/2');
                applyPrevious(data, { markets: { NG: { cells: {} } } });
                assert.equal(data.previous, undefined);
                applyPrevious(data, { markets: { NG: { cells: {
                    a: { signal: 0, metric: 'bulls 67%' }, b: { signal: -1 }
                } } } });
                const { a, b } = data.instruments[0].cells;
                assert.equal(a.was, undefined);
                assert.equal(a.previousMetric.metric, 'bulls 67%');
                assert.equal(b.was.state, 'bear');

                const context = { ...layers[0], id: 'context', label: 'Context', votes: false, source: '/next/layers/context.json' };
                layers.push(context);
                let release;
                files[context.source] = new Promise(resolve => { release = resolve; });
                let early;
                const pending = loadSnapshot(snapshot => {
                    early = scoreText(snapshot.instruments[0].consensus);
                    assert.equal(snapshot.partial, false);
                });
                await new Promise(resolve => setImmediate(resolve));
                assert.equal(early, '0/2');
                release(null);
                assert.deepEqual((await pending).missing, ['Context']);
            })().catch(err => { console.error(err); process.exitCode = 1; });
        """
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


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
class McpDemoTest(unittest.TestCase):
    def test_natty_snapshot_rows_and_conversion_guards(self):
        script = r"""
            const assert = require('node:assert/strict');
            const vm = require('node:vm');
            const source = require('fs').readFileSync(process.argv[1], 'utf8');
            const snapshot = {
                report_date: '2026-12-18',
                cme: { symbol: 'NGF27', settle: 3.571, price_type: 'settle', call_walls: [[4, 30]],
                    put_walls: [[3.5, 56]], gamma_flip: 3.774, max_pain: 3.75, em_1s: 0.472 },
                moex: { symbol: 'NGZ6', price: 3.512, quote_date: '2026-12-21',
                    minstep: 0.001, stepprice: 8.34458, settle_source: 'settle_candle', settle_symbol: 'NGZ6',
                    settle_close: 3.578, settle_close_time: '2026-12-18T22:30:00+03:00',
                    settle_time: '2026-12-18T22:30:00+03:00' }
            };
            const node = () => ({
                children: [], attrs: {}, dataset: {}, textContent: '',
                setAttribute(k, v) { this.attrs[k] = v; },
                append(v) { this.children.push(v); },
                replaceChildren(...v) { this.children = v; },
                addEventListener(_, handler) { this.click = handler; },
                text() { return [this.textContent, ...this.children.map(c => c.text())].filter(Boolean).join(' '); }
            });
            async function render(snapshot, lang = 'en', calendar = null) {
                const body = node(), bar = node(), link = node(), button = node(), other = node();
                button.dataset.mcpQ = 'natty';
                other.dataset.mcpQ = 'calendar';
                const root = {
                    querySelector: key => ({ '[data-mcp-out]': body, '[data-mcp-tools]': bar,
                        '[data-mcp-natty-link]': link })[key],
                    querySelectorAll: () => [button, other]
                };
                vm.runInNewContext(source, {
                    document: { getElementById: () => root, createElement: node, documentElement: { lang } },
                    window: {}, fetch: async path => ({ ok: true,
                        json: async () => path.endsWith('/calendar.json') ? calendar : snapshot }),
                    Date: class extends Date { static now() { return Date.parse('2026-12-21T19:00:00Z'); } }
                });
                button.click();
                await new Promise(setImmediate);
                assert.match(bar.text(), /ng_moex\(\)/);
                assert.equal(button.attrs['aria-pressed'], 'true');
                assert.equal(other.attrs['aria-pressed'], 'false');
                assert.equal(link.hidden, false);
                const result = body.text();
                other.click();
                assert.equal(link.hidden, true);
                if (calendar) {
                    await new Promise(setImmediate);
                    return body.text();
                }
                return result;
            }
            (async () => {
                const events = ['API', 'EIA', 'COT', 'CPI', 'NFP', 'PCE', 'FOMC'].map((title, i) => ({
                    title, asset: { ru: 'Золото, серебро, USD', en: 'Gold, silver, USD' },
                    at: '2026-12-22T1' + i + ':00:00Z'
                }));
                const calendar = await render(snapshot, 'ru', { events: events.reverse() });
                assert.match(calendar, /API.*NFP.*PCE.*FOMC · Золото, серебро, USD/);
                const en = await render(snapshot);
                assert.match(en, /NGF27 ↔ NGZ6/);
                assert.match(en, /−0\.059 pts/);
                assert.match(en, /Call wall 3\.941 · Δ \+0\.429 pts · 3579\.82 ₽\/contract/);
                assert.match(en, /Put wall 3\.441 · Δ −0\.071 pts · 592\.47 ₽\/contract/);
                assert.match(en, /Gamma flip 3\.715 Max Pain 3\.691 \+1σ 3\.984 −1σ 3\.040/);
                assert.match(en, /Settle basis \+0\.007 pts · 22:30 MSK/);
                const ru = await render(snapshot, 'ru');
                assert.match(ru, /18\.12\.2026/);
                assert.match(ru, /\+0,007 п\. · 22:30 МСК/);
                for (const [patch, reason] of [
                    [{ price: null }, /MOEX price unavailable/],
                    [{ quote_date: '2026-12-17' }, /MOEX quote is stale/],
                    [{ symbol: 'NGF7' }, /contract months do not match/]
                ]) {
                    const text = await render({ ...snapshot, moex: { ...snapshot.moex, ...patch } });
                    assert.match(text, reason);
                    assert.doesNotMatch(text, /Call wall|Conversion spread/);
                }
                const old = await render({ ...snapshot, cme: { ...snapshot.cme, max_pain: null },
                    moex: { ...snapshot.moex, settle_close_time: '2026-12-18T22:28:00+03:00' } });
                assert.doesNotMatch(old, /Max Pain/);
                assert.match(old, /22:28 MSK · earlier candle/);
            })().catch(err => { console.error(err); process.exitCode = 1; });
        """
        done = subprocess.run(["node", "-e", script, str(ROOT / "js" / "mcp-demo.js")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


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
                assert.equal(element('ngbSpreadHint').textContent, 'Уровень MOEX = уровень CME + спред.');
                input('ngbConvMoex', '3,600');
                input('ngbCme', '3.500');
                assert.equal(element('ngbConvMoex').value, '3,600');
                assert.equal(element('ngbConvCme').value, '3.518');
                assert.equal(element('ngbMode').textContent, 'Ручной расчёт');
                await element('ngbCopy').handlers.click();
                assert.match(copied, /Ручной спред.*18.12.2026/);
                assert.match(copied, /спред \+0,082/);
                assert.match(copied, /^CME NGF27: 3,500$/m);
                assert.match(copied, /^MOEX NGZ6: 3,582$/m);
                assert.match(copied, /^• Цена сейчас \(база расчёта\): CME 3,500 → MOEX 3,582$/m);
                assert.doesNotMatch(copied, /3,571/);
                input('ngbMoex', '');
                assert.equal(element('ngbMetaSpread').textContent, 'нет данных');
                assert.equal(element('ngbSpreadHint').textContent, 'Нет спреда: введите обе цены или задайте спред вручную.');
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


    def test_live_sync_is_atomic_and_never_replaces_prices_on_failure(self):
        script = r"""
            const assert = require('node:assert/strict');
            const vm = require('node:vm');
            const fs = require('node:fs');
            const source = fs.readFileSync(process.argv[1], 'utf8');
            const html = fs.readFileSync(process.argv[2], 'utf8');
            assert.match(html, /id="ngbSyncRow" hidden/);
            const liveUrl = html.match(/id="ngbSyncRow" hidden data-live-url="([^"]+)"/)?.[1];
            assert.equal(liveUrl, 'https://functions.yandexcloud.net/d4epcj1vas6u3e33etqj');
            const elements = {};
            const element = id => elements[id] ??= {
                value: '', hidden: id === 'ngbSyncRow', disabled: id === 'ngbSync', handlers: {}, dataset: {},
                addEventListener(type, fn) { this.handlers[type] = fn; }
            };
            let now = Date.parse('2026-12-21T15:07:10Z');
            let calls = 0;
            let timer, pending;
            const cards = [];
            const nudge = { dataset: { delta: '0.001' }, addEventListener(type, fn) { this[type] = fn; } };
            const timers = new Map();
            const quote = (symbol, last, quote_time, age_s) => ({ symbol, last, quote_time, age_s });
            const pair = {
                status: 'ok', spread: 0.01,
                cme: quote('NGF27', 3.492, '2026-12-21T15:07:07.000Z', 3),
                moex: quote('NGZ6', 3.502, '2026-12-21T15:07:09.000Z', 1)
            };
            const snapshot = {
                report_date: '2026-12-18',
                cme: { symbol: 'NGF27', settle: 3.571, dte: 10, em_1s: 0.472,
                    gamma_flip: 3.774, put_walls: [[3.5, 500], [3.48, 400]] },
                moex: { symbol: 'NGZ6', price: 3.582 }
            };
            const ctx = {
                document: { readyState: 'complete', getElementById: element,
                    querySelectorAll: selector => selector === '.ngb-nudge' ? [nudge] : [] },
                Date: class extends Date { static now() { return now; } },
                AbortController, AbortSignal: { timeout: undefined },
                NgMoexCard: { save: async (format, data) => cards.push({ format, data }) },
                fetch: async (url, options) => {
                    if (url === '/next/layers/ng_bridge.json') return { ok: true, json: async () => snapshot };
                    assert.equal(url, liveUrl);
                    calls++;
                    return new Promise((resolve, reject) => {
                        options.signal.addEventListener('abort', () => reject(new Error('aborted')));
                        pending = (body, status = 200) => resolve({ ok: status === 200, status, json: async () => body });
                    });
                },
                setTimeout(fn, delay) {
                    if (delay !== 35000) timer = fn;
                    timers.set(fn, delay);
                    return fn;
                },
                clearTimeout(id) { timers.delete(id); }
            };
            const button = () => element('ngbSync');
            const status = () => element('ngbSyncStatus').textContent;
            const prices = () => ['ngbCme', 'ngbMoex', 'ngbSpread'].map(id => element(id).value);
            const basis = () => ['ngbBasisSnapshot', 'ngbBasisNow', 'ngbBasisDelta'].map(id => element(id).textContent);
            const noLiveBasis = () => {
                assert.deepEqual(basis(), ['+0,011', '—', '—']);
                assert.equal(element('ngbBasisTime').hidden, true);
                assert.match(element('ngbBasisStatus').textContent, /Нажмите «Синхронизировать»/);
            };
            const input = (id, value) => {
                const target = element(id);
                target.value = value;
                target.handlers.input({ target });
            };
            const tick = async () => { now += 10000; if (timer) timer(); };
            (async () => {
                await vm.runInNewContext(source, ctx);
                vm.runInNewContext('Array.prototype.findLast = undefined', ctx);
                assert.equal(element('ngbSyncRow').hidden, true);
                assert.equal(button().handlers.click, undefined);
                element('ngbSyncRow').dataset = { liveUrl };
                await vm.runInNewContext(source, ctx);
                await new Promise(setImmediate);
                assert.equal(element('ngbSyncRow').hidden, false);
                assert.equal(button().disabled, false);
                assert.equal(element('ngbBasis').hidden, false);
                assert.equal(element('ngbBasisDate').textContent, 'Settle CME: 18.12.2026');
                assert.equal(element('ngbBasisReferenceLabel').textContent, 'Базис по снимку');
                assert.match(element('ngbBasisNote').textContent, /без отметки времени/);
                noLiveBasis();
                const save = async format => {
                    element('ngbCardFormat').value = format;
                    await element('ngbSaveCard').handlers.click();
                    return cards[cards.length - 1].data;
                };
                const snapshotCard = await save('portrait');
                assert.equal(snapshotCard.date, '18.12.2026');
                assert.equal(snapshotCard.price, '3,582');
                assert.equal(snapshotCard.spread, '+0,011');
                assert.match(snapshotCard.stamp, /по снимку/);
                assert.equal(snapshotCard.rows.some(row => row.name === 'Max Pain'), false);
                assert.equal(snapshotCard.rows.find(row => row.current).cmePrice, '3,571');
                assert.equal(snapshotCard.rows.find(row => row.current).delta, '—');
                assert.equal(snapshotCard.rows.find(row => row.name === 'Gamma flip').delta, '+0,203');
                assert.equal(snapshotCard.rows.find(row => row.name === 'Put wall #1').delta, '−0,071');
                input('ngbCme', '3.500');
                assert.match(element('ngbNearest').innerHTML, /Put wall #1: <strong>Цена на стене/);
                const onWallCard = await save('portrait');
                assert.equal(onWallCard.walls[0].value, 'Цена на стене');
                assert.equal(onWallCard.walls[0].onWall, true);
                input('ngbMoex', '3.510');
                input('ngbSpread', '+4.000');
                assert.equal(element('ngbCme').value, '');
                assert.equal(element('ngbSaveCard').disabled, true);
                input('ngbMoex', '5.000');
                assert.deepEqual(prices(), ['1.000', '5.000', '+4.000']);
                assert.equal(element('ngbSaveCard').disabled, false);
                element('ngbReset').handlers.click();
                nudge.click();
                noLiveBasis();
                const derivedCard = await save('portrait');
                assert.equal(derivedCard.priceLabel, 'MOEX · расчёт');
                assert.equal(derivedCard.stamp, 'Расчёт: спред изменён вручную');
                assert.equal(derivedCard.price, '3,583');
                assert.equal(derivedCard.rows.find(row => row.name === 'Цена сейчас').price, '3,583');
                assert.match(element('ngbRows').innerHTML, /Цена сейчас[^]*3,583/);
                element('ngbReset').handlers.click();
                const rows = () => element('ngbRows').innerHTML;
                const distances = () => element('ngbNearest').innerHTML;
                assert.match(rows(), /Цена сейчас<\/span><span class="ngb-tag">База расчёта/);
                assert.equal(element('ngbThCme').textContent, 'NGF27');
                assert.equal(element('ngbThMoex').textContent, 'NGZ6');
                assert.match(html, />Δ цены<\/th>/);
                assert.doesNotMatch(html, /ngbLevelsSource/);
                assert.match(rows(), /Gamma flip<\/span><\/div>/);
                assert.match(rows(), /\+1σ<\/span><span class="ngb-tag">10 DTE<\/span><\/div>/);
                assert.match(rows(), /−1σ<\/span><span class="ngb-tag">10 DTE<\/span><\/div>/);
                assert.doesNotMatch(rows(), /Max Pain/);
                snapshot.cme.max_pain = 3.55;
                assert.match(rows(), /Цена сейчас[^]*3,582[^]*Put wall #1/);
                assert.equal((rows().match(/База расчёта/g) || []).length, 1);
                assert.match(distances(), /Выше: <strong>—/);
                assert.match(distances(), /Ниже: <strong>0,071 п\./);
                assert.doesNotMatch(distances(), /₽/);
                Object.assign(snapshot.moex, { minstep: 0.001, stepprice: 8.34458 });
                const before = prices();
                const load = button().handlers.click();
                assert.equal(button().textContent, 'Синхронизация…');
                assert.equal(button().disabled, true);
                assert.deepEqual(prices(), before);
                assert.ok([...timers.values()].includes(35000));
                pending(pair);
                await load;
                assert.ok(![...timers.values()].includes(35000));
                assert.deepEqual(prices(), ['3.492', '3.502', '+0.010']);
                assert.equal(status(), 'Проверено 18:07:10');
                assert.deepEqual(basis(), ['+0,011', '+0,010', '−0,001']);
                assert.equal(element('ngbBasisTime').textContent, '21.12 · 18:07:09 МСК');
                assert.match(element('ngbBasisStatus').textContent, /меньше, чем в снимке/);
                assert.equal(element('ngbMode').textContent, 'Последние сделки · 18:07:09 МСК');
                assert.equal(element('ngbCmeLiveTime').textContent, '18:07:07 МСК · 3 с при загрузке');
                assert.equal(element('ngbMoexLiveTime').textContent, '18:07:09 МСК · 1 с при загрузке');
                assert.equal(element('ngbMetaDate').textContent, '18.12.2026');
                assert.match(element('ngbRows').innerHTML, /3,510/);
                assert.match(rows(), /3,510<\/td>\s*<td class="num ngb-dist">\+0,2%/);
                assert.match(rows(), /ngb-row-max-pain[^]*Max Pain<\/span><\/div>[^]*?3,550<\/td>\s*<td class="num ngb-moex-val">3,560<\/td>/);
                assert.ok(rows().indexOf('Gamma flip') < rows().indexOf('Max Pain'));
                assert.ok(rows().indexOf('Max Pain') < rows().indexOf('Put wall #1'));
                assert.match(rows(), /ngb-row-nearest[^]*Put wall #1[^]*Цена сейчас[^]*3,502[^]*Put wall #2/);
                assert.match(distances(), /Выше: <strong>8 тиков · 66,76 ₽\/контр\./);
                assert.match(distances(), /Ниже: <strong>12 тиков · 100,13 ₽\/контр\./);
                const liveCard = await save('landscape');
                assert.equal(cards[cards.length - 1].format, 'landscape');
                assert.match(liveCard.stamp, /21\.12\.2026 · 18:07:09 МСК/);
                assert.equal(liveCard.rows.find(row => row.current).price, '3,502');
                assert.equal(liveCard.rows.find(row => row.name === 'Max Pain').price, '3,560');
                assert.equal(liveCard.rows.find(row => row.name === 'Max Pain').cmePrice, '3,550');
                assert.equal(liveCard.rows.find(row => row.name === 'Max Pain').delta, '+0,058');
                assert.equal(liveCard.rows.find(row => row.current).delta, '—');
                assert.deepEqual(Array.from(liveCard.rows.filter(row => row.nearest), row => row.name),
                    ['Put wall #1', 'Put wall #2']);
                assert.equal(liveCard.walls[0].value, '8 тиков · 66,76 ₽/контр.');
                await button().handlers.click();
                assert.equal(calls, 1);
                const resync = async (response, httpStatus) => {
                    await tick();
                    const request = button().handlers.click();
                    pending(response, httpStatus);
                    await request;
                };
                await resync(pair);
                assert.equal(status(), 'Проверено 18:07:20 · цены не изменились');
                assert.equal(element('ngbSyncStatus').dataset.state, 'ok');
                assert.deepEqual(basis(), ['+0,011', '+0,010', '−0,001']);
                await resync({
                    status: 'stale', reason: 'quote_age',
                    cme: { ...pair.cme, quote_time: '2026-12-21T15:05:51Z', age_s: 78.3 },
                    moex: { ...pair.moex, quote_time: '2026-12-21T15:06:07Z', age_s: 62.5 }
                });
                assert.equal(status(), 'MOEX: устарела, последняя сделка в 18:06 МСК · NYMEX: устарела, последняя сделка в 18:05 МСК · Расчёт не изменён');
                assert.equal(element('ngbSyncStatus').dataset.state, 'warning');
                noLiveBasis();
                assert.deepEqual(prices(), ['3.492', '3.502', '+0.010']);
                await resync(pair);
                await resync(null, 429);
                assert.equal(status(), 'Котировки недоступны');
                noLiveBasis();
                assert.deepEqual(prices(), ['3.492', '3.502', '+0.010']);
                await resync(pair);
                await resync({ ...pair, moex: { ...pair.moex, symbol: 'NGF7' } });
                noLiveBasis();
                await resync({ ...pair, spread: -0.002, moex: { ...pair.moex, last: 3.490 } });
                assert.deepEqual(basis(), ['+0,011', '−0,002', '−0,013']);
                assert.equal(element('ngbBasisStatus').textContent, 'MOEX дешевле CME.');
                await resync(pair);
                input('ngbCme', '3.550');
                noLiveBasis();
                const manual = prices();
                input('ngbMoex', '3.565');
                assert.match(rows(), /Цена сейчас[^]*3,565/);
                const manualCard = await save('portrait');
                assert.match(manualCard.stamp, /ручной ввод/);
                assert.equal(manualCard.price, '3,565');
                assert.equal(manualCard.spread, '+0,015');
                assert.equal(manualCard.rows.find(row => row.name === 'Put wall #1').price, '3,515');
                assert.equal(manualCard.rows.find(row => row.name === 'Put wall #1').delta, '−0,050');
                input('ngbMoex', manual[1]);
                for (const [response, message] of [
                    [{ status: 'stale' }, 'MOEX: нет свежей котировки, время сделки неизвестно · NYMEX: нет свежей котировки, время сделки неизвестно · Расчёт не изменён'],
                    [{ ...pair, status: 'stale', reason: 'quote_age', moex: { ...pair.moex, age_s: 1057, quote_time: '2026-12-21T20:49:57Z' } },
                        'MOEX: устарела, последняя сделка в 23:49 МСК · NYMEX: свежая цена 3,492 · Расчёт не изменён'],
                    [{ ...pair, status: 'stale', reason: 'quote_age', cme: { ...pair.cme, age_s: 61 } },
                        'NYMEX: устарела, последняя сделка в 18:07 МСК · MOEX: свежая цена 3,502 · Расчёт не изменён'],
                    [{ ...pair, status: 'stale', reason: 'quote_age', moex: { ...pair.moex, age_s: 61, quote_time: null } },
                        'MOEX: нет свежей котировки, время сделки неизвестно · NYMEX: свежая цена 3,492 · Расчёт не изменён'],
                    [{ status: 'stale', reason: 'quote_skew' }, 'Котировки бирж разошлись по времени'],
                    [{ status: 'unavailable' }, 'Котировки недоступны'],
                    [{ ...pair, moex: { ...pair.moex, symbol: 'NGF7' } }, 'Пара не совпала']
                ]) {
                    await tick();
                    const sync = button().handlers.click();
                    pending(response);
                    await sync;
                    assert.deepEqual(prices(), manual);
                    assert.equal(element('ngbMode').textContent, 'Ручной расчёт');
                    assert.equal(status(), message);
                    assert.equal(element('ngbSyncStatus').dataset.state, 'warning');
                }
                await tick();
                const sync = button().handlers.click();
                element('ngbReset').handlers.click();
                pending(pair);
                await sync;
                assert.deepEqual(prices(), before);
                assert.match(rows(), /Цена сейчас[^]*3,582/);
                assert.equal(element('ngbMode').textContent, 'Расчёт по снимку');
                assert.equal(element('ngbCmeLiveTime').hidden, true);
                await tick();
                const timedOut = button().handlers.click();
                const [abort] = [...timers].find(([, delay]) => delay === 35000);
                abort();
                await timedOut;
                assert.equal(status(), 'Котировки недоступны');
                assert.deepEqual(prices(), before);
                snapshot.cme.price_type = 'settle';
                Object.assign(snapshot.moex, {
                    settle_source: 'settle_candle', settle_symbol: 'NGZ6', settle_close: 3.578,
                    settle_close_time: '2026-12-18T22:30:00+03:00', settle_time: '2026-12-18T22:30:00+03:00'
                });
                element('ngbReset').handlers.click();
                assert.deepEqual(prices(), ['3.571', '3.582', '+0.011']);
                assert.match(rows(), /Цена сейчас[^]*3,582/);
                assert.deepEqual(basis(), ['+0,007', '—', '—']);
                assert.equal(element('ngbBasisReferenceLabel').textContent, 'Базис на Settle');
                assert.equal(element('ngbBasisDate').textContent, 'Settle CME + MOEX 22:30 МСК, 18.12.2026');
                assert.equal(element('ngbBasisNote').hidden, true);
                snapshot.moex.settle_close_time = '2026-12-18T22:28:00+03:00';
                element('ngbReset').handlers.click();
                assert.equal(element('ngbBasisReferenceLabel').textContent, 'Базис по снимку');
                assert.match(element('ngbBasisDate').textContent, /MOEX 22:28 МСК/);
                assert.match(element('ngbBasisNote').textContent, /предыдущей свечи/);
                delete snapshot.moex.settle_source;
                Object.assign(snapshot.moex, { price_source: 'last', quote_time: '07:01:00' });
                element('ngbReset').handlers.click();
                assert.equal(element('ngbBasisReferenceLabel').textContent, 'Базис по снимку');
                assert.equal(element('ngbBasisNote').textContent, 'Базис на момент Settle CME не подтверждён.');
                Object.assign(snapshot.moex, { cached: true, symbol: 'NGF7' });
                element('ngbReset').handlers.click();
                const cachedCard = await save('portrait');
                assert.equal(cachedCard.priceLabel, 'MOEX · устаревшая');
                assert.equal(cachedCard.pairWarning, true);
                input('ngbMoex', '3.600');
                assert.equal((await save('portrait')).priceLabel, 'MOEX · вручную');
                Object.assign(snapshot.moex, { cached: false, symbol: 'NGZ6' });
                snapshot.report_date = '2026-12-01';
                await vm.runInNewContext(source, ctx);
                await new Promise(setImmediate);
                input('ngbCme', '3.550');
                input('ngbMoex', '3.565');
                assert.deepEqual(prices(), ['3.550', '3.565', '+0.015']);
                assert.match(rows(), /Свежий снимок опционных уровней недоступен/);
                assert.equal(element('ngbBasis').hidden, true);
                assert.equal(element('ngbSaveCard').disabled, true);
                assert.equal(element('ngbCardFormat').disabled, true);
                const exported = cards.length;
                await element('ngbSaveCard').handlers.click();
                assert.equal(cards.length, exported);
                snapshot.report_date = '2026-12-18';
                delete snapshot.moex.price;
                await vm.runInNewContext(source, ctx);
                await new Promise(setImmediate);
                assert.equal(element('ngbBasis').hidden, true);
            })().catch(error => { console.error(error); process.exitCode = 1; });
        """
        result = subprocess.run(["node", "-e", script, str(ROOT / "js" / "ng-moex.js"),
                                 str(ROOT / "ng-moex" / "index.html")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


    def test_card_brand_and_wall_spacing_in_both_formats(self):
        script = r"""
            const assert = require('node:assert/strict');
            const fs = require('node:fs');
            const vm = require('node:vm');
            const drawn = new Map();
            const columns = new Map();
            const ctx = {
                fillText(text, x, y) { drawn.set(text, y); columns.set(text, [x, this.textAlign]); },
                fillRect() {},
                measureText() { return { width: 0 }; }
            };
            const canvas = { getContext: () => ctx, toBlob: done => done({}) };
            const anchor = { click() {}, remove() {} };
            const env = {
                document: { createElement: tag => tag === 'canvas' ? canvas : anchor,
                    body: { appendChild() {} } },
                window: { matchMedia: () => ({ matches: false }) },
                URL: { createObjectURL: () => 'blob:test' },
                setTimeout() {}
            };
            const card = vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8') + '; NgMoexCard', env);
            (async () => {
                for (const format of ['portrait', 'landscape']) {
                    drawn.clear();
                    columns.clear();
                    await card.save(format, { cme: 'NGF27', moex: 'NGZ6', priceLabel: 'MOEX · устаревшая',
                        pairWarning: true,
                        rows: [{ name: 'Gamma flip', cmePrice: '3,774', delta: '+0,203', price: '3,715' }], walls: [
                        { name: 'Call wall #1', value: '0,429 п.' },
                        { name: 'Put wall #1', value: '0,071 п.' }
                    ] });
                    assert.ok(drawn.has('@InvestroLog'));
                    assert.ok(drawn.has('MOEX · УСТАРЕВШАЯ'));
                    assert.ok(drawn.has('Разные сроки контрактов: спред включает разницу между месяцами.'));
                    assert.ok(!drawn.has('InvestroLog'));
                    assert.deepEqual(columns.get('CME · NGF27'), columns.get('3,774'));
                    assert.deepEqual(columns.get('Δ к цене, п.'), columns.get('+0,203'));
                    assert.deepEqual(columns.get('MOEX · NGZ6'), columns.get('3,715'));
                    assert.equal(columns.get('+0,203')[1], 'right');
                    assert.ok(columns.get('3,774')[0] < columns.get('+0,203')[0]);
                    assert.ok(columns.get('+0,203')[0] < columns.get('3,715')[0]);
                    const upper = drawn.get('0,429 п.') - drawn.get('↑ Call wall #1');
                    const lower = drawn.get('0,071 п.') - drawn.get('↓ Put wall #1');
                    if (format === 'landscape') {
                        const between = drawn.get('↓ Put wall #1') - drawn.get('0,429 п.');
                        assert.ok(upper > 0 && lower > 0 && between > Math.max(upper, lower));
                    } else {
                        assert.ok(upper > 24);
                        assert.ok(lower > 24);
                    }
                }
            })().catch(error => { console.error(error); process.exitCode = 1; });
        """
        result = subprocess.run(["node", "-e", script, str(ROOT / "js" / "ng-moex-card.js")],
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
