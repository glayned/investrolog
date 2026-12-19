(() => {
    'use strict';

    const DATA_URL = '/next/layers/ng_bridge.json';
    const MAX_AGE_MS = 6 * 86400 * 1000;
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

    let base = EMPTY;
    let isFresh = false;
    let cmePx = NaN;
    let moexPx = NaN;
    let spread = 0;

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
                name: 'Верхняя граница +1σ',
                tag: `до экспирации (${c.dte} DTE)`,
                cme: cmePx + c.em_1s,
                kind: 'em'
            });
        }

        if (Number.isFinite(c.gamma_flip)) {
            rows.push({
                name: 'Gamma flip',
                tag: 'баланс дилерской гаммы',
                cme: Number(c.gamma_flip),
                kind: 'flip'
            });
        }

        rows.push({
            name: `Текущий ориентир (${c.symbol})`,
            tag: 'база расчёта',
            cme: cmePx,
            kind: 'spot'
        });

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
                name: 'Нижняя граница −1σ',
                tag: `до экспирации (${c.dte} DTE)`,
                cme: Math.max(0.05, cmePx - c.em_1s),
                kind: 'em'
            });
        }

        rows.sort((a, b) => b.cme - a.cme);
        return rows;
    }

    function renderTable() {
        const tbody = $('ngbRows');
        if (!isFresh) {
            tbody.innerHTML = '<tr><td colspan="4" class="ngb-tag">Свежий снимок уровней CME/MOEX временно недоступен — введите свои цены NYMEX, MOEX или спред выше, чтобы пересчитать произвольный уровень.</td></tr>';
            return;
        }
        const rows = buildRows();
        tbody.innerHTML = rows.map(r => {
            const moexVal = r.cme + spread;
            const diffPct = Number.isFinite(cmePx) && cmePx > 0 ? ((r.cme - cmePx) / cmePx) * 100 : NaN;
            const distText = r.kind === 'spot' ? '0,0%' : `${fmtSigned(diffPct, 1)}%`;
            const trClass = r.kind === 'spot' ? ' class="ngb-row-spot"' : '';
            const tagHtml = r.tag ? `<span class="ngb-tag">${r.tag}</span>` : '';
            return `<tr${trClass}>
                <td><div class="ngb-label"><span>${r.name}</span>${tagHtml}</div></td>
                <td class="num">${fmtNum(r.cme, 3)}</td>
                <td class="num ngb-moex-val">${fmtNum(moexVal, 3)}</td>
                <td class="num ngb-dist">${distText}</td>
            </tr>`;
        }).join('');
    }

    function renderMeta() {
        const c = base.cme;
        const m = base.moex || {};
        $('ngbMetaCme').textContent = isFresh
            ? `${c.symbol} · сеттл ${fmtNum(c.settle, 3)} (${c.dte} DTE)`
            : 'нет свежего снимка';
        $('ngbMetaMoex').textContent = isFresh && m.symbol ? `${m.symbol} · ${fmtNum(m.price, 3)}` : 'MOEX NG';
        $('ngbMetaSpread').textContent = fmtSigned(spread, 3);
        $('ngbMetaDate').textContent = isFresh ? fmtDate(base.report_date) : 'устарел / недоступен';
        $('ngbThCme').textContent = isFresh ? `CME (${c.symbol})` : 'CME';
        $('ngbThMoex').textContent = isFresh && m.symbol ? `MOEX (${m.symbol})` : 'MOEX';
    }

    function renderConverter(source) {
        const cIn = $('ngbConvCme');
        const mIn = $('ngbConvMoex');
        if (source === 'moex') {
            const v = parseNum(mIn.value);
            cIn.value = Number.isFinite(v) ? (v - spread).toFixed(3) : '';
        } else {
            const v = parseNum(cIn.value);
            mIn.value = Number.isFinite(v) ? (v + spread).toFixed(3) : '';
        }
    }

    let copyTimer = null;

    function buildCopyText() {
        if (!isFresh) return '';
        const c = base.cme;
        const m = base.moex || {};
        const header = `NG NYMEX ↔ MOEX (${c.symbol}${m.symbol ? ` / ${m.symbol}` : ''} · спред ${fmtSigned(spread, 3)})`;
        const lines = buildRows().map(r => {
            const moexVal = r.cme + spread;
            const diffPct = Number.isFinite(cmePx) && cmePx > 0 ? ((r.cme - cmePx) / cmePx) * 100 : NaN;
            const dist = r.kind === 'spot' ? 'база' : `${fmtSigned(diffPct, 1)}%`;
            return `• ${r.name}: CME ${fmtNum(r.cme, 3)} → MOEX ${fmtNum(moexVal, 3)} (${dist})`;
        });
        return `${header}\n${lines.join('\n')}\nКалькулятор: https://investrolog.pro/ng-moex/`;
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

    function renderAll(skipId) {
        syncInputs(skipId);
        renderMeta();
        renderTable();
        renderConverter('cme');
        const copyBtn = $('ngbCopy');
        if (copyBtn) copyBtn.disabled = !isFresh;
    }

    function resetToSnapshot() {
        cmePx = Number(base.cme.settle);
        if (base.moex && Number.isFinite(base.moex.spread)) {
            spread = Number(base.moex.spread);
            moexPx = cmePx + spread;
        } else {
            spread = 0;
            moexPx = cmePx;
        }
        $('ngbConvCme').value = Number.isFinite(cmePx) ? cmePx.toFixed(3) : '';
        renderAll(null);
    }

    function bindEvents() {
        $('ngbSpread').addEventListener('input', e => {
            const v = parseNum(e.target.value);
            if (!Number.isFinite(v)) return;
            spread = v;
            if (Number.isFinite(cmePx)) moexPx = cmePx + spread;
            renderAll('ngbSpread');
        });

        $('ngbCme').addEventListener('input', e => {
            const v = parseNum(e.target.value);
            if (!Number.isFinite(v) || v <= 0) return;
            cmePx = v;
            if (Number.isFinite(moexPx)) spread = moexPx - cmePx;
            renderAll('ngbCme');
        });

        $('ngbMoex').addEventListener('input', e => {
            const v = parseNum(e.target.value);
            if (!Number.isFinite(v) || v <= 0) return;
            moexPx = v;
            if (Number.isFinite(cmePx)) spread = moexPx - cmePx;
            renderAll('ngbMoex');
        });

        document.querySelectorAll('.ngb-nudge').forEach(btn => {
            btn.addEventListener('click', () => {
                const delta = Number(btn.dataset.delta);
                if (!Number.isFinite(delta)) return;
                spread = Math.round((spread + delta) * 1000) / 1000;
                if (Number.isFinite(cmePx)) moexPx = cmePx + spread;
                renderAll(null);
            });
        });

        $('ngbReset').addEventListener('click', resetToSnapshot);
        const copyBtn = $('ngbCopy');
        if (copyBtn) copyBtn.addEventListener('click', copyLevels);
        $('ngbConvCme').addEventListener('input', () => renderConverter('cme'));
        $('ngbConvMoex').addEventListener('input', () => renderConverter('moex'));
    }

    function isSnapshotFresh(json) {
        if (!json || !json.report_date || !json.cme || !Number.isFinite(Number(json.cme.settle))) return false;
        const ts = Date.parse(`${json.report_date}T23:59:59Z`);
        return Number.isFinite(ts) && (Date.now() - ts) <= MAX_AGE_MS;
    }

    async function init() {
        bindEvents();
        resetToSnapshot();
        try {
            const res = await fetch(DATA_URL, { cache: 'no-cache' });
            if (!res.ok) return;
            const json = await res.json();
            if (isSnapshotFresh(json)) {
                base = json;
                isFresh = true;
                resetToSnapshot();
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
