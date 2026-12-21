(() => {
    'use strict';

    const DATA_URL = '/next/layers/ng_bridge.json';
    const SYNC_INTERVAL_MS = 10000;
    const MAX_LIVE_AGE_S = 60;
    const MAX_AGE_MS = 6 * 86400 * 1000;
    const DAY_MS = 86400 * 1000;
    const MONTH_CODES = 'FGHJKMNQUVXZ';
    const MONTHS = ['янв.', 'фев.', 'март', 'апр.', 'май', 'июнь', 'июль', 'авг.', 'сент.', 'окт.', 'нояб.', 'дек.'];
    const PRICE_TYPES = {
        settle: 'Settle',
        last: 'Last',
        futures_fallback: 'резервная цена фьючерса',
        settle_fallback: 'Settle (резерв вместо Last)'
    };
    const EMPTY = {
        report_date: '',
        cme: {
            symbol: 'NG',
            dte: null,
            settle: NaN,
            put_walls: [],
            call_walls: [],
            gamma_flip: NaN,
            em_1s: NaN
        },
        moex: null
    };

    const $ = id => document.getElementById(id);
    const LIVE_URL = $('ngbSyncRow')?.dataset?.liveUrl;

    let base = EMPTY;
    let isFresh = false;
    let cmePx = NaN;
    let moexPx = NaN;
    let spread = NaN;
    let manual = false;
    let moexFromSnapshot = true;
    let livePair = null;
    let liveBasisValid = false;
    let priceRevision = 0;
    let syncing = false;
    let savingCard = false;
    let nextSync = 0;
    let priceInputs = [];
    let converterSource = 'cme';

    function parseNum(raw) {
        if (typeof raw !== 'string') return NaN;
        const cleaned = raw.trim().replace(',', '.').replace(/\s+/g, '');
        if (!cleaned) return NaN;
        return Number(cleaned);
    }

    function fmtNum(v, dec = 3) {
        if (!Number.isFinite(v)) return '—';
        return v.toFixed(dec).replace('.', ',');
    }

    function fmtSigned(v, dec = 3) {
        if (!Number.isFinite(v)) return '—';
        const sign = v > 0 ? '+' : v < 0 ? '−' : '';
        return sign + Math.abs(v).toFixed(dec).replace('.', ',');
    }

    function fmtK(oi) {
        if (!Number.isFinite(oi) || oi <= 0) return '';
        return `${(oi / 1000).toFixed(1).replace('.', ',')}k OI`;
    }

    function fmtDate(iso) {
        if (!iso || iso.length < 10) return '—';
        return `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}`;
    }

    function monthIndex(symbol, isMoex) {
        const match = /^NG([FGHJKMNQUVXZ])(\d{1,2})$/.exec(symbol || '');
        if (!match || (isMoex ? match[2].length !== 1 : match[2].length !== 2)) return NaN;
        const reportYear = Number(base.report_date.slice(0, 4));
        const year = isMoex
            ? reportYear + (Number(match[2]) - reportYear % 10 + 11) % 10 - 1
            : Math.floor(reportYear / 100) * 100 + Number(match[2]);
        return year * 12 + MONTH_CODES.indexOf(match[1]);
    }

    function contractLabel(symbol, isMoex) {
        const month = monthIndex(symbol, isMoex);
        return Number.isFinite(month) ? `${symbol} (${MONTHS[month % 12]} ${Math.floor(month / 12)})` : symbol || '—';
    }

    function staleMoexQuote() {
        const leg = base.moex;
        return Boolean(leg?.cached || (leg?.quote_date
            && (leg.quote_date < base.report_date || !dateIsFresh(leg.quote_date))));
    }

    function quoteLabel(isMoex) {
        const leg = isMoex ? base.moex : base.cme;
        const price = isMoex ? leg?.price : leg?.settle;
        if (!Number.isFinite(price) || price <= 0) return 'нет цены';
        const date = isMoex ? leg.quote_date : base.report_date;
        let time = '';
        if (!isMoex && leg.price_type === 'settle') time = '14:30 ET (конец окна Settle)';
        if (isMoex && leg.updated_time) time = `обновлено в ${leg.updated_time} МСК`;
        if (isMoex && leg.quote_time) time = `${leg.quote_time} МСК`;
        const type = PRICE_TYPES[leg.price_type];
        const stale = isMoex ? staleMoexQuote() : date && !dateIsFresh(date);
        return [
            contractLabel(leg.symbol, isMoex), fmtNum(price), type,
            date ? fmtDate(date) : '', time,
            stale ? (leg.cached ? 'устаревшая · из предыдущего снимка' : 'устаревшая') : ''
        ].filter(Boolean).join(' · ');
    }

    function pairMatches() {
        const c = monthIndex(base.cme.symbol, false);
        const m = monthIndex(base.moex?.symbol, true);
        return Number.isFinite(c) && Number.isFinite(m) ? c === m + 1 : null;
    }

    function pairingNote() {
        const matches = pairMatches();
        if (matches === null) return '';
        return matches
            ? `${base.moex.symbol} ↔ ${base.cme.symbol}: месяц поставки NYMEX следует за месяцем исполнения MOEX.`
            : `Внимание: ${base.moex.symbol} и ${base.cme.symbol} не образуют обычную пару сроков. Спред включает разницу между месяцами.`;
    }

    function rollNote() {
        if (!isFresh) return '';
        const lastTrade = Date.parse(base.moex?.last_trade_date);
        const today = Date.parse(new Date().toISOString().slice(0, 10));
        const moexDays = (lastTrade - today) / DAY_MS;
        const cmeDays = base.cme.dte - (today - Date.parse(base.report_date)) / DAY_MS;
        return (moexDays <= 5 || (Number.isFinite(base.cme.dte) && cmeDays <= 5))
            ? 'Близко к экспирации или роллу: сверьте тикеры и спред перед расчётом.'
            : '';
    }

    function syncInputs(skipId) {
        if (skipId !== 'ngbCme') $('ngbCme').value = Number.isFinite(cmePx) ? cmePx.toFixed(3) : '';
        if (skipId !== 'ngbMoex') $('ngbMoex').value = Number.isFinite(moexPx) ? moexPx.toFixed(3) : '';
        if (skipId !== 'ngbSpread') $('ngbSpread').value = Number.isFinite(spread) ? (spread >= 0 ? '+' : '') + spread.toFixed(3) : '';
    }

    function buildRows() {
        const c = base.cme;
        const rows = [];
        const calls = Array.isArray(c.call_walls) ? c.call_walls : [];
        const puts = Array.isArray(c.put_walls) ? c.put_walls : [];

        calls.forEach((w, idx) => {
            rows.push({
                name: calls.length > 1 ? `Call wall #${idx + 1}` : 'Call wall',
                tag: fmtK(w[1]),
                cme: Number(w[0]),
                kind: 'wall'
            });
        });

        if (Number.isFinite(c.em_1s) && Number.isFinite(cmePx)) {
            rows.push({
                name: '+1σ',
                tag: Number.isFinite(c.dte) ? `${c.dte} DTE` : '',
                cme: cmePx + c.em_1s,
                kind: 'em'
            });
        }

        if (Number.isFinite(c.gamma_flip)) {
            rows.push({
                name: 'Gamma flip',
                tag: '',
                cme: Number(c.gamma_flip),
                kind: 'flip'
            });
        }

        if (Number.isFinite(c.max_pain) && c.max_pain > 0) {
            rows.push({
                name: 'Max Pain',
                tag: '',
                cme: c.max_pain,
                kind: 'max-pain'
            });
        }

        if (Number.isFinite(cmePx)) {
            rows.push({
                name: 'База расчёта',
                tag: '',
                cme: cmePx,
                kind: 'spot'
            });
        }

        puts.forEach((w, idx) => {
            rows.push({
                name: puts.length > 1 ? `Put wall #${idx + 1}` : 'Put wall',
                tag: fmtK(w[1]),
                cme: Number(w[0]),
                kind: 'wall'
            });
        });

        if (Number.isFinite(c.em_1s) && Number.isFinite(cmePx)) {
            rows.push({
                name: '−1σ',
                tag: Number.isFinite(c.dte) ? `${c.dte} DTE` : '',
                cme: Math.max(0.05, cmePx - c.em_1s),
                kind: 'em'
            });
        }

        for (const row of rows) row.moex = row.cme + spread;

        const current = livePair?.moex.last ?? moexPx;
        if (current > 0 && Number.isFinite(current)) {
            const spot = rows.find(row => row.kind === 'spot');
            if (spot && Math.abs(spot.moex - current) < 1e-9) {
                Object.assign(spot, { name: 'Цена сейчас', tag: spot.name, moex: current, kind: 'current' });
            } else {
                rows.push({ name: 'Цена сейчас', tag: '', cme: NaN, moex: current, kind: 'current' });
            }
        }

        rows.sort((a, b) => {
            if (Number.isFinite(a.moex) !== Number.isFinite(b.moex)) return Number.isFinite(a.moex) ? -1 : 1;
            return Number.isFinite(a.moex) ? b.moex - a.moex : b.cme - a.cme;
        });
        return rows;
    }

    function nearestWalls(rows) {
        const current = rows.find(row => row.kind === 'current')?.moex;
        const walls = rows.filter(row => row.kind === 'wall' && Number.isFinite(row.moex));
        const delta = row => row.moex - current;
        let above;
        for (const row of walls) {
            if (delta(row) > 1e-9) above = row;
        }
        const below = walls.find(row => delta(row) < -1e-9);
        const nearest = Math.min(...walls.map(row => Math.abs(delta(row))));
        const isNearest = row => row.kind === 'wall' && Math.abs(Math.abs(delta(row)) - nearest) < 1e-9;
        const { minstep, stepprice } = base.moex || {};
        const hasTick = Number.isFinite(minstep) && minstep > 0 && Number.isFinite(stepprice) && stepprice > 0;
        const distance = row => {
            if (!row) return '—';
            const points = Math.abs(delta(row));
            if (!hasTick) return `${fmtNum(points)} п.`;
            const ticks = points / minstep;
            const rounded = Math.round(ticks);
            const whole = Math.abs(ticks - rounded) < 1e-6;
            const tickWord = !whole ? 'тика' : rounded % 10 === 1 && rounded % 100 !== 11 ? 'тик'
                : rounded % 10 >= 2 && rounded % 10 <= 4 && !(rounded % 100 >= 12 && rounded % 100 <= 14)
                    ? 'тика' : 'тиков';
            return `${fmtNum(ticks, whole ? 0 : 2)} ${tickWord} · ${fmtNum(ticks * stepprice, 2)} ₽/контр.`;
        };
        const onWall = walls.find(row => Math.abs(delta(row)) <= 1e-9);
        const distances = onWall ? [[onWall.name, 'Цена на стене']]
            : walls.length && Number.isFinite(current)
            ? [['Выше', distance(above)], ['Ниже', distance(below)]]
            : [];
        return { isNearest, distances, above, below, onWall };
    }

    function priceDistance(row) {
        const current = livePair?.moex.last ?? moexPx;
        return current > 0 && Number.isFinite(current) && Number.isFinite(row.moex)
            ? `${fmtSigned((row.moex - current) / current * 100, 1)}%` : '—';
    }

    function renderTable() {
        const tbody = $('ngbRows');
        const summary = $('ngbNearest');
        summary.hidden = true;
        if (!isFresh) {
            tbody.innerHTML = '<tr><td colspan="4" class="ngb-tag">Свежий снимок опционных уровней недоступен. Для перевода своего уровня введите обе цены или спред.</td></tr>';
            return;
        }
        const rows = buildRows();
        const { isNearest, distances } = nearestWalls(rows);
        if (distances.length) {
            summary.innerHTML = distances.map(([label, value]) => `<span>${label}: <strong>${value}</strong></span>`).join('');
            summary.hidden = false;
        }
        tbody.innerHTML = rows.map(r => {
            const trClass = r.kind === 'spot' || r.kind === 'current' ? ' class="ngb-row-spot"'
                : isNearest(r) ? ' class="ngb-row-nearest"'
                    : r.kind === 'max-pain' ? ' class="ngb-row-max-pain"' : '';
            const tagHtml = r.tag ? `<span class="ngb-tag">${r.tag}</span>` : '';
            return `<tr${trClass}>
                <td><div class="ngb-label"><span>${r.name}</span>${tagHtml}</div></td>
                <td class="num">${fmtNum(r.cme, 3)}</td>
                <td class="num ngb-moex-val">${fmtNum(r.moex, 3)}</td>
                <td class="num ngb-dist">${priceDistance(r)}</td>
            </tr>`;
        }).join('');
    }

    function renderMeta() {
        const c = base.cme;
        const m = base.moex || {};
        $('ngbMetaCme').textContent = quoteLabel(false);
        $('ngbMetaMoex').textContent = quoteLabel(true);
        $('ngbMode').textContent = livePair ? liveModeLabel() : manual ? 'Ручной расчёт' : 'Расчёт по снимку';
        for (const [id, leg] of [['ngbCmeLiveTime', livePair?.cme], ['ngbMoexLiveTime', livePair?.moex]]) {
            $(id).hidden = !leg;
            $(id).textContent = leg ? liveTimeLabel(leg) : '';
        }
        $('ngbMetaSpread').textContent = Number.isFinite(spread) ? fmtSigned(spread, 3) : 'нет данных';
        $('ngbMetaDate').textContent = base.report_date
            ? fmtDate(base.report_date) + (isFresh ? '' : ' · устарел') : 'недоступен';
        $('ngbWarning').textContent = [pairingNote(), rollNote()].filter(Boolean).join(' ');
        $('ngbSpreadHint').textContent = Number.isFinite(spread)
            ? 'Уровень MOEX = уровень CME + спред.'
            : 'Нет спреда: введите обе цены или задайте спред вручную.';
        $('ngbThCme').textContent = isFresh ? c.symbol : 'CME';
        $('ngbThMoex').textContent = isFresh && m.symbol ? m.symbol : 'MOEX';
    }

    function renderConverter() {
        const cIn = $('ngbConvCme');
        const mIn = $('ngbConvMoex');
        if (converterSource === 'moex') {
            const v = parseNum(mIn.value);
            const result = v - spread;
            cIn.value = v > 0 && result > 0 && Number.isFinite(result) ? result.toFixed(3) : '';
        } else {
            const v = parseNum(cIn.value);
            const result = v + spread;
            mIn.value = v > 0 && result > 0 && Number.isFinite(result) ? result.toFixed(3) : '';
        }
    }

    let copyTimer = null;

    const moscowClock = new Intl.DateTimeFormat('ru-RU', {
        timeZone: 'Europe/Moscow', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23'
    });
    const moscowDay = new Intl.DateTimeFormat('ru-RU', {
        timeZone: 'Europe/Moscow', day: '2-digit', month: '2-digit'
    });

    function liveModeLabel() {
        const time = Math.max(Date.parse(livePair.cme.quote_time), Date.parse(livePair.moex.quote_time));
        return `Последние сделки · ${moscowClock.format(time)} МСК`;
    }

    function liveTimeLabel(leg) {
        return `${moscowClock.format(Date.parse(leg.quote_time))} МСК · ${Math.round(leg.age_s)} с при загрузке`;
    }

    function renderBasis() {
        const moex = base.moex;
        const candleTime = Date.parse(moex?.settle_close_time);
        const aligned = base.cme.price_type === 'settle' && moex?.settle_source === 'settle_candle'
            && Number.isFinite(candleTime) && Number.isFinite(moex.settle_close) && moex.settle_close > 0;
        const snapshot = aligned ? moex.settle_close : moex?.price;
        const panel = $('ngbBasis');
        panel.hidden = !isFresh || !Number.isFinite(snapshot) || snapshot <= 0;
        if (panel.hidden) return;

        const reference = snapshot - base.cme.settle;
        const current = liveBasisValid && (!aligned || livePair.moex.symbol === moex.settle_symbol) ? livePair : null;
        const delta = current ? Number((current.spread - reference).toFixed(3)) : NaN;
        $('ngbBasisSnapshot').textContent = fmtSigned(Number(reference.toFixed(3)));
        const snapshotLabel = base.cme.price_type === 'futures_fallback' ? 'Резервная цена CME' : 'Settle CME';
        const exact = aligned && candleTime === Date.parse(moex.settle_time);
        $('ngbBasisReferenceLabel').textContent = exact ? 'Базис на Settle' : 'Базис по снимку';
        $('ngbBasisDate').textContent = aligned
            ? `Settle CME + MOEX ${moscowClock.format(candleTime).slice(0, 5)} МСК, ${fmtDate(base.report_date)}`
            : `${snapshotLabel}: ${fmtDate(base.report_date)}`;
        $('ngbBasisNow').textContent = fmtSigned(current?.spread);
        $('ngbBasisDelta').textContent = fmtSigned(delta);
        $('ngbBasisNowUnit').hidden = !current;
        $('ngbBasisDeltaUnit').hidden = !current;
        const stamp = $('ngbBasisTime');
        stamp.hidden = !current;
        const time = current && Math.max(Date.parse(current.cme.quote_time), Date.parse(current.moex.quote_time));
        stamp.textContent = current ? `${moscowDay.format(time)} · ${moscowClock.format(time)} МСК` : '';
        const note = $('ngbBasisNote');
        note.hidden = exact;
        note.textContent = exact ? '' : aligned
            ? 'Нет сделок MOEX в минуту перед Settle CME. Взято закрытие предыдущей свечи.'
            : moex.quote_time ? 'Базис на момент Settle CME не подтверждён.'
                : 'В снимке цена MOEX без отметки времени. Базис на момент Settle CME не подтверждён.';
        $('ngbBasisStatus').textContent = !current
            ? (LIVE_URL ? 'Нажмите «Синхронизировать», чтобы сравнить базис.' : 'Текущий базис недоступен.')
            : current.spread < 0 ? 'MOEX дешевле CME.'
                : current.spread === 0 ? 'Цены MOEX и CME совпадают.'
                    : delta > 0 ? 'Премия MOEX к CME больше, чем в снимке.'
                        : delta < 0 ? 'Премия MOEX к CME меньше, чем в снимке.'
                            : 'Премия MOEX к CME как в снимке.';
    }

    function buildCopyText() {
        if (!isFresh || !Number.isFinite(spread)) return '';
        const c = base.cme;
        const m = base.moex || {};
        const header = `NG NYMEX ↔ MOEX (${c.symbol}${m.symbol ? ` / ${m.symbol}` : ''} · спред ${fmtSigned(spread, 3)})`;
        const rows = buildRows();
        const { distances } = nearestWalls(rows);
        const lines = rows.map(r => {
            if (r.kind === 'current') {
                return r.tag
                    ? `• ${r.name} (${r.tag.toLowerCase()}): CME ${fmtNum(r.cme, 3)} → MOEX ${fmtNum(r.moex, 3)}`
                    : `• ${r.name}: MOEX ${fmtNum(r.moex, 3)}`;
            }
            const dist = r.kind === 'spot' ? 'база' : priceDistance(r);
            return `• ${r.name}: CME ${fmtNum(r.cme, 3)} → MOEX ${fmtNum(r.moex, 3)} (${dist})`;
        });
        const mode = manual
            ? `Ручной спред · расчёт ${fmtDate(new Date().toISOString())} UTC`
            : 'Спред по снимку';
        const prices = livePair
            ? [['CME', livePair.cme], ['MOEX', livePair.moex]].map(([name, leg]) =>
                `${name} ${leg.symbol}: ${fmtNum(leg.last)} · ${liveTimeLabel(leg)}`)
            : manual
                ? [`CME ${c.symbol}: ${fmtNum(cmePx)}`, `MOEX${m.symbol ? ` ${m.symbol}` : ''}: ${fmtNum(moexPx)}`]
                : [`Снимок CME: ${quoteLabel(false)}`, `Снимок MOEX: ${quoteLabel(true)}`];
        return [
            header, `${livePair ? liveModeLabel() : mode} · опционные уровни на ${fmtDate(base.report_date)}`,
            ...prices,
            ...lines, ...distances.map(([label, value]) => `Ближайшая стена · ${label.toLowerCase()}: ${value}`),
            'Калькулятор: https://investrolog.pro/ng-moex/'
        ].join('\n');
    }

    async function copyLevels() {
        const btn = $('ngbCopy');
        const text = buildCopyText();
        if (!btn || !text) return;
        let ok = false;
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(text);
                ok = true;
            }
        } catch (_) {}
        if (!ok) {
            try {
                const ta = document.createElement('textarea');
                ta.value = text;
                ta.setAttribute('readonly', '');
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                ok = document.execCommand('copy');
                document.body.removeChild(ta);
            } catch (_) {}
        }
        if (!ok) return;
        btn.textContent = 'Скопировано ✓';
        btn.classList.add('is-copied');
        clearTimeout(copyTimer);
        copyTimer = setTimeout(() => {
            btn.textContent = 'Скопировать уровни';
            btn.classList.remove('is-copied');
        }, 1800);
    }

    function updateCardControls() {
        const disabled = savingCard || !isFresh || !Number.isFinite(spread) || !(cmePx > 0) || !(moexPx > 0);
        $('ngbCardFormat').disabled = disabled;
        $('ngbSaveCard').disabled = disabled;
    }

    async function saveCard() {
        if ($('ngbSaveCard').disabled) return;
        const status = $('ngbCardStatus');
        savingCard = true;
        status.hidden = true;
        updateCardControls();
        try {
            const rows = buildRows();
            const { distances, above, below, onWall, isNearest } = nearestWalls(rows);
            const quoteDate = base.moex?.quote_date;
            const quoteTime = base.moex?.quote_time;
            const liveTime = livePair && new Date(livePair.moex.quote_time);
            const derivedMoex = manual && !priceInputs.includes('ngbMoex');
            const stale = moexFromSnapshot && staleMoexQuote();
            const stamp = liveTime
                ? `MOEX Last: ${liveTime.toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow' })} · ${moscowClock.format(liveTime)} МСК`
                : derivedMoex ? 'Расчёт: спред изменён вручную'
                    : manual && !stale ? 'Цена и спред: ручной ввод'
                    : ['Котировки по снимку', quoteDate && fmtDate(quoteDate), quoteTime && `${quoteTime} МСК`]
                        .filter(Boolean).join(' · ');
            await NgMoexCard.save($('ngbCardFormat').value, {
                date: fmtDate(base.report_date),
                cme: base.cme.symbol,
                moex: base.moex?.symbol || 'MOEX',
                price: fmtNum(moexPx),
                spread: fmtSigned(spread),
                priceLabel: stale ? 'MOEX · устаревшая' : liveTime ? 'MOEX · Last' : derivedMoex ? 'MOEX · расчёт'
                    : manual ? 'MOEX · вручную' : 'MOEX · снимок',
                pairWarning: pairMatches() === false,
                stamp,
                rows: rows.map(row => ({
                    name: row.name,
                    tag: row.kind === 'current' ? '' : row.tag,
                    price: fmtNum(row.moex),
                    cmePrice: fmtNum(row.cme),
                    delta: row.kind === 'current' ? '—' : fmtSigned(Number((row.moex - moexPx).toFixed(3))),
                    current: row.kind === 'current',
                    nearest: isNearest(row) || row === above || row === below
                })),
                walls: distances.map(([label, value], i) => ({
                    label, value, name: (onWall || (i ? below : above))?.name, onWall: Boolean(onWall)
                }))
            });
        } catch (_) {
            status.textContent = 'Не удалось сохранить карточку.';
            status.hidden = false;
        } finally {
            savingCard = false;
            updateCardControls();
        }
    }

    function renderAll(skipId) {
        syncInputs(skipId);
        renderMeta();
        renderBasis();
        renderTable();
        renderConverter();
        const copyBtn = $('ngbCopy');
        if (copyBtn) copyBtn.disabled = !isFresh || !Number.isFinite(spread);
        updateCardControls();
        document.querySelectorAll('.ngb-nudge').forEach(btn => {
            btn.disabled = !Number.isFinite(spread);
        });
    }

    function resetToSnapshot() {
        priceRevision++;
        livePair = null;
        liveBasisValid = false;
        $('ngbSyncStatus').textContent = '';
        manual = false;
        moexFromSnapshot = true;
        cmePx = isFresh && base.cme.settle > 0 ? base.cme.settle : NaN;
        moexPx = isFresh && base.moex?.price > 0 ? base.moex.price : NaN;
        spread = moexPx - cmePx;
        priceInputs = [
            ...(Number.isFinite(moexPx) ? ['ngbMoex'] : []),
            ...(Number.isFinite(cmePx) ? ['ngbCme'] : [])
        ];
        renderAll(null);
    }

    function editPrice(id, value, skipId) {
        priceRevision++;
        livePair = null;
        liveBasisValid = false;
        $('ngbSyncStatus').textContent = '';
        const values = { ngbCme: cmePx, ngbMoex: moexPx, ngbSpread: spread };
        const valid = Number.isFinite(value) && (id === 'ngbSpread' || value > 0);
        priceInputs = priceInputs.filter(key => key !== id);
        manual = true;

        if (valid) {
            priceInputs = [...priceInputs.slice(-1), id];
            values[id] = value;
            if (!priceInputs.includes('ngbCme')) values.ngbCme = values.ngbMoex - values.ngbSpread;
            if (!priceInputs.includes('ngbMoex')) values.ngbMoex = values.ngbCme + values.ngbSpread;
            if (!priceInputs.includes('ngbSpread')) values.ngbSpread = values.ngbMoex - values.ngbCme;
        } else {
            for (const key of Object.keys(values)) {
                if (!priceInputs.includes(key)) values[key] = NaN;
            }
        }
        if (id === 'ngbMoex' || !priceInputs.includes('ngbMoex')) moexFromSnapshot = false;
        cmePx = values.ngbCme > 0 && Number.isFinite(values.ngbCme) ? values.ngbCme : NaN;
        moexPx = values.ngbMoex > 0 && Number.isFinite(values.ngbMoex) ? values.ngbMoex : NaN;
        spread = values.ngbSpread;
        renderAll(skipId);
    }

    function updateSyncButton() {
        const button = $('ngbSync');
        button.disabled = !base.report_date || syncing || Date.now() < nextSync;
        button.textContent = syncing ? 'Синхронизация…' : 'Синхронизировать';
    }

    function validLiveLeg(leg) {
        return Number.isFinite(leg?.last) && leg.last > 0 && Number.isFinite(Date.parse(leg.quote_time))
            && Number.isFinite(leg.age_s) && leg.age_s >= 0 && leg.age_s <= MAX_LIVE_AGE_S;
    }

    function staleSyncMessage(pair) {
        const legs = [['MOEX', pair.moex], ['NYMEX', pair.cme]];
        const stale = legs.filter(([, leg]) => !validLiveLeg(leg));
        const details = stale.length ? [
            ...stale.map(([name, leg]) => {
                const time = Date.parse(leg?.quote_time);
                return Number.isFinite(time)
                    ? `${name}: устарела, последняя сделка в ${moscowClock.format(time).slice(0, 5)} МСК`
                    : `${name}: нет свежей котировки, время сделки неизвестно`;
            }),
            ...legs.filter(([, leg]) => validLiveLeg(leg))
                .map(([name, leg]) => `${name}: свежая цена ${fmtNum(leg.last)}`)
        ] : [];
        return [...(details.length ? details : ['Котировка устарела']), 'Расчёт не изменён'].join(' · ');
    }

    async function syncLive() {
        if (!LIVE_URL || $('ngbSync').disabled || syncing || Date.now() < nextSync) return;
        const revision = priceRevision;
        const message = $('ngbSyncStatus');
        syncing = true;
        nextSync = Date.now() + SYNC_INTERVAL_MS;
        message.textContent = '';
        message.dataset.state = 'warning';
        updateSyncButton();
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 35000);
        let succeeded = false;
        try {
            const response = await fetch(LIVE_URL, { cache: 'no-store', signal: controller.signal });
            if (!response.ok) throw new Error();
            const pair = await response.json();
            if (revision !== priceRevision) return;
            if (pair?.reason === 'symbol_mismatch' || pair?.reason === 'invalid_snapshot_pair'
                    || (pair?.status === 'ok' &&
                        (pair.cme?.symbol !== base.cme.symbol || pair.moex?.symbol !== base.moex?.symbol))) {
                message.textContent = 'Пара не совпала';
            } else if (pair?.status === 'stale' && pair.reason === 'quote_skew') {
                message.textContent = 'Котировки бирж разошлись по времени';
            } else if (pair?.status === 'stale') {
                message.textContent = staleSyncMessage(pair);
            } else if (pair?.status !== 'ok' || !validLiveLeg(pair.cme) || !validLiveLeg(pair.moex)
                    || !Number.isFinite(pair.spread)) {
                message.textContent = 'Котировки недоступны';
            } else {
                const unchanged = pair.cme.last === cmePx && pair.moex.last === moexPx;
                livePair = pair;
                liveBasisValid = true;
                manual = false;
                moexFromSnapshot = false;
                cmePx = pair.cme.last;
                moexPx = pair.moex.last;
                spread = pair.spread;
                priceInputs = ['ngbMoex', 'ngbCme'];
                renderAll(null);
                message.textContent = `Проверено ${moscowClock.format(Date.now())}${unchanged ? ' · цены не изменились' : ''}`;
                message.dataset.state = 'ok';
                succeeded = true;
            }
        } catch (_) {
            if (revision === priceRevision) message.textContent = 'Котировки недоступны';
        } finally {
            if (revision === priceRevision && !succeeded) {
                liveBasisValid = false;
                renderBasis();
            }
            clearTimeout(timeout);
            syncing = false;
            updateSyncButton();
            if (Date.now() < nextSync) setTimeout(updateSyncButton, nextSync - Date.now());
        }
    }

    function bindEvents() {
        if (LIVE_URL) {
            $('ngbSyncRow').hidden = false;
            $('ngbSync').addEventListener('click', syncLive);
        }
        for (const id of ['ngbCme', 'ngbMoex', 'ngbSpread']) {
            $(id).addEventListener('input', e => editPrice(id, parseNum(e.target.value), id));
        }

        document.querySelectorAll('.ngb-nudge').forEach(btn => {
            btn.addEventListener('click', () => {
                const delta = Number(btn.dataset.delta);
                if (!Number.isFinite(delta)) return;
                editPrice('ngbSpread', Math.round((spread + delta) * 1000) / 1000, null);
            });
        });

        $('ngbReset').addEventListener('click', resetToSnapshot);
        const copyBtn = $('ngbCopy');
        if (copyBtn) copyBtn.addEventListener('click', copyLevels);
        $('ngbSaveCard').addEventListener('click', saveCard);
        for (const [id, source] of [['ngbConvCme', 'cme'], ['ngbConvMoex', 'moex']]) {
            $(id).addEventListener('input', () => {
                converterSource = source;
                renderConverter();
            });
        }
    }

    function dateIsFresh(date) {
        const ts = Date.parse(`${date}T23:59:59Z`);
        return Number.isFinite(ts) && (Date.now() - ts) <= MAX_AGE_MS;
    }

    async function init() {
        bindEvents();
        resetToSnapshot();
        try {
            const res = await fetch(DATA_URL, { cache: 'no-cache' });
            if (!res.ok) return;
            const json = await res.json();
            if (json?.report_date && Number.isFinite(json.cme?.settle) && json.cme.settle > 0) {
                base = json;
                isFresh = dateIsFresh(base.report_date);
                if (manual) renderAll(null);
                else resetToSnapshot();
                if (LIVE_URL) updateSyncButton();
            }
        } catch (_) {
            // Leave manual converter active with an explicit unavailable notice.
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
