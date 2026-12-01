/* Private section: the options page of a market, for signed-in subscribers.
   The numbers come from the cloud function (scripts/terminal_function.py,
   action `options`), never from the site: this file and the page hold none. */
(function () {
    'use strict';

    // The same function and session as in terminal.js.
    var API = 'https://functions.yandexcloud.net/d4e10a35209hoff21u3p';
    var KEY = 'ms-terminal-session';
    var root = document.getElementById('options');
    if (!root) return;
    var EN = document.documentElement.lang === 'en';
    var HOME = EN ? '/en/terminal/' : '/terminal/';
    var MARKET = root.getAttribute('data-market');

    var MON = EN ? ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'] :
        ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
    var MONF = EN ? ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'] :
        ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
    var G = '<span class="lc">γ</span>';
    var $ = function (id) { return document.getElementById(id); };
    function num(x, d) { return x == null ? '—' : x.toFixed(d).replace('.', EN ? '.' : ',').replace('-', '−'); }
    function sgn(x, d) { return x == null ? '—' : (x > 0 ? '+' : '') + num(x, d); }
    function int(x) { return Math.round(x).toString().replace(/\B(?=(\d{3})+$)/g, EN ? ',' : '\u202f').replace('-', '−'); }
    function sint(x) { return (x > 0 ? '+' : '') + int(x); }
    function p(x) { return x == null ? null : x * 100; }
    function m(x) { return x == null ? null : x / 1e6; }
    function day(d) { var q = d.split('-'); return +q[2] + ' ' + MON[q[1] - 1]; }
    function dayFull(d, year) { var q = d.split('-'); return +q[2] + ' ' + MONF[q[1] - 1] + (year ? ' ' + q[0] : ''); }
    function cls(x) { return x > 0 ? 'up' : x < 0 ? 'dn' : ''; }

    var T = EN ? {
        negGamma: 'negative gamma', posGamma: 'positive gamma', price: 'Price', perSession: 'on the session',
        toPrice: 'to price', prev: 'prev.', mln: 'mln', pct: 'percentile', hv: 'HV 20d', pp: 'pts',
        puts: 'puts', calls: 'calls', k: 'k', putsH: 'Puts', callsH: 'Calls', strike: 'Strike', vs: 'vs',
        outline: 'outline — as of', grew: 'Largest OI increase', fell: 'Largest OI decrease', date: 'Date',
        chPrice: 'Price, Max Pain and γ-flip', chVol: 'ATM IV and HV, %', noFlip: 'not determined',
        flipSide: function (below, by) { return 'price ' + (below ? 'below' : 'above') + ' by ' + by + '%'; },
        verdict: function (L, below) {
            return 'Session of ' + dayFull(L.d, 1) + ', contract ' + L.sym + (L.exp ? ', expiry ' + dayFull(L.exp) : '') + ' (' + L.dte + ' d). ' +
                (L.flip == null ? 'Price ' + num(L.px, 3) : 'Price ' + num(L.px, 3) + (below ? ' is below' : ' is above') + ' the γ-flip ' + num(L.flip, 2)) +
                ', Net GEX is ' + (L.gex < 0 ? 'negative' : 'positive') + '.' +
                (L.em == null ? '' : ' Expected move to expiry ±' + num(L.em, 2) + ' (' + num(L.lo, 2) + '–' + num(L.hi, 2) + ').');
        },
        note: function (since) { return 'Percentiles use the front contract history since ' + dayFull(since, 1) + '.'; }
    } : {
        negGamma: 'отрицательная гамма', posGamma: 'положительная гамма', price: 'Цена', perSession: 'за сессию',
        toPrice: 'к цене', prev: 'пред.', mln: 'млн', pct: 'перцентиль', hv: 'HV 20 дн.', pp: 'п.п.',
        puts: 'путы', calls: 'коллы', k: 'тыс.', putsH: 'Путы', callsH: 'Коллы', strike: 'Страйк', vs: 'против',
        outline: 'контур — было', grew: 'Наибольший прирост OI', fell: 'Наибольшее снижение OI', date: 'Дата',
        chPrice: 'Цена, Max Pain и γ-flip', chVol: 'ATM IV и HV, %', noFlip: 'не определён',
        flipSide: function (below, by) { return 'цена ' + (below ? 'ниже' : 'выше') + ' на ' + by + '%'; },
        verdict: function (L, below) {
            return 'Сессия ' + dayFull(L.d, 1) + ', контракт ' + L.sym + (L.exp ? ', экспирация ' + dayFull(L.exp) : '') + ' (' + L.dte + ' дн.). ' +
                (L.flip == null ? 'Цена ' + num(L.px, 3) : 'Цена ' + num(L.px, 3) + (below ? ' ниже' : ' выше') + ' γ-flip ' + num(L.flip, 2)) +
                ', Net GEX ' + (L.gex < 0 ? 'отрицательный' : 'положительный') + '.' +
                (L.em == null ? '' : ' Ожидаемый ход до экспирации ±' + num(L.em, 2) + ' (' + num(L.lo, 2) + '–' + num(L.hi, 2) + ').');
        },
        note: function (since) { return 'Перцентили — по истории ближнего контракта с ' + dayFull(since, 1) + '.'; }
    };

    function session(clear) {
        try {
            if (clear) localStorage.removeItem(KEY); else return localStorage.getItem(KEY);
        } catch (e) { /* private mode */ }
        return null;
    }

    function load() {
        var token = session();
        // Without a session there is nothing to show: the sign-in page explains how to get one.
        if (!token) return location.replace(HOME);
        root.setAttribute('data-state', 'loading');
        fetch(API + '?action=options', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ session: token, market: MARKET }),
            referrerPolicy: 'no-referrer'
        }).then(function (response) {
            if (!response.ok) throw new Error('unavailable');
            return response.json();
        }).then(function (answer) {
            if (answer.result === 'expired') session(true);
            // An ended subscription or session: the sign-in page says what happened.
            if (answer.result !== 'ok' || !answer.access.active) return location.replace(HOME);
            var until = new Date(answer.access.expires_at);
            $('od-until').textContent = isNaN(until) ? '' : EN ?
                until.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) :
                until.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' });
            if (!answer.data || !answer.data.days || answer.data.days.length < 2) return root.setAttribute('data-state', 'empty');
            root.setAttribute('data-state', 'ok');
            render(answer.data);
        }).catch(function () { root.setAttribute('data-state', 'down'); });
    }

    root.addEventListener('click', function (event) {
        if (event.target.closest('[data-retry]')) load();
    });

    var redraw = null, timer;
    window.addEventListener('resize', function () { clearTimeout(timer); timer = setTimeout(function () { if (redraw) redraw(); }, 150); });

    function render(data) {
        var days = data.days, L = days[days.length - 1], P = days[days.length - 2];
        var below = L.flip != null && L.px < L.flip;

        $('od-regime').textContent = L.gex < 0 ? T.negGamma : T.posGamma;
        $('od-verdict').textContent = T.verdict(L, below);

        var kpis = [
            [T.price, num(L.px, 3), (L.sym === P.sym ? '<b class="' + cls(L.px - P.px) + '">' + sgn((L.px / P.px - 1) * 100, 1) + '%</b> ' + T.perSession : L.sym)],
            ['Max Pain', num(L.mp, 2), sgn((L.mp / L.px - 1) * 100, 1) + '% ' + T.toPrice + ' · ' + T.prev + ' ' + num(P.mp, 2)],
            [G + '-flip', num(L.flip, 2), L.flip == null ? T.noFlip : T.flipSide(below, num(Math.abs(L.px / L.flip - 1) * 100, 1))],
            ['Net GEX', '<b class="' + cls(L.gex) + '">' + num(m(L.gex), 1) + '</b> ' + T.mln, T.prev + ' ' + num(m(P.gex), 1) + ' ' + T.mln],
            ['ATM IV', num(p(L.iv), 1) + '%', T.pct + ' ' + L.iv_pct + ' · ' + T.prev + ' ' + num(p(P.iv), 1) + '%'],
            [T.hv, L.hv == null ? '—' : num(p(L.hv), 1) + '%', L.hv == null ? '' : 'IV − HV ' + sgn(p(L.iv - L.hv), 1) + ' ' + T.pp],
            ['RR 25Δ', sgn(p(L.rr), 1), T.pct + ' ' + (L.rr_pct == null ? '—' : L.rr_pct) + ' · ' + T.prev + ' ' + sgn(p(P.rr), 1)],
            ['Put/Call OI', num(L.pc, 2), T.puts + ' ' + int(L.poi / 1e3) + ' ' + T.k + ' · ' + T.calls + ' ' + int(L.coi / 1e3) + ' ' + T.k]
        ];
        $('od-kpis').innerHTML = kpis.map(function (k) {
            return '<div class="od-kpi"><span>' + k[0] + '</span><strong>' + k[1] + '</strong><em>' + k[2] + '</em></div>';
        }).join('');

        /* ── Charts ── */
        var CH = [
            { wide: 1, title: T.chPrice, h: 250, d: 2, lines: [['px', 'c-px', T.price], ['mp', 'c-mp', 'Max Pain'], ['flip', 'c-flip', 'γ-flip', 1]] },
            { wide: 1, title: 'Net GEX, ' + T.mln, h: 150, d: 0, bars: 'gex', k: 1e-6, zero: 1 },
            { title: T.chVol, h: 190, d: 0, k: 100, lines: [['iv', 'c-iv', 'ATM IV'], ['hv', 'c-hv', T.hv, 1]] },
            { title: 'Risk Reversal 25Δ, ' + T.pp, h: 190, d: 0, k: 100, zero: 1, lines: [['rr', 'c-rr', 'RR 25Δ']] }
        ];
        var range = 66, view = days, cursors = [], at = -1;
        // One session under the cursor of every chart; -1 puts the last one back.
        function point(i) {
            at = i;
            cursors.forEach(function (q) { if (i >= 0) { q.cur.setAttribute('x1', q.X(i)); q.cur.setAttribute('x2', q.X(i)); } q.cur.style.opacity = i < 0 ? 0 : 1; });
            readout(i < 0 ? L : view[i]);
            // For a screen reader the charts are one slider over the sessions.
            var box = $('od-charts');
            box.setAttribute('aria-valuemax', view.length - 1);
            box.setAttribute('aria-valuenow', i < 0 ? view.length - 1 : i);
            box.setAttribute('aria-valuetext', $('od-readout').textContent);
        }
        function readout(x) {
            $('od-readout').innerHTML = '<b>' + day(x.d) + '</b> · ' + x.sym + ' · ' + T.price.toLowerCase() + ' <b>' + num(x.px, 3) + '</b> · Max Pain <b>' + num(x.mp, 2) +
                '</b> · γ-flip <b>' + num(x.flip, 2) + '</b> · Net GEX <b>' + num(m(x.gex), 1) + '</b> · IV <b>' + num(p(x.iv), 1) +
                '%</b> · HV <b>' + (x.hv == null ? '—' : num(p(x.hv), 1) + '%') + '</b> · RR <b>' + sgn(p(x.rr), 1) + '</b>';
        }
        function draw() {
            view = range ? days.slice(-range) : days;
            var box = $('od-charts'); box.innerHTML = ''; cursors = []; at = -1;
            CH.forEach(function (c) {
                var el = document.createElement('div');
                el.className = 'od-chart' + (c.wide ? ' wide' : '');
                var legend = (c.lines || []).length > 1 ? '<div>' + c.lines.map(function (l) {
                    return '<span class="' + l[1] + '"><i' + (l[3] ? ' class="dash"' : '') + '></i>' + l[2] + '</span>';
                }).join('') + '</div>' : '';
                el.innerHTML = '<div class="od-ch"><span>' + c.title.replace('γ', G) + '</span>' + legend + '</div>';
                box.appendChild(el);
                var W = el.clientWidth - parseFloat(getComputedStyle(el).paddingLeft) * 2, H = W < 420 ? Math.round(c.h * 0.8) : c.h;
                var mL = 2, mR = 40, mT = 14, mB = 18, k = c.k || 1, n = view.length;
                var keys = c.bars ? [c.bars] : c.lines.map(function (l) { return l[0]; }), vals = [];
                view.forEach(function (x) { keys.forEach(function (key) { if (x[key] != null) vals.push(x[key] * k); }); });
                var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
                if (c.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
                var pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
                var X = function (i) { return mL + (W - mL - mR) * (n > 1 ? i / (n - 1) : 0.5); };
                var Y = function (v) { return mT + (H - mT - mB) * (1 - (v - lo) / (hi - lo)); };
                var s = '';
                for (var g = 0; g <= 3; g++) {
                    var v = lo + (hi - lo) * g / 3;
                    s += '<line class="grid" x1="' + mL + '" x2="' + (W - mR) + '" y1="' + Y(v) + '" y2="' + Y(v) + '"/>' +
                        '<text x="' + (W - mR + 6) + '" y="' + (Y(v) + 3) + '">' + num(v, c.d) + '</text>';
                }
                if (c.zero) s += '<line x1="' + mL + '" x2="' + (W - mR) + '" y1="' + Y(0) + '" y2="' + Y(0) + '" stroke="var(--text-secondary)" stroke-width="1"/>';
                view.forEach(function (x, i) {
                    if (i && x.sym !== view[i - 1].sym) {
                        s += '<line class="roll" x1="' + X(i) + '" x2="' + X(i) + '" y1="' + mT + '" y2="' + (H - mB) + '"/>';
                        if (c.wide && c.lines && X(i) < W - mR - 46) s += '<text x="' + (X(i) + 4) + '" y="' + (mT + 2) + '">' + x.sym + '</text>';
                    }
                });
                var step = Math.max(1, Math.ceil(n / (W < 420 ? 4 : c.wide ? 9 : 5)));
                for (var t = n - 1; t >= 0; t -= step) s += '<text text-anchor="' + (t === n - 1 ? 'end' : 'middle') + '" x="' + X(t) + '" y="' + (H - 4) + '">' + day(view[t].d) + '</text>';
                if (c.bars) {
                    var bw = Math.max(1.5, (W - mL - mR) / n * 0.62);
                    view.forEach(function (x, i) {
                        if (x[c.bars] == null) return;
                        var y = Y(x[c.bars] * k), y0 = Y(0);
                        s += '<rect x="' + (X(i) - bw / 2) + '" y="' + Math.min(y, y0) + '" width="' + bw + '" height="' + Math.max(1, Math.abs(y - y0)) +
                            '" fill="var(--' + (x[c.bars] < 0 ? 'bear' : 'bull') + ')" opacity="0.8"/>';
                    });
                } else c.lines.forEach(function (l) {
                    var d = '', pen = 0;
                    view.forEach(function (x, i) {
                        if (x[l[0]] == null) { pen = 0; return; }
                        d += (pen ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(x[l[0]] * k).toFixed(1); pen = 1;
                    });
                    s += '<path class="' + l[1] + '" d="' + d + '" fill="none" stroke="currentColor" stroke-width="' + (l[3] ? 1.2 : 1.6) + '"' +
                        (l[3] ? ' stroke-dasharray="4 3"' : '') + ' stroke-linejoin="round"/>';
                });
                s += '<line class="cur" y1="' + mT + '" y2="' + (H - mB) + '"/>';
                el.insertAdjacentHTML('beforeend', '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '">' + s + '</svg>');
                var svg = el.querySelector('svg'), cur = svg.querySelector('.cur');
                cursors.push({ cur: cur, X: X });
                function move(e) {
                    var r = svg.getBoundingClientRect(), px = (e.touches ? e.touches[0].clientX : e.clientX) - r.left;
                    var i = Math.max(0, Math.min(n - 1, Math.round((px - mL) / (W - mL - mR) * (n - 1))));
                    point(i);
                }
                svg.addEventListener('mousemove', move); svg.addEventListener('touchmove', move, { passive: true });
                svg.addEventListener('mouseleave', function () { point(-1); });
            });
            point(-1);
        }
        $('od-range').addEventListener('click', function (e) {
            if (!e.target.dataset.n) return;
            range = +e.target.dataset.n;
            [].forEach.call(this.children, function (b) { b.classList.toggle('on', b === e.target); });
            draw();
        });
        // The same reading from the keyboard: arrows walk the sessions, Escape returns to the last one.
        $('od-charts').addEventListener('keydown', function (e) {
            var step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[e.key], n = view.length;
            if (e.key === 'Escape') return point(-1);
            if (e.key === 'Home' || e.key === 'End') point(e.key === 'Home' ? 0 : n - 1);
            else if (step) point(Math.max(0, Math.min(n - 1, (at < 0 ? n - 1 : at) + step)));
            else return;
            e.preventDefault();
        });
        $('od-charts').addEventListener('blur', function () { point(-1); });
        redraw = draw;
        draw();

        /* ── Strike ladder ── */
        var dates = Object.keys(data.profile).sort(), selA = $('od-a'), selB = $('od-b');
        dates.slice().reverse().forEach(function (d) { selA.add(new Option(day(d), d)); selB.add(new Option(day(d), d)); });
        selA.value = dates[dates.length - 1]; selB.value = dates[Math.max(0, dates.length - 6)];
        function ladder() {
            var a = data.profile[selA.value], b = data.profile[selB.value] || {}, D = (data.marks || {})[selA.value] || L;
            var ks = Object.keys(a).map(Number).filter(function (k) {
                return k >= D.lo - 0.2 && k <= D.hi + 0.2 && Math.abs(k * 20 - Math.round(k * 20)) < 1e-6;
            }).sort(function (x, y) { return y - x; });
            if (ks.length > 34) ks = ks.filter(function (k) { return Math.abs(k * 10 - Math.round(k * 10)) < 1e-6 || Math.abs(k - D.px) < 0.45; });
            var get = function (o, k) { return o[String(k)] || o[k.toString()] || [0, 0, 0, 0]; };
            var max = 1; ks.forEach(function (k) { var x = get(a, k), y = get(b, k); max = Math.max(max, x[0], x[1], y[0], y[1]); });
            var tags = [[D.mp, 'Max Pain ' + num(D.mp, 2), ''], [D.flip, G + '-flip ' + num(D.flip, 2), ''], [D.px, T.price + ' ' + num(D.px, 3), ' px']]
                .filter(function (t) { return t[0] != null; }).sort(function (x, y) { return y[0] - x[0]; });
            var h = '<div class="od-lrow hd"><span class="d l">Δ</span><span style="text-align:right">' + T.putsH + '</span><span class="k">' + T.strike + '</span><span>' + T.callsH + '</span><span class="d">Δ</span></div>';
            ks.forEach(function (k) {
                while (tags.length && tags[0][0] >= k - 1e-9) { var t = tags.shift(); h += '<div class="od-tag' + t[2] + '">' + t[1] + '</div>'; }
                var x = get(a, k), y = get(b, k), dc = x[0] - y[0], dp = x[1] - y[1];
                h += '<div class="od-lrow"><span class="d l ' + cls(dp) + '">' + (dp ? sint(dp) : '') + '</span>' +
                    '<span class="od-bar p"><b style="width:' + (x[1] / max * 100) + '%"></b><b class="was" style="width:' + (y[1] / max * 100) + '%"></b></span>' +
                    '<span class="k">' + num(k, 2) + '</span>' +
                    '<span class="od-bar c"><b style="width:' + (x[0] / max * 100) + '%"></b><b class="was" style="width:' + (y[0] / max * 100) + '%"></b></span>' +
                    '<span class="d ' + cls(dc) + '">' + (dc ? sint(dc) : '') + '</span></div>';
            });
            $('od-ladder').innerHTML = h;
            var tot = [0, 0, 0, 0], ch = [];
            // A strike that is on one of the two dates only has gone to zero or come from it.
            Object.keys(a).concat(Object.keys(b).filter(function (k) { return !a[k]; })).forEach(function (k) {
                var x = a[k] || [0, 0], y = b[k] || [0, 0];
                tot[0] += x[0]; tot[1] += x[1]; tot[2] += x[0] - y[0]; tot[3] += x[1] - y[1];
                ch.push([+k, 'Call', x[0] - y[0]], [+k, 'Put', x[1] - y[1]]);
            });
            $('od-prof-sub').innerHTML = data.sym + ' · ' + day(selA.value) + ' ' + T.vs + ' ' + day(selB.value) + ' · ' + T.calls + ' ' + int(tot[0]) + ' (<b class="' + cls(tot[2]) + '">' + sint(tot[2]) +
                '</b>) · ' + T.puts + ' ' + int(tot[1]) + ' (<b class="' + cls(tot[3]) + '">' + sint(tot[3]) + '</b>) · ' + T.outline + ' ' + day(selB.value);
            ch.sort(function (x, y) { return y[2] - x[2]; });
            var row = function (c) { return '<p><b>' + num(c[0], 2) + ' ' + c[1] + '</b><b class="' + cls(c[2]) + '">' + sint(c[2]) + '</b></p>'; };
            $('od-moves').innerHTML = '<div><span>' + T.grew + '</span>' + ch.filter(function (c) { return c[2] > 0; }).slice(0, 5).map(row).join('') + '</div>' +
                '<div><span>' + T.fell + '</span>' + ch.filter(function (c) { return c[2] < 0; }).slice(-5).reverse().map(row).join('') + '</div>';
        }
        selA.onchange = selB.onchange = ladder; ladder();

        /* ── Table ── */
        var head = [T.date, T.price, 'Max Pain', G + '-flip', 'Net GEX, ' + T.mln, 'ATM IV', 'HV', 'RR 25Δ', 'P/C OI'];
        $('od-table').innerHTML = '<tr>' + head.map(function (x) { return '<th>' + x + '</th>'; }).join('') + '</tr>' +
            days.slice(-10).reverse().map(function (x) {
                return '<tr><td>' + day(x.d) + '<small>' + x.sym + '</small></td><td>' + num(x.px, 3) + '</td><td>' + num(x.mp, 2) + '</td><td>' + num(x.flip, 2) +
                    '</td><td class="' + cls(x.gex) + '">' + num(m(x.gex), 1) + '</td><td>' + num(p(x.iv), 1) + '%</td><td>' + (x.hv == null ? '—' : num(p(x.hv), 1) + '%') +
                    '</td><td>' + sgn(p(x.rr), 1) + '</td><td>' + num(x.pc, 2) + '</td></tr>';
            }).join('');
        $('od-since').textContent = T.note(data.since || days[0].d);
    }

    // A page restored by Back after signing out still holds the numbers: ask again.
    window.addEventListener('pageshow', function (event) { if (event.persisted) location.reload(); });

    load();
})();
