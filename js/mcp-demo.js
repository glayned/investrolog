(() => {
    'use strict';

    const root = document.getElementById('mcpDemo');
    if (!root) return;

    const LANG = document.documentElement.lang === 'en' ? 'en' : 'ru';
    const MARKETS = [
        { id: 'NG', ru: 'Нат газ', en: 'Natural Gas' },
        { id: 'CL', ru: 'Нефть', en: 'Crude Oil' },
        { id: 'GC', ru: 'Золото', en: 'Gold' },
        { id: 'SI', ru: 'Серебро', en: 'Silver' },
        { id: 'CC', ru: 'Какао', en: 'Cocoa' },
        { id: 'KC', ru: 'Кофе', en: 'Coffee' }
    ];
    const DIRECTIONAL = ['cot', 'options', 'sentiment', 'flow', 'levels'];
    const MAX_AGE_MS = 6 * 86400 * 1000;

    const T = LANG === 'en' ? {
        loading: 'Reading live public layers…',
        unavailable: 'Live snapshot is temporarily unavailable. Full data is served via your personal MCP key.',
        ngTitle: 'Natural Gas (NG) — CME options & MOEX spread',
        ngMeta: (d) => `Snapshot ${d}`,
        ngClosed: 'With a personal MCP key, options_market("NG") adds GEX walls, full strike ladder, daily ΔOI, and Net GEX across all 6 markets.',
        nattyTitle: 'Natural gas (Natty) — levels in MOEX prices',
        nattySpread: 'Conversion spread',
        nattyBasis: 'Settle basis',
        nattyEarlier: 'earlier candle',
        nattyUnverified: 'Settle timing unverified',
        nattyUnaligned: 'quote not aligned with Settle',
        nattyNote: 'Snapshot, not live quotes. Wall distances are measured from the MOEX price in this snapshot.',
        nattyStale: 'The report snapshot is stale.',
        nattyMissing: (venue) => `${venue} price unavailable.`,
        nattyMismatch: 'The CME and MOEX contract months do not match.',
        nattyStaleQuote: 'The MOEX quote is stale.',
        nattyNoConversion: 'Conversion unavailable',
        points: 'pts',
        perContract: '₽/contract',
        msk: 'MSK',
        stateTitle: 'Consensus matrix across 6 commodity markets',
        stateNone: 'No market currently has 4+ aligned layers; showing strongest directional tilts:',
        stateAligned: (n) => `Markets with 4+ aligned layers: ${n}`,
        stateClosed: 'With a personal MCP key your agent also reads 5-day dynamics, options strikes, and daily move history.',
        calTitle: 'Upcoming commodity & macro events',
        calEmpty: 'No upcoming scheduled events in the current calendar window.',
        calClosed: 'Your AI agent can combine calendar events with positioning and options levels before every release.',
        up: 'bullish',
        down: 'bearish',
        flat: 'neutral',
        wallsPut: 'Put walls (OI)',
        wallsCall: 'Call walls (OI)',
        flip: 'Gamma flip',
        em: 'Expected move (±1σ)',
        moex: 'MOEX reference',
        cot: 'CFTC COT',
        futoi: 'MOEX FUTOI',
        opt: 'Options skew',
        levels: 'Intraday levels'
    } : {
        loading: 'Читаем актуальные публичные слои…',
        unavailable: 'Свежий срез временно недоступен. Полные данные отдаются по личному MCP-ключу.',
        ngTitle: 'Природный газ (NG) — опционы CME и связка с MOEX',
        ngMeta: (d) => `Срез от ${d}`,
        ngClosed: 'По личному MCP-ключу инструмент options_market("NG") добавляет стены по GEX, полную лестницу страйков, дневной ΔOI и Net GEX по всем 6 рынкам.',
        nattyTitle: 'Природный газ (Natty) — уровни в ценах MOEX',
        nattySpread: 'Спред для перевода',
        nattyBasis: 'Базис на Settle',
        nattyEarlier: 'более ранняя свеча',
        nattyUnverified: 'время Settle не подтверждено',
        nattyUnaligned: 'котировка не на момент Settle',
        nattyNote: 'Расчёт по снимку, не live. Расстояния до стен считаются от цены MOEX в снимке.',
        nattyStale: 'Снимок отчёта устарел.',
        nattyMissing: (venue) => `Цена ${venue} недоступна.`,
        nattyMismatch: 'Месяцы контрактов CME и MOEX не соответствуют друг другу.',
        nattyStaleQuote: 'Котировка MOEX устарела.',
        nattyNoConversion: 'Перевод недоступен',
        points: 'п.',
        perContract: '₽/контракт',
        msk: 'МСК',
        stateTitle: 'Согласие слоёв по 6 сырьевым рынкам',
        stateNone: 'Сейчас ни на одном рынке нет 4+ согласованных слоёв — главные перекосы дня:',
        stateAligned: (n) => `Рынков с согласием (4+ слоёв): ${n}`,
        stateClosed: 'С личным MCP-ключом агент дополнительно видит динамику за неделю, страйки опционов и историю движений.',
        calTitle: 'Ближайшие события по сырью',
        calEmpty: 'В текущем окне календаря предстоящих событий нет.',
        calClosed: 'Агент может сопоставлять календарь релизов с позиционированием и опционными стенами до выхода данных.',
        up: 'вверх',
        down: 'вниз',
        flat: 'нейтрально',
        wallsPut: 'Put-стены (OI)',
        wallsCall: 'Call-стены (OI)',
        flip: 'Gamma flip',
        em: 'Ход 1σ до экспирации',
        moex: 'Ориентир MOEX',
        cot: 'CFTC COT',
        futoi: 'MOEX FUTOI',
        opt: 'Опционы (скос)',
        levels: 'Уровни дня'
    };

    const cache = new Map();
    const outEl = root.querySelector('[data-mcp-out]');
    const toolsEl = root.querySelector('[data-mcp-tools]');
    const nattyLink = root.querySelector('[data-mcp-natty-link]');
    const buttons = [...root.querySelectorAll('[data-mcp-q]')];
    let activeReq = 0;

    function el(tag, attrs, ...children) {
        const node = document.createElement(tag);
        if (attrs) {
            for (const [k, v] of Object.entries(attrs)) {
                if (v === null || v === undefined || v === false) continue;
                if (k === 'text') node.textContent = v;
                else node.setAttribute(k, v);
            }
        }
        for (const child of children) {
            if (child) node.append(child);
        }
        return node;
    }

    function asNum(v) {
        if (v === null || v === undefined || v === '') return NaN;
        const n = Number(v);
        return Number.isFinite(n) ? n : NaN;
    }

    function fmtNum(v, dec = 3) {
        if (!Number.isFinite(v)) return '—';
        const s = v.toFixed(dec);
        return LANG === 'ru' ? s.replace('.', ',') : s;
    }

    function fmtSigned(v, dec = 3) {
        if (!Number.isFinite(v)) return '—';
        const sign = v > 0 ? '+' : v < 0 ? '−' : '';
        return sign + fmtNum(Math.abs(v), dec);
    }

    function fmtK(oi) {
        if (!Number.isFinite(oi) || oi <= 0) return '';
        const s = (oi / 1000).toFixed(1);
        return `${LANG === 'ru' ? s.replace('.', ',') : s}k OI`;
    }

    function fmtDate(iso) {
        if (!iso || iso.length < 10) return '—';
        return LANG === 'ru'
            ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`
            : iso.slice(0, 10);
    }

    function loc(v) {
        if (!v) return '';
        return typeof v === 'string' ? v : (v[LANG] || v.ru || v.en || '');
    }

    function isFresh(json) {
        if (!json) return false;
        if (json.valid_until) {
            const exp = Date.parse(`${json.valid_until}T23:59:59Z`);
            if (Number.isFinite(exp)) return Date.now() <= exp;
        }
        if (json.report_date) {
            const ts = Date.parse(`${json.report_date}T23:59:59Z`);
            if (Number.isFinite(ts)) return (Date.now() - ts) <= MAX_AGE_MS;
        }
        return true;
    }

    async function loadJson(path) {
        if (cache.has(path)) return cache.get(path);
        const promise = fetch(path, { cache: 'no-cache' })
            .then(r => (r.ok ? r.json() : null))
            .catch(() => null);
        cache.set(path, promise);
        return promise;
    }

    function renderTools(names) {
        toolsEl.replaceChildren(
            el('span', { class: 'mcpd-server', text: 'investrolog-datamatrix' }),
            ...names.map(name => el('code', { class: 'mcpd-tool', text: name }))
        );
    }

    function renderLines(title, meta, items, closedNote) {
        const list = el('ul', { class: 'mcpd-lines' },
            ...items.map(({ k, v }) => el('li', null,
                el('span', { class: 'mcpd-k', text: k }),
                el('span', { class: 'mcpd-v', text: v })
            ))
        );
        outEl.replaceChildren(
            el('div', { class: 'mcpd-head' },
                el('strong', { text: title }),
                meta && el('span', { class: 'mcpd-meta', text: meta })
            ),
            list,
            closedNote && el('p', { class: 'mcpd-closed', text: closedNote })
        );
    }

    function formatWalls(walls) {
        if (!Array.isArray(walls)) return '';
        return walls
            .map(w => {
                if (!Array.isArray(w)) return '';
                const strike = asNum(w[0]);
                const oi = asNum(w[1]);
                if (!Number.isFinite(strike)) return '';
                const oiTxt = fmtK(oi);
                return oiTxt ? `${fmtNum(strike, 2)} (${oiTxt})` : fmtNum(strike, 2);
            })
            .filter(Boolean)
            .join(' · ');
    }

    async function showNg(reqId) {
        renderTools(['market("NG")']);
        outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.loading }));
        const [bridge, cot, opt, moex, levels] = await Promise.all([
            loadJson('/next/layers/ng_bridge.json'),
            loadJson('/next/layers/cot.json'),
            loadJson('/next/layers/options.json'),
            loadJson('/next/layers/moex.json'),
            loadJson('/next/layers/levels.json')
        ]);
        if (reqId !== activeReq) return;

        const items = [];
        let dateStr = '';

        if (bridge && isFresh(bridge) && bridge.cme) {
            const c = bridge.cme;
            const settle = asNum(c.settle);
            const flip = asNum(c.gamma_flip);
            const em = asNum(c.em_1s);
            dateStr = fmtDate(bridge.report_date);
            if (c.symbol && Number.isFinite(settle)) {
                const dteTxt = Number.isFinite(asNum(c.dte)) ? ` (${asNum(c.dte)} DTE)` : '';
                items.push({ k: `CME ${c.symbol}`, v: `${fmtNum(settle, 3)}${dteTxt}` });
            }
            const puts = formatWalls(c.put_walls);
            const calls = formatWalls(c.call_walls);
            if (puts) items.push({ k: T.wallsPut, v: puts });
            if (calls) items.push({ k: T.wallsCall, v: calls });
            if (Number.isFinite(flip)) items.push({ k: T.flip, v: fmtNum(flip, 3) });
            if (Number.isFinite(em) && Number.isFinite(settle)) {
                items.push({
                    k: T.em,
                    v: `±${fmtNum(em, 3)} (${fmtNum(settle - em, 3)} … ${fmtNum(settle + em, 3)})`
                });
            }
            if (bridge.moex && bridge.moex.symbol) {
                const mPrice = asNum(bridge.moex.price);
                const mSpread = asNum(bridge.moex.spread);
                if (Number.isFinite(mPrice)) {
                    const spTxt = Number.isFinite(mSpread) ? ` (${fmtSigned(mSpread, 3)})` : '';
                    items.push({ k: T.moex, v: `${bridge.moex.symbol} · ${fmtNum(mPrice, 3)}${spTxt}` });
                }
            }
        }

        const optNg = opt && isFresh(opt) && opt.cells && opt.cells.NG;
        if (optNg) {
            items.push({ k: T.opt, v: [loc(optNg.metric), loc(optNg.note)].filter(Boolean).join(' — ') });
            if (!dateStr) dateStr = fmtDate(opt.report_date);
        }
        const moexNg = moex && isFresh(moex) && moex.cells && moex.cells.NG;
        if (moexNg) {
            items.push({ k: T.futoi, v: [loc(moexNg.metric), loc(moexNg.note)].filter(Boolean).join(' — ') });
            if (!dateStr) dateStr = fmtDate(moex.report_date);
        }
        const cotNg = cot && isFresh(cot) && cot.cells && cot.cells.NG;
        if (cotNg) {
            items.push({ k: T.cot, v: [loc(cotNg.metric), loc(cotNg.note)].filter(Boolean).join(' — ') });
            if (!dateStr) dateStr = fmtDate(cot.report_date);
        }
        const lvlNg = levels && isFresh(levels) && levels.cells && levels.cells.NG;
        if (lvlNg && items.length < 5) {
            items.push({ k: T.levels, v: [loc(lvlNg.metric), loc(lvlNg.note)].filter(Boolean).join(' — ') });
        }

        if (!items.length) {
            outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.unavailable }));
            return;
        }
        renderLines(T.ngTitle, dateStr ? T.ngMeta(dateStr) : '', items, T.ngClosed);
    }

    function nattyPairMatches(cme, moex, report) {
        const months = 'FGHJKMNQUVXZ';
        const c = /^NG([FGHJKMNQUVXZ])(\d{2})$/.exec(cme);
        const m = /^NG([FGHJKMNQUVXZ])(\d)$/.exec(moex);
        if (!c || !m) return false;
        const year = Number(report.slice(0, 4));
        const cmeYear = Math.floor(year / 100) * 100 + Number(c[2]);
        const moexYear = year + (Number(m[2]) - year % 10 + 11) % 10 - 1;
        return cmeYear * 12 + months.indexOf(c[1]) === moexYear * 12 + months.indexOf(m[1]) + 1;
    }

    function nattyFresh(day) {
        const end = Date.parse(`${day}T23:59:59Z`);
        const now = Date.now();
        return day <= new Date(now).toISOString().slice(0, 10) && now - end <= MAX_AGE_MS
            && Number.isFinite(end);
    }

    function nattyBasis(cme, moex, spread) {
        if (cme.price_type !== 'settle') return '—';
        const close = Date.parse(moex.settle_close_time);
        const target = Date.parse(moex.settle_time);
        if (moex.settle_source !== 'settle_candle' || moex.settle_symbol !== moex.symbol
            || !Number.isFinite(moex.settle_close) || moex.settle_close <= 0 || !Number.isFinite(close)) {
            return spread === null ? '—' : `${fmtSigned(spread)} ${T.points} · ${T.nattyUnaligned}`;
        }
        const time = new Intl.DateTimeFormat(LANG, {
            hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'Europe/Moscow'
        }).format(close);
        const note = close === target ? '' : ` · ${close < target ? T.nattyEarlier : T.nattyUnverified}`;
        return `${fmtSigned(moex.settle_close - cme.settle)} ${T.points} · ${time} ${T.msk}${note}`;
    }

    async function showNatty(reqId) {
        renderTools(['ng_moex()']);
        outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.loading }));
        const bridge = await loadJson('/next/layers/ng_bridge.json');
        if (reqId !== activeReq) return;

        const report = bridge?.report_date;
        const cme = bridge?.cme || {};
        const moex = bridge?.moex || {};
        const positive = v => Number.isFinite(v) && v > 0;
        const fresh = nattyFresh(report);
        const compatible = fresh && nattyPairMatches(cme.symbol, moex.symbol, report);
        const reason = !report ? T.unavailable : !fresh ? T.nattyStale
            : !positive(cme.settle) ? T.nattyMissing('CME')
            : !positive(moex.price) ? T.nattyMissing('MOEX')
            : !compatible ? T.nattyMismatch
            : moex.cached || (moex.quote_date && (!nattyFresh(moex.quote_date) || moex.quote_date < report))
                ? T.nattyStaleQuote : '';
        const items = [{ k: 'CME ↔ MOEX', v: `${cme.symbol || '—'} ↔ ${moex.symbol || '—'}` }];
        const spread = reason ? null : moex.price - cme.settle;
        if (reason) {
            items.push({ k: T.nattyNoConversion, v: reason });
        } else {
            items.push({ k: T.nattySpread, v: `${fmtSigned(spread)} ${T.points} · MOEX ${fmtNum(moex.price)} − CME ${fmtNum(cme.settle)}` });
            for (const [walls, label] of [[cme.call_walls, 'Call wall'], [cme.put_walls, 'Put wall']]) {
                const valid = Array.isArray(walls) ? walls.filter(w => Array.isArray(w) && w.length === 2 && positive(w[0])) : [];
                valid.forEach(([strike], i) => {
                    const level = Number((strike + spread).toFixed(3));
                    const delta = Number((level - moex.price).toFixed(3));
                    const rub = Math.abs(delta) / moex.minstep * moex.stepprice;
                    const cost = positive(moex.minstep) && positive(moex.stepprice)
                        ? ` · ${fmtNum(rub, 2)} ${T.perContract}` : '';
                    items.push({ k: valid.length > 1 ? `${label} #${i + 1}` : label,
                        v: `${fmtNum(level)} · Δ ${fmtSigned(delta)} ${T.points}${cost}` });
                });
            }
            const addLevel = (k, value) => items.push({ k, v: fmtNum(value + spread) });
            if (positive(cme.gamma_flip)) addLevel(T.flip, cme.gamma_flip);
            if (positive(cme.max_pain)) addLevel('Max Pain', cme.max_pain);
            if (Number.isFinite(cme.em_1s) && cme.em_1s >= 0) {
                addLevel('+1σ', cme.settle + cme.em_1s);
                addLevel('−1σ', Math.max(0.05, cme.settle - cme.em_1s));
            }
        }
        if (compatible && positive(cme.settle)) {
            items.push({ k: T.nattyBasis, v: nattyBasis(cme, moex, spread) });
        }
        renderLines(T.nattyTitle, report ? T.ngMeta(fmtDate(report)) : '', items, T.nattyNote);
    }

    async function showState(reqId) {
        renderTools(['market_state()']);
        outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.loading }));
        const layers = await Promise.all(DIRECTIONAL.map(id => loadJson(`/next/layers/${id}.json`)));
        if (reqId !== activeReq) return;

        const active = layers.filter(l => l && isFresh(l) && l.cells);
        if (!active.length) {
            outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.unavailable }));
            return;
        }

        const rows = MARKETS.map(m => {
            let bull = 0, bear = 0, total = 0;
            const tags = [];
            active.forEach(layer => {
                const cell = layer.cells[m.id];
                if (!cell || cell.signal === null || cell.signal === undefined) return;
                total++;
                if (cell.signal > 0) bull++;
                else if (cell.signal < 0) bear++;
                const mTxt = loc(cell.metric);
                if (mTxt && (layer.layer === 'cot' || layer.layer === 'options')) {
                    tags.push(`${layer.layer.toUpperCase()} ${mTxt}`);
                }
            });
            const aligned = (bull >= 4 && bear === 0) || (bear >= 4 && bull === 0);
            const lead = Math.max(bull, bear);
            const dir = bull > bear ? T.up : bear > bull ? T.down : T.flat;
            return { m, bull, bear, total, aligned, lead, dir, tags };
        });

        rows.sort((a, b) => Number(b.aligned) - Number(a.aligned) || b.lead - a.lead);
        const alignedCount = rows.filter(r => r.aligned).length;
        const latestDate = active.map(l => l.report_date).filter(Boolean).sort().pop();
        const items = rows.map(r => ({
            k: `${r.m.id} · ${r.m[LANG]}`,
            v: `${r.lead}/${r.total} ${r.dir}${r.tags.length ? ' · ' + r.tags.join(' · ') : ''}`
        }));

        renderLines(
            T.stateTitle,
            latestDate ? T.ngMeta(fmtDate(latestDate)) : '',
            [{ k: alignedCount ? '✓' : '—', v: alignedCount ? T.stateAligned(alignedCount) : T.stateNone }, ...items],
            T.stateClosed
        );
    }

    async function showCalendar(reqId) {
        renderTools(['calendar()']);
        outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.loading }));
        const cal = await loadJson('/next/layers/calendar.json');
        if (reqId !== activeReq) return;

        if (!cal || !isFresh(cal) || !Array.isArray(cal.events)) {
            outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.unavailable }));
            return;
        }
        const now = Date.now();
        const upcoming = cal.events
            .map(ev => ({ ev, ts: Date.parse(ev.at) }))
            .filter(x => Number.isFinite(x.ts) && x.ts >= now)
            .sort((a, b) => a.ts - b.ts)
            .slice(0, 5);

        if (!upcoming.length) {
            outEl.replaceChildren(el('p', { class: 'mcpd-loading', text: T.calEmpty }));
            return;
        }

        const fmt = new Intl.DateTimeFormat(LANG === 'en' ? 'en-US' : 'ru-RU', {
            weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Moscow'
        });
        const items = upcoming.map(({ ev, ts }) => ({
            k: `${fmt.format(ts)} MSK`,
            v: `${loc(ev.title)} · ${loc(ev.asset)}`
        }));

        renderLines(T.calTitle, cal.report_date ? T.ngMeta(fmtDate(cal.report_date)) : '', items, T.calClosed);
    }

    const HANDLERS = { ng: showNg, state: showState, calendar: showCalendar, natty: showNatty };

    function select(key) {
        const reqId = ++activeReq;
        buttons.forEach(btn => btn.setAttribute('aria-pressed', String(btn.dataset.mcpQ === key)));
        if (nattyLink) nattyLink.hidden = key !== 'natty';
        const fn = HANDLERS[key];
        if (fn) fn(reqId);
    }

    buttons.forEach(btn => {
        btn.addEventListener('click', () => select(btn.dataset.mcpQ));
    });

    // Lazy-init when the section enters the viewport (or immediately if IntersectionObserver is unavailable).
    let started = false;
    const start = () => {
        if (started) return;
        started = true;
        if (!activeReq) select('ng');
    };
    if ('IntersectionObserver' in window) {
        const io = new IntersectionObserver(entries => {
            if (entries.some(e => e.isIntersecting)) {
                io.disconnect();
                start();
            }
        }, { rootMargin: '200px 0px' });
        io.observe(root);
    } else {
        start();
    }
})();
