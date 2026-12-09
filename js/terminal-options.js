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
    // Price and level decimals, and the strike step of the ladder, differ by market.
    // name: [RU, EN]; pd: price decimals; kd: decimals of strikes and levels; step: ladder step.
    var MARKETS = {
        NG: { name: ['Нат газ', 'Natural gas'], pd: 3, kd: 2, step: 0.05 },
        CL: { name: ['Нефть', 'Crude oil'], pd: 2, kd: 2, step: 0.5 },
        GC: { name: ['Золото', 'Gold'], pd: 1, kd: 0, step: 5 },
        SI: { name: ['Серебро', 'Silver'], pd: 3, kd: 2, step: 0.25 },
        CC: { name: ['Какао', 'Cocoa'], venue: 'ICE', pd: 0, kd: 0, step: 50 },
        KC: { name: ['Кофе', 'Coffee'], venue: 'ICE', pd: 2, kd: 1, step: 2.5 }
    };
    // The market is in the address, ?m=CL; without a known code the page is the overview of all of them.
    var MARKET = (/[?&]m=([A-Z]{2})(&|$)/.exec(location.search) || [])[1];
    var ALL = !MARKETS[MARKET];
    if (ALL) MARKET = 'ALL';
    var M = MARKETS[MARKET] || { name: ['Обзор', 'Overview'] }, PD = M.pd, KD = M.kd;
    var LADDER_ROWS = 34;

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

    // Open interest of a thin market is shown in contracts, not in rounded thousands.
    function oi(x, thin) { return thin ? int(x) : int(x / 1e3) + ' ' + T.k; }

    var T = EN ? {
        d1: 'day', d5: 'week', pctS: 'pctl', pctOf: function (n) { return 'Share of ' + n + ' sessions at or below the current value'; },
        cheap: 'cheaper than the actual move', rich: 'dearer than the actual move', rrPuts: 'puts dearer than calls', rrCalls: 'calls dearer than puts', byVol: 'volume', byOi: 'by OI', byPrem: 'premium', chPrem: 'Premium turnover out of the money, ', usd: ['thous. $', 'mln $'], cp: ['calls', 'puts'], prem: 'premium',
        roll: function (sym, v) { return '<b>' + v + '%</b> of the open interest of the two contracts is already in ' + sym; }, rollD: ['day', 'week'],
        termH: 'IV by contract', tBack: ['Backwardation', 'The near contract is dearer: the market prices a move soon.'], tCont: ['Contango', 'The far contracts are dearer: a calm near term.'],
        tFlat: ['Flat curve', 'The contracts are priced alike.'], tMixed: ['Mixed curve', 'The middle contract stands apart from the other two.'],
        tGap: function (a, b, x) { return a + ' − ' + b + ': ' + x + ' pts.'; }, smSides: ['‹ puts', 'calls ›'], smH: function (c) { return 'IV smile · ' + c; }, smPut: ['Skew to puts', 'Protection against a fall costs more than a bet on a rise.'], smCall: ['Skew to calls', 'A bet on a rise costs more than protection against a fall.'], smFlat: ['Symmetric', 'Puts and calls at an equal distance cost the same.'], smGap: function (a, b) { return '25Δ call − put: ' + a + ' pts. 10Δ wings: ' + b + ' pts to ATM.'; }, tWas: function (x) { return 'A week ago: ' + x + '.'; },
        negGamma: 'negative gamma', posGamma: 'positive gamma', price: 'Price', perSession: 'on the session',
        toPrice: 'to price', prev: 'prev.', mln: 'mln', pct: 'percentile', hv: 'HV 20d', pp: 'pts',
        puts: 'puts', calls: 'calls', k: 'k', putsH: 'Puts', callsH: 'Calls', strike: 'Strike', vs: 'vs',
        skHint: 'Click a row for the history of the strike', skN: 'sessions', skPeak: 'peak', skClose: 'Close', skOi: 'Open interest', skVol: 'Volume per session', skNote: 'Solid line — {a}, dashed — {b}: the two dates chosen above. The figures are the interest on {a} and its change since {b}.',
        emLo: 'Range low', emHi: 'Range high', cw: 'Call wall', pw: 'Put wall', lvNote: 'distance from the price', volIn: 'thin strip — volume of', outline: 'bright end — added, outline — as of', grew: 'Largest OI increase', fell: 'Largest OI decrease', date: 'Date',
        chPrice: 'Price, Max Pain and γ-flip', chVol: 'ATM IV and HV, %', next: 'next contract', modes: ['OI', 'GEX', 'Volume'], dte: 'd', gexH: 'mln', was: 'was', walls: 'walls', vol: 'session volume', contract: 'Contract: the share is of the open interest of the two contracts', view: 'What the ladder shows', term: function (x) { return ' Front-contract IV is ' + num(Math.abs(x), 1) + ' pts ' + (x > 0 ? 'above' : 'below') + ' the next one.'; }, noFlip: 'not determined',
        ov: {
            short: 'short', long: 'long', asOf: 'as of', market: 'Market', gamma: 'Gamma', scaleH: 'Price in the range', scaleC: 'Range', flipC: G + '-flip', flipH: 'to ' + G + '-flip', mpH: 'to Max Pain',
            oiH: 'ΔOI calls / puts', pc: 'pct', shortS: 'Short gamma', hotS: 'IV near the highs of its history (percentile)',
            skewS: 'RR at the edge of its history', calm: 'No market stands out by gamma, IV or skew.',
            session: function (d) { return 'Session of ' + d + '.'; },
            sessions: function (a, b) { return 'Percentiles use ' + (a === b ? a : a + '–' + b) + ' sessions of history.'; }
        },
        flipSide: function (below, by) { return 'price ' + (below ? 'below' : 'above') + ' by ' + by + '%'; },
        verdict: function (L, below) {
            return 'Session of ' + dayFull(L.d, 1) + ', contract ' + L.sym + (L.exp ? ', expiry ' + dayFull(L.exp) : '') + ' (' + L.dte + ' d). ' +
                (L.flip == null ? 'Price ' + num(L.px, PD) : 'Price ' + num(L.px, PD) + (below ? ' is below' : ' is above') + ' the γ-flip ' + num(L.flip, KD)) +
                ', Net GEX is ' + (L.gex < 0 ? 'negative' : 'positive') + '.' +
                (L.em == null ? '' : ' Expected move to expiry ±' + num(L.em, KD) + ' (' + num(L.lo, KD) + '–' + num(L.hi, KD) + ').');
        },
        note: function (since) { return 'Percentiles use the front contract history since ' + dayFull(since, 1) + '.'; }
    } : {
        d1: 'день', d5: 'неделя', pctS: 'перц.', pctOf: function (n) { return 'Доля из ' + n + ' сессий со значением не выше текущего'; },
        cheap: 'дешевле фактического движения', rich: 'дороже фактического движения', rrPuts: 'путы дороже коллов', rrCalls: 'коллы дороже путов', byVol: 'объём', byOi: 'по интересу', byPrem: 'премия', chPrem: 'Оборот премии вне денег, ', usd: ['тыс. $', 'млн $'], cp: ['коллы', 'путы'], prem: 'премия',
        roll: function (sym, v) { return '<b>' + v + '%</b> открытого интереса двух контрактов уже в ' + sym; }, rollD: ['день', 'неделя'],
        termH: 'IV по контрактам', tBack: ['Backwardation', 'Ближний контракт дороже: рынок закладывает движение в ближайшие недели.'], tCont: ['Contango', 'Дальние контракты дороже: ближайшие недели оцениваются спокойнее.'],
        tFlat: ['Ровная кривая', 'Контракты оценены одинаково.'], tMixed: ['Смешанная кривая', 'Средний контракт выбивается из двух других.'],
        tGap: function (a, b, x) { return a + ' − ' + b + ': ' + x + ' п.п.'; }, smSides: ['‹ путы', 'коллы ›'], smH: function (c) { return 'Улыбка IV · ' + c; }, smPut: ['Перекос в путы', 'Защита от падения стоит дороже ставки на рост.'], smCall: ['Перекос в коллы', 'Ставка на рост стоит дороже защиты от падения.'], smFlat: ['Симметричная', 'Путы и коллы на равном удалении стоят одинаково.'], smGap: function (a, b) { return '25Δ колл − пут: ' + a + ' п.п. Крылья 10Δ: ' + b + ' п.п. к ATM.'; }, tWas: function (x) { return 'Неделю назад: ' + x + '.'; },
        negGamma: 'отрицательная гамма', posGamma: 'положительная гамма', price: 'Цена', perSession: 'за сессию',
        toPrice: 'к цене', prev: 'пред.', mln: 'млн', pct: 'перцентиль', hv: 'HV 20 дн.', pp: 'п.п.',
        puts: 'путы', calls: 'коллы', k: 'тыс.', putsH: 'Путы', callsH: 'Коллы', strike: 'Страйк', vs: 'против',
        skHint: 'Нажмите на строку — история страйка', skN: 'сессий', skPeak: 'максимум', skClose: 'Закрыть', skOi: 'Открытый интерес', skVol: 'Объём за сессию', skNote: 'Сплошная линия — {a}, пунктир — {b}: две даты, выбранные выше. Числа в строке — интерес на {a} и изменение с {b}.',
        emLo: 'Низ диапазона', emHi: 'Верх диапазона', cw: 'Стена коллов', pw: 'Стена путов', lvNote: 'расстояние от цены', volIn: 'тонкая полоска — объём за', outline: 'яркий край — прирост, контур — было', grew: 'Наибольший прирост OI', fell: 'Наибольшее снижение OI', date: 'Дата',
        chPrice: 'Цена, Max Pain и γ-flip', chVol: 'ATM IV и HV, %', next: 'след. контракт', modes: ['Интерес', 'GEX', 'Объём'], dte: 'дн.', gexH: 'млн', was: 'было', walls: 'стены', vol: 'объём за сессию', contract: 'Контракт: доля — от открытого интереса двух контрактов', view: 'Что показывает лестница', term: function (x) { return ' Ближний контракт по IV ' + (x > 0 ? 'дороже' : 'дешевле') + ' следующего на ' + num(Math.abs(x), 1) + ' п.п.'; }, noFlip: 'не определён',
        ov: {
            short: 'короткая', long: 'длинная', asOf: 'на', market: 'Рынок', gamma: 'Гамма', scaleH: 'Цена в диапазоне', scaleC: 'Диапазон', flipC: G + '-flip', flipH: 'до ' + G + '-flip', mpH: 'до Max Pain',
            oiH: 'ΔOI коллы / путы', pc: 'перц.', shortS: 'Короткая гамма', hotS: 'IV у максимумов истории (перцентиль)',
            skewS: 'Перекос RR у края истории', calm: 'Ни один рынок не выделяется по гамме, IV или перекосу.',
            session: function (d) { return 'Сессия ' + d + '.'; },
            sessions: function (a, b) { return 'Перцентили — по ' + (a === b ? a : a + '–' + b) + ' сессиям истории.'; }
        },
        flipSide: function (below, by) { return 'цена ' + (below ? 'ниже' : 'выше') + ' на ' + by + '%'; },
        verdict: function (L, below) {
            return 'Сессия ' + dayFull(L.d, 1) + ', контракт ' + L.sym + (L.exp ? ', экспирация ' + dayFull(L.exp) : '') + ' (' + L.dte + ' дн.). ' +
                (L.flip == null ? 'Цена ' + num(L.px, PD) : 'Цена ' + num(L.px, PD) + (below ? ' ниже' : ' выше') + ' γ-flip ' + num(L.flip, KD)) +
                ', Net GEX ' + (L.gex < 0 ? 'отрицательный' : 'положительный') + '.' +
                (L.em == null ? '' : ' Ожидаемый ход до экспирации ±' + num(L.em, KD) + ' (' + num(L.lo, KD) + '–' + num(L.hi, KD) + ').');
        },
        note: function (since) { return 'Перцентили — по истории ближнего контракта с ' + dayFull(since, 1) + '.'; }
    };

    var NAME = M.name[EN ? 1 : 0], NAME0 = EN ? 'Overview' : 'Обзор';
    document.title = NAME + (ALL ? ': ' : ' (' + MARKET + '): ') + document.title.charAt(0).toLowerCase() + document.title.slice(1);
    if (!ALL) $('od-kicker').textContent = MARKET + ' · ' + $('od-kicker').textContent;
    $('od-name').textContent = ALL ? $('od-name').textContent + ': ' + NAME.toLowerCase() : NAME + ': ' + $('od-name').textContent.toLowerCase();
    $('od-venue').textContent = M.venue || 'CME';
    $('od-markets').innerHTML = '<a' + (ALL ? ' class="on" aria-current="page"' : '') + ' href="' + location.pathname + '">' + NAME0 + '</a>' + Object.keys(MARKETS).map(function (code) {
        return '<a' + (code === MARKET ? ' class="on" aria-current="page"' : '') + ' href="?m=' + code + '" title="' +
            MARKETS[code].name[EN ? 1 : 0] + '">' + code + '</a>';
    }).join('');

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
            // A market the function does not serve yet: the page is ahead of the function.
            // For the overview that means the first market, as before the overview existed.
            if (answer.result === 'unknown') return ALL ? location.replace('?m=NG') : root.setAttribute('data-state', 'empty');
            // The day's requests are used up: the sign-in is fine, the data comes back tomorrow.
            if (answer.result === 'limit') return root.setAttribute('data-state', 'limit');
            // An ended subscription or session: the sign-in page asks again and says what happened.
            if (answer.result !== 'ok' || !answer.access.active) return location.replace(HOME);
            var until = new Date(answer.access.expires_at);
            $('od-until').textContent = isNaN(until) ? '' : EN ?
                until.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) :
                until.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' });
            var days = isNaN(until) ? 0 : Math.ceil((until - Date.now()) / 86400000);
            if (days > 0 && days <= 7) {
                $('od-left').querySelector('b').textContent = EN ?
                    days + (days === 1 ? ' day left' : ' days left') : 'осталось ' + days + ' дн.';
                $('od-left').hidden = false;
                root.setAttribute('data-soon', '');
            }
            if (ALL) {
                var rows = ((answer.data || {}).markets || []).filter(function (r) { return MARKETS[r.t] && r.px; });
                if (!rows.length) return root.setAttribute('data-state', 'empty');
                root.setAttribute('data-state', 'ov');
                return overview(rows);
            }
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

    // The overview: a row per market on wide screens, a card on narrow ones.
    function overview(rows) {
        var O = T.ov, short = [], hot = [], skew = [], latest = '', ns = [];
        rows.forEach(function (r) { if (r.d > latest) latest = r.d; });
        var pct = function (v) { return v == null ? '' : '<span class="ov-pct"><i style="width:' + v + '%"></i></span>' + v; };
        var table = '', cards = '';
        rows.forEach(function (r) {
            var K = MARKETS[r.t], name = K.name[EN ? 1 : 0], neg = r.gex < 0;
            var pts = [r.px, r.mp, r.flip, r.lo, r.hi].filter(function (v) { return v != null; });
            var lo = Math.min.apply(null, pts), hi = Math.max.apply(null, pts), pad = (hi - lo) * 0.06 || 1;
            var X = function (v) { return ((v - lo + pad) / (hi - lo + 2 * pad) * 100).toFixed(1); };
            var scale = '<span class="ov-sc" role="img" aria-label="' + O.scaleH + '">' +
                (r.lo == null || r.hi == null ? '' : '<i class="band" style="left:' + X(r.lo) + '%;width:' + (X(r.hi) - X(r.lo)) + '%"></i>') +
                (r.flip == null ? '' : '<i class="fl" style="left:' + X(r.flip) + '%"></i>') +
                (r.mp == null ? '' : '<i class="mp" style="left:' + X(r.mp) + '%"></i>') +
                '<i class="px" style="left:' + X(r.px) + '%"></i></span>';
            var to = function (v) { return v == null ? '—' : sgn((v / r.px - 1) * 100, 1) + '%'; };
            // A session held back by the exchange is older than the others: its date is marked.
            var sub = r.sym + ' · ' + r.dte + ' ' + T.dte + ' · <span' + (r.d < latest ? ' class="old"' : '') + '>' + day(r.d) + '</span>';
            var chip = r.gex == null ? '' : '<span class="ov-chip ' + (neg ? 'dn' : 'up') + '">' + (neg ? O.short : O.long) + '</span>';
            var gex = r.gex == null ? '' : '<b class="' + cls(r.gex) + '">' + sgn(m(r.gex), 1) + '</b> ' + T.mln;
            var chg = r.chg == null ? '' : '<b class="' + cls(r.chg) + '">' + sgn(p(r.chg), 1) + '%</b>';
            var iv = num(p(r.iv), 1) + '%', ivhv = r.hv == null ? '—' : sgn(p(r.iv - r.hv), 1), rr = sgn(p(r.rr), 1);
            var d1 = function (v) { return v == null ? '—' : '<b class="' + cls(v) + '">' + sint(v) + '</b>'; };
            var doi = d1(r.dcoi) + ' / ' + d1(r.dpoi);
            // The verdict is dated by the latest session: a market behind it is named with its own date.
            var said = name + (r.d < latest ? ' ' + O.asOf + ' ' + day(r.d) : '');
            if (neg) short.push(said);
            if (r.iv_pct >= 85) hot.push(said + ' (' + r.iv_pct + ')');
            if (r.rr_pct != null && (r.rr_pct >= 90 || r.rr_pct <= 10)) skew.push(said + ' (' + (r.rr_pct >= 90 ? T.calls : T.puts) + ')');
            if (r.n) ns.push(r.n);
            var href = ' href="?m=' + r.t + '"';
            table += '<a class="ov-row"' + href + '><span class="nm"><b>' + name + '</b><small>' + sub + '</small></span>' +
                '<span>' + num(r.px, K.pd) + '<small>' + chg + '</small></span><span>' + chip + '<small>' + gex + '</small></span>' +
                '<span class="sc">' + scale + '</span><span>' + to(r.flip) + '<small>' + (r.flip == null ? '' : num(r.flip, K.kd)) + '</small></span>' +
                '<span>' + to(r.mp) + '<small>' + (r.mp == null ? '' : num(r.mp, K.kd)) + '</small></span>' +
                '<span>' + iv + '<small>' + pct(r.iv_pct) + '</small></span><span>' + ivhv + '</span>' +
                '<span>' + rr + '<small>' + pct(r.rr_pct) + '</small></span><span>' + doi + '</span></a>';
            var cell = function (label, value) { return '<div><dt>' + label + '</dt><dd>' + value + '</dd></div>'; };
            var perc = function (v) { return v == null ? '' : ' <small>' + O.pc + ' ' + v + '</small>'; };
            cards += '<a class="ov-card"' + href + '><div class="h"><span class="nm"><b>' + name + '</b><small>' + sub + '</small></span>' +
                '<span class="r">' + num(r.px, K.pd) + ' ' + chg + '</span></div><div class="g">' + chip + '<small>Net GEX ' + gex + '</small></div>' + scale +
                '<dl>' + cell(O.flipH, to(r.flip)) + cell(O.mpH, to(r.mp)) + cell('ATM IV', iv + perc(r.iv_pct)) +
                cell('IV − HV', ivhv) + cell('RR 25Δ', rr + perc(r.rr_pct)) + cell(O.oiH, doi) + '</dl></a>';
        });
        var lines = [];
        if (short.length) lines.push(O.shortS + ': ' + short.join(', ') + '.');
        if (hot.length) lines.push(O.hotS + ': ' + hot.join(', ') + '.');
        if (skew.length) lines.push(O.skewS + ': ' + skew.join(', ') + '.');
        $('ov-verdict').innerHTML = O.session(dayFull(latest, 1)) + ' ' + (lines.join(' ') || O.calm);
        $('ov-table').innerHTML = '<div class="ov-row hd"><span class="nm">' + O.market + '</span><span>' + T.price + '</span><span>' + O.gamma +
            '</span><span class="sc">' + O.scaleC + '</span><span>' + O.flipC + '</span><span>Max Pain</span><span>ATM IV</span><span>IV − HV</span>' +
            '<span>RR 25Δ</span><span>' + O.oiH + '</span></div>' + table;
        $('ov-cards').innerHTML = cards;
        $('ov-n').textContent = ns.length ? O.sessions(Math.min.apply(null, ns), Math.max.apply(null, ns)) : '';
    }

    function render(data) {
        var days = data.days, L = days[days.length - 1], P = days[days.length - 2];
        var below = L.flip != null && L.px < L.flip, thin = Math.max(L.poi, L.coi) < 1e5;

        $('od-regime').textContent = L.gex < 0 ? T.negGamma : T.posGamma;
        $('od-verdict').textContent = T.verdict(L, below) + (L.iv2 == null ? '' : T.term(p(L.iv - L.iv2)));

        // What each figure was a session and five sessions ago, and where it stands in the history.
        var W5 = days[days.length - 6], hvGap = function (x) { return x.hv == null ? null : x.iv - x.hv; };
        var pcv = function (x) { return x.cv ? x.pv / x.cv : null; }, pcp = function (x) { return x.pfc ? x.pfp / x.pfc : null; };
        var val = function (x, f) { return x == null ? null : typeof f === 'function' ? f(x) : x[f]; };
        // A change that rounds to nothing has no sign.
        var zero = function (text) { return /[1-9]/.test(text) ? text : text.replace(/^[^0-9]+/, ''); };
        var ctx = function (f, show, o) {
            o = o || {};
            var now = val(L, f), out = '';
            if (now == null) return '';
            [[P, T.d1], [W5, T.d5]].forEach(function (w) {
                var was = val(w[0], f);
                // A change over a roll compares two contracts: it is not shown for the levels of one.
                if (was == null || o.same && w[0].sym !== L.sym) return;
                var d = o.rel ? (now / was - 1) * 100 : now - was;
                out += '<span>' + w[1] + ' <b class="' + (o.plain ? '' : cls(d)) + '">' + zero(o.rel ? sgn(d, 1) + '%' : show(d)) + '</b></span>';
            });
            return out;
        };
        // The place of the figure in the history of the file, for the corner of its card.
        var rank = function (f) {
            var now = val(L, f);
            if (now == null) return '';
            var all = days.map(function (x) { return val(x, f); }).filter(function (v) { return v != null; });
            var pc = Math.round(100 * all.filter(function (v) { return v <= now; }).length / all.length);
            return '<span class="pc" title="' + T.pctOf(all.length) + '">' + T.pctS + ' <b>' + pc + '</b><i><u style="left:' + pc + '%"></u></i></span>';
        };
        var pts = function (d) { return sgn(p(d), 1); }, lvl = function (d) { return sgn(d, KD); };
        var kpis = [
            [T.price, num(L.px, PD), L.sym + ' · ' + L.dte + ' ' + T.dte, ctx('px', null, { rel: 1, same: 1 })],
            ['Max Pain', num(L.mp, KD), sgn((L.mp / L.px - 1) * 100, 1) + '% ' + T.toPrice, ctx('mp', lvl, { same: 1, plain: 1 })],
            [G + '-flip', num(L.flip, KD), L.flip == null ? T.noFlip : T.flipSide(below, num(Math.abs(L.px / L.flip - 1) * 100, 1)), ctx('flip', lvl, { same: 1, plain: 1 })],
            ['Net GEX', '<b class="' + cls(L.gex) + '">' + num(m(L.gex), 1) + '</b> ' + T.mln, L.gex < 0 ? T.negGamma : T.posGamma, ctx('gex', function (d) { return sgn(m(d), 1); }, { same: 1, plain: 1 }), rank('gex')],
            ['ATM IV', num(p(L.iv), 1) + '%', L.hv == null ? '' : T.hv + ' ' + num(p(L.hv), 1) + '%' + (L.hv > 0 ? ' · IV/HV ' + num(L.iv / L.hv, 2) : ''), ctx('iv', pts, { plain: 1 }), rank('iv')],
            ['IV − HV', L.hv == null ? '—' : '<b class="' + cls(-(L.iv - L.hv)) + '">' + sgn(p(L.iv - L.hv), 1) + '</b> ' + T.pp, L.hv == null ? '' : L.iv < L.hv ? T.cheap : T.rich, ctx(hvGap, pts, { plain: 1 }), rank(hvGap)],
            ['RR 25Δ', L.rr == null ? '—' : sgn(p(L.rr), 1), L.rr == null ? '' : L.rr < 0 ? T.rrPuts : T.rrCalls, ctx('rr', pts, { plain: 1 }), rank('rr')],
            ['Put/Call', num(L.pc, 2), pcv(L) == null && pcp(L) == null ? T.byOi : (pcv(L) == null ? '' : T.byVol + ' <b>' + num(pcv(L), 2) + '</b>') + (pcv(L) == null || pcp(L) == null ? '' : ' · ') + (pcp(L) == null ? '' : T.byPrem + ' <b>' + num(pcp(L), 2) + '</b>'), ctx('pc', function (d) { return sgn(d, 2); }, { same: 1, plain: 1 }), rank('pc')]
        ];
        $('od-kpis').innerHTML = kpis.map(function (k) {
            return '<div class="od-kpi"><span class="hd"><span>' + k[0] + '</span>' + (k[4] || '') + '</span><strong>' + k[1] + '</strong><em>' + k[2] + '</em><div class="od-ctx">' + k[3] + '</div></div>';
        }).join('');

        /* ── IV by contract ── */
        var term = function (d) {
            var x = days.filter(function (y) { return y.d === d; })[0], t = (data.term || {})[d];
            if (!x) return null;
            // The curve is hung on the ATM IV of the page, so that its first point is the card's figure.
            if (t && t.length > 1) return t.map(function (q) { return [q[0], x.iv + q[1] - t[0][1]]; });
            return x.iv2 == null || !data.next || d !== L.d ? null : [[x.sym, x.iv], [data.next.sym, x.iv2]];
        };
        // A curve of a few points with the same curve of a week before; a point is [label, IV, second label].
        var sketch = function (title, now, was, cw) {
            var sub = now[0][2] != null, H = sub ? 140 : 128, mT = 22, mB = sub ? 50 : 38, mX = 34;
            var vals = now.concat(was || []).map(function (q) { return q[1]; }), lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.25 || 0.01;
            lo -= pad; hi += pad;
            var X = function (i) { return mX + (cw - mX * 2) * i / (now.length - 1); }, Y = function (v) { return mT + (H - mT - mB) * (1 - (v - lo) / (hi - lo)); };
            var path = function (c) { return c.map(function (q, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(q[1]).toFixed(1); }).join(''); }, g = '';
            if (sub) g += '<text class="s" x="0" y="9">' + T.smSides[0] + '</text><text class="s" text-anchor="end" x="' + cw + '" y="9">' + T.smSides[1] + '</text>';
            if (was) g += '<path d="' + path(was) + '" fill="none" stroke="var(--text-secondary)" stroke-width="1.2" stroke-dasharray="4 3"/>';
            g += '<path class="c-iv" d="' + path(now) + '" fill="none" stroke="currentColor" stroke-width="1.8"/>';
            now.forEach(function (q, i) {
                // The figure stands clear of the earlier curve: above both lines, or under its point.
                var y = Y(q[1]), old = was && was[i] ? Y(was[i][1]) : null, ty = old != null && old < y && y - old < 24 ? y + 17 : y - 8;
                g += '<circle class="c-iv" cx="' + X(i) + '" cy="' + y + '" r="3" fill="currentColor"/>' +
                    '<text class="v" text-anchor="middle" x="' + X(i) + '" y="' + ty + '">' + num(p(q[1]), 1) + '%</text>' +
                    '<text text-anchor="middle" x="' + X(i) + '" y="' + (H - (sub ? 18 : 5)) + '">' + q[0] + '</text>' +
                    (q[2] ? '<text class="s" text-anchor="middle" x="' + X(i) + '" y="' + (H - 5) + '">' + q[2] + '</text>' : '');
            });
            var said = function (c) { return c.map(function (q) { return q[0] + ' ' + num(p(q[1]), 1) + '%'; }).join(', '); };
            return '<svg role="img" aria-label="' + title + '. ' + said(now) + (was ? '; ' + day(W5.d) + ': ' + said(was) : '') +
                '" viewBox="0 0 ' + cw + ' ' + H + '" width="' + cw + '" height="' + H + '">' + g + '</svg>';
        };
        var smile = function (d) {
            var x = days.filter(function (y) { return y.d === d; })[0], w = (data.smile || {})[d];
            if (!x || !w) return null;
            // The middle point is the ATM IV of the card.
            return [['10Δ', w[0][1], num(w[0][0], KD)], ['25Δ', w[1][1], num(w[1][0], KD)], ['ATM', x.iv, ''], ['25Δ', w[2][1], num(w[2][0], KD)], ['10Δ', w[3][1], num(w[3][0], KD)]];
        };
        var curve = function () {
            var now = term(L.d), sm = smile(L.d), box = $('od-term');
            box.hidden = !now && !sm; if (box.hidden) return;
            var same = W5 && W5.sym === L.sym, was = same && now ? term(W5.d) : null, smWas = same ? smile(W5.d) : null;
            // The earlier curve is drawn over the contracts of the current one.
            if (was) was = was.filter(function (q, i) { return now[i] && now[i][0] === q[0]; });
            if (was && was.length < 2) was = null;
            var two = now && sm, legend = '<div><span class="c-iv"><i></i>' + day(L.d) + '</span><span><i class="dash"></i>' + (W5 ? day(W5.d) : '') + '</span></div>';
            box.className = 'od-terms' + (two ? ' two' : '');
            box.innerHTML = (now ? '<div class="od-chart od-term"></div>' : '') + (sm ? '<div class="od-chart od-term"></div>' : '');
            var cards = box.children, inner = cards[0].clientWidth - parseFloat(getComputedStyle(cards[0]).paddingLeft) * 2;
            var cw = two || inner < 520 ? inner : Math.min(360, inner * 0.4);
            if (now) {
                var gap = p(now[0][1] - now[now.length - 1][1]), flat = Math.abs(gap) < 0.3, mono = now.every(function (q, i) { return !i || (q[1] - now[i - 1][1]) * (now[1][1] - now[0][1]) >= 0; });
                var shape = flat ? T.tFlat : !mono ? T.tMixed : gap > 0 ? T.tBack : T.tCont;
                var far = now[now.length - 1][0], wgap = was && was.length === now.length ? p(was[0][1] - was[was.length - 1][1]) : null;
                cards[0].innerHTML = '<div class="od-ch"><span>' + T.termH + '</span>' + (was ? legend : '') + '</div><div class="od-term-b">' + sketch(T.termH, now, was, cw) +
                    '<div><strong>' + shape[0] + '</strong><p>' + shape[1] + '</p><p>' + T.tGap(L.sym, far, sgn(gap, 1)) + (wgap == null ? '' : ' ' + T.tWas(sgn(wgap, 1))) + '</p></div></div>';
            }
            if (sm) {
                var rr = p(sm[3][1] - sm[1][1]), wing = p((sm[0][1] + sm[4][1]) / 2 - sm[2][1]), rrWas = smWas ? p(smWas[3][1] - smWas[1][1]) : null;
                var side = Math.abs(rr) < 0.5 ? T.smFlat : rr < 0 ? T.smPut : T.smCall;
                cards[cards.length - 1].innerHTML = '<div class="od-ch"><span>' + T.smH(L.sym) + '</span>' + (smWas ? legend : '') + '</div><div class="od-term-b">' + sketch(T.smH(L.sym), sm, smWas, cw) +
                    '<div><strong>' + side[0] + '</strong><p>' + side[1] + '</p><p>' + T.smGap(sgn(rr, 1), sgn(wing, 1)) + (rrWas == null ? '' : ' ' + T.tWas(sgn(rrWas, 1))) + '</p></div></div>';
            }
        };
        curve();

        /* ── Levels ── */
        var wallsOf = function (strikes) {
            var w = [null, null];
            Object.keys(strikes || {}).forEach(function (k) {
                var g = strikes[k][4] || 0, side = g > 0 ? 0 : 1;
                if (g && (!w[side] || Math.abs(g) > Math.abs(w[side][1]))) w[side] = [+k, g];
            });
            return w;
        };
        function levels() {
            var lanes = [{ sym: data.sym, dte: L.dte, D: L, w: wallsOf(data.profile[L.d]) }];
            if (data.next && data.next.marks[L.d]) lanes.push({ sym: data.next.sym, dte: data.next.dte, D: data.next.marks[L.d], w: wallsOf(data.next.profile[L.d]) });
            var box = $('od-levels'), W = box.clientWidth - parseFloat(getComputedStyle(box).paddingLeft) * 2, small = W < 520;
            var all = [];
            lanes.forEach(function (ln) {
                ln.items = [
                    [ln.w[1] && ln.w[1][0], T.pw, 'neg'], [ln.D.lo, T.emLo, 'em'], [ln.D.flip, 'γ-flip', 'fl'],
                    [ln.D.mp, 'Max Pain', 'mp'], [ln.D.hi, T.emHi, 'em'], [ln.w[0] && ln.w[0][0], T.cw, 'pos']
                ].filter(function (x) { return x[0] != null; }).sort(function (x, y) { return x[0] - y[0]; });
                all.push(ln.D.px);
                ln.items.forEach(function (x) { if (x[2] !== 'pos' && x[2] !== 'neg') all.push(x[0]); });
            });
            if (small) {
                // A narrow screen reads the same levels as a list from the highest to the lowest.
                box.innerHTML = lanes.map(function (ln) {
                    var rows = ln.items.slice().reverse(), done = false, h = '<div class="od-lv"><span class="ln">' + ln.sym + ' · ' + ln.dte + ' ' + T.dte + '</span>';
                    var price = '<p class="px"><b>' + T.price + '</b><b>' + num(ln.D.px, PD) + '</b><em></em></p>';
                    rows.forEach(function (it) {
                        if (!done && it[0] < ln.D.px) { h += price; done = true; }
                        var dist = (it[0] / ln.D.px - 1) * 100;
                        h += '<p class="' + it[2] + '"><span><i></i>' + it[1] + '</span><b>' + num(it[0], KD) + '</b><em>' + sgn(dist, 1) + '%</em></p>';
                    });
                    return h + (done ? '' : price) + '</div>';
                }).join('');
                $('od-lv-sub').textContent = day(L.d) + ' · ' + T.lvNote;
                return;
            }
            var lo = Math.min.apply(null, all), hi = Math.max.apply(null, all), padX = 60, edge = (hi - lo) * 0.18;
            lo -= edge; hi += edge;
            // A wall far beyond the range stays at the edge of the scale.
            var X = function (v) { return padX + (W - padX * 2) * (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo || 1); };
            var cw = small ? 5.6 : 6.2, rowH = 26, y = 22, s = '', priceTop = 12;
            lanes.forEach(function (ln, n) {
                var rows = [];
                ln.items.forEach(function (it) {
                    it.t2 = (it[0] < lo ? '‹ ' : '') + num(it[0], KD) + (it[0] > hi ? ' ›' : '') + ' · ' + sgn((it[0] / ln.D.px - 1) * 100, 1) + '%';
                    var w = Math.max(it[1].length, it.t2.length) * cw + 10, cx = X(it[0]), at = X(ln.D.px);
                    // A label moves off the price line that would cross it.
                    if (Math.abs(cx - at) < w / 2 + 4) cx = at + (cx < at ? -1 : 1) * (w / 2 + 4);
                    cx = Math.max(w / 2, Math.min(W - w / 2, cx));
                    var r = 0; while (rows[r] != null && rows[r] > cx - w / 2) r++;
                    rows[r] = cx + w / 2; it.r = r; it.cx = cx;
                });
                var up = rows.length * rowH, axis = y + up + 8;
                s += '<text class="ln" x="0" y="' + (y - 6) + '">' + ln.sym + ' · ' + ln.dte + ' ' + T.dte + '</text>';
                s += '<rect class="band" x="' + X(ln.D.lo) + '" width="' + (X(ln.D.hi) - X(ln.D.lo)) + '" y="' + (axis - 5) + '" height="10"/>';
                s += '<line class="ax" x1="0" x2="' + W + '" y1="' + axis + '" y2="' + axis + '"/>';
                // The price goes under the labels: they stay readable where it crosses them.
                var px = X(ln.D.px);
                s += '<line class="pxl" x1="' + px + '" x2="' + px + '" y1="' + (y + 2) + '" y2="' + (axis + 8) + '"/>' +
                    '<text class="pxt" text-anchor="middle" x="' + px + '" y="' + (axis + 21) + '">' + T.price + ' ' + num(ln.D.px, PD) + '</text>';
                ln.items.forEach(function (it) {
                    var ty = axis - 12 - it.r * rowH;
                    s += '<line class="tk ' + it[2] + '" x1="' + X(it[0]) + '" x2="' + X(it[0]) + '" y1="' + (ty + 3) + '" y2="' + (axis + 5) + '"/>' +
                        '<circle class="' + it[2] + '" cx="' + X(it[0]) + '" cy="' + axis + '" r="3.5"/>';
                });
                // Labels go last, over every tick.
                ln.items.forEach(function (it) {
                    var ty = axis - 12 - it.r * rowH;
                    s += '<text class="nm ' + it[2] + '" text-anchor="middle" x="' + it.cx + '" y="' + (ty - 12) + '">' + it[1] + '</text>' +
                        '<text class="vl" text-anchor="middle" x="' + it.cx + '" y="' + ty + '">' + it.t2 + '</text>';
                });
                y = axis + 48;
            });
            var H = y - 22;
            box.innerHTML = '<svg viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '">' + s + '</svg>';
            $('od-lv-sub').textContent = day(L.d) + ' · ' + T.lvNote;
        }
        levels();

        /* ── Charts ── */
        var CH = [
            { wide: 1, title: T.chPrice, h: 250, d: KD, lines: [['px', 'c-px', T.price], ['mp', 'c-mp', 'Max Pain'], ['flip', 'c-flip', 'γ-flip', 1]] },
            { wide: 1, title: 'Net GEX, ' + T.mln, h: 150, d: 0, bars: 'gex', k: 1e-6, zero: 1 },
            { title: T.chVol, h: 190, d: 0, k: 100, lines: [['iv', 'c-iv', 'ATM IV'], ['iv2', 'c-iv2', 'IV · ' + T.next], ['hv', 'c-hv', T.hv, 1]] },
            { title: 'Risk Reversal 25Δ, ' + T.pp, h: 190, d: 0, k: 100, zero: 1, lines: [['rr', 'c-rr', 'RR 25Δ']] }
        ];
        // The premium turned over in a session: calls above the line, puts below it.
        var pmax = Math.max.apply(null, days.map(function (x) { return Math.max(x.pfc || 0, x.pfp || 0); })), PU = pmax >= 1e7 ? 1 : 0, PK = PU ? 1e-6 : 1e-3;
        if (pmax > 0) CH.push({ wide: 1, title: T.chPrem + T.usd[PU], h: 170, d: 0, k: PK, zero: 1, pair: ['pfc', 'pfp'], abs: 1, lines: [['pfc', 'bull', T.cp[0]], ['pfp', 'bear', T.cp[1]]] });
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
        function pnum(v) { return num(v * PK, v * PK < 10 ? 2 : 1); }
        function readout(x) {
            $('od-readout').innerHTML = '<b>' + day(x.d) + '</b> · ' + x.sym + ' · ' + T.price.toLowerCase() + ' <b>' + num(x.px, PD) + '</b> · Max Pain <b>' + num(x.mp, KD) +
                '</b> · γ-flip <b>' + num(x.flip, KD) + '</b> · Net GEX <b>' + num(m(x.gex), 1) + '</b> · IV <b>' + num(p(x.iv), 1) +
                '%</b>' + (x.iv2 == null ? '' : ' · IV ' + T.next + ' <b>' + num(p(x.iv2), 1) + '%</b>') + ' · HV <b>' + (x.hv == null ? '—' : num(p(x.hv), 1) + '%') + '</b> · RR <b>' + sgn(p(x.rr), 1) + '</b>' +
                (x.pfc == null || x.pfp == null || !pmax ? '' : ' · ' + T.prem + ' ' + T.cp[0] + ' <b>' + pnum(x.pfc) + '</b> / ' + T.cp[1] + ' <b>' + pnum(x.pfp) + '</b> ' + T.usd[PU]);
        }
        function draw() {
            view = range ? days.slice(-range) : days;
            var box = $('od-charts'); box.innerHTML = ''; cursors = []; at = -1;
            CH.forEach(function (c) {
                var el = document.createElement('div');
                el.className = 'od-chart' + (c.wide ? ' wide' : '');
                var legend = (c.lines || []).length > 1 ? '<div>' + c.lines.map(function (l) {
                    return '<span class="' + l[1] + '"><i' + (l[3] ? ' class="dash"' : c.pair ? ' class="sq"' : '') + '></i>' + l[2] + '</span>';
                }).join('') + '</div>' : '';
                el.innerHTML = '<div class="od-ch"><span>' + c.title.replace('γ', G) + '</span>' + legend + '</div>';
                box.appendChild(el);
                var W = el.clientWidth - parseFloat(getComputedStyle(el).paddingLeft) * 2, H = W < 420 ? Math.round(c.h * 0.8) : c.h;
                var mL = 2, mR = 40, mT = 14, mB = 18, k = c.k || 1, n = view.length;
                var keys = c.bars ? [c.bars] : c.lines.map(function (l) { return l[0]; }), vals = [];
                view.forEach(function (x) { keys.forEach(function (key, j) { if (x[key] != null) vals.push(x[key] * k * (c.pair && j ? -1 : 1)); }); });
                var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals);
                if (c.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
                if (c.pair) { hi = Math.max(hi, -lo); lo = -hi; }
                var pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
                var X = function (i) { return mL + (W - mL - mR) * (n > 1 ? i / (n - 1) : 0.5); };
                var Y = function (v) { return mT + (H - mT - mB) * (1 - (v - lo) / (hi - lo)); };
                var s = '';
                for (var g = 0; g <= 3; g++) {
                    var v = lo + (hi - lo) * g / 3;
                    s += '<line class="grid" x1="' + mL + '" x2="' + (W - mR) + '" y1="' + Y(v) + '" y2="' + Y(v) + '"/>' +
                        '<text x="' + (W - mR + 6) + '" y="' + (Y(v) + 3) + '">' + num(c.abs ? Math.abs(v) : v, c.d) + '</text>';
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
                if (c.pair) {
                    var pw = Math.max(1.5, (W - mL - mR) / n * 0.62);
                    view.forEach(function (x, i) {
                        c.pair.forEach(function (key, j) {
                            if (!x[key]) return;
                            var y = Y(x[key] * k * (j ? -1 : 1)), y0 = Y(0);
                            s += '<rect x="' + (X(i) - pw / 2) + '" y="' + Math.min(y, y0) + '" width="' + pw + '" height="' + Math.max(1, Math.abs(y - y0)) + '" fill="var(--' + (j ? 'bear' : 'bull') + ')" opacity="0.8"/>';
                        });
                    });
                } else if (c.bars) {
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
        redraw = function () { curve(); levels(); draw(); if (open != null) ladder(); };
        draw();

        /* ── Strike ladder ── */
        var selA = $('od-a'), selB = $('od-b'), mode = 0;
        // The view is kept while the reader goes through the markets.
        var volBox = $('od-vol');
        try { mode = +sessionStorage.getItem('od-mode') || 0; volBox.checked = sessionStorage.getItem('od-vol') === '1'; } catch (e) { /* storage is off */ }
        volBox.onchange = function () {
            try { sessionStorage.setItem('od-vol', volBox.checked ? '1' : '0'); } catch (e) { /* storage is off */ }
            ladder();
        };
        var contracts = [{ sym: data.sym, dte: L.dte, share: data.next && data.next.share != null ? 1 - data.next.share : null, profile: data.profile, marks: data.marks }];
        if (data.next) contracts.push(data.next);
        var cur, dates;
        var tabs = function (id, label, names, on) {
            var box = $(id);
            box.setAttribute('role', 'group'); box.setAttribute('aria-label', label);
            box.innerHTML = names.map(function (x, i) {
                return '<button type="button" data-i="' + i + '" aria-pressed="' + (i === on) + '"' + (i === on ? ' class="on"' : '') + '>' + x + '</button>';
            }).join('');
        };
        function pick(i) {
            var a = selA.value, b = selB.value;
            cur = contracts[i]; dates = Object.keys(cur.profile).sort();
            selA.length = selB.length = 0;
            dates.slice().reverse().forEach(function (d) { selA.add(new Option(day(d), d)); selB.add(new Option(day(d), d)); });
            // The dates stay when the other contract has them too.
            selA.value = cur.profile[a] ? a : dates[dates.length - 1];
            selB.value = cur.profile[b] ? b : dates[Math.max(0, dates.length - 6)];
            tabs('od-contract', T.contract, contracts.map(function (x) {
                return x.sym + ' · ' + x.dte + ' ' + T.dte + (x.share == null ? '' : ' · ' + Math.round(x.share * 100) + '% OI');
            }), i);
            $('od-contract').hidden = contracts.length < 2;
        }
        // How far the open interest has moved into the next contract, and how fast.
        (function () {
            var box = $('od-roll'); if (!box) return;
            box.hidden = !data.next || L.nsh == null; if (box.hidden) return;
            var ch = function (x, i) { return x && x.sym === L.sym && x.nsym === L.nsym && x.nsh != null ? ' · ' + T.rollD[i] + ' <b>' + sgn((L.nsh - x.nsh) * 100, 1) + '</b>' : ''; };
            box.innerHTML = '<span class="od-roll-bar"><i style="width:' + (100 - L.nsh * 100).toFixed(1) + '%"></i></span><span>' + T.roll(data.next.sym, num(L.nsh * 100, 1)) + ch(P, 0) + ch(W5, 1) + (ch(P, 0) ? ' ' + T.pp : '') + '</span>';
        })();
        $('od-contract').onclick = function (e) { var b = e.target.closest('button'); if (b) { pick(+b.dataset.i); ladder(); } };
        $('od-mode').onclick = function (e) {
            var b = e.target.closest('button'); if (!b) return;
            mode = +b.dataset.i; tabs('od-mode', T.view, T.modes, mode); ladder();
            try { sessionStorage.setItem('od-mode', mode); } catch (e) { /* storage is off */ }
        };
        tabs('od-mode', T.view, T.modes, mode);
        pick(0);
        // The history of one strike over the sessions of the chosen contract, opened by its row.
        var open = null;
        function detail(k) {
            var W0 = $('od-ladder').clientWidth - parseFloat(getComputedStyle($('od-ladder')).paddingLeft) * 2 - 22, wide = W0 > 700;
            var W = wide ? Math.floor((W0 - 28) / 3) : W0, H = 104, mR = 38, mT = 8, mB = 16, n = dates.length;
            var rows = dates.map(function (d) { var r = cur.profile[d][String(k)] || []; return [r[0] || 0, r[1] || 0, r[2] || 0, r[3] || 0, (r[4] || 0) / 1e3]; });
            // A file of the earlier format has no GEX by strike.
            var gex = dates.some(function (d) { return (cur.profile[d][String(k)] || [])[4] != null; }), top = Math.max.apply(null, rows.map(function (r) { return Math.abs(r[4]); }));
            var X = function (i) { return 2 + (W - 2 - mR) * (n > 1 ? i / (n - 1) : 0.5); };
            var ia = dates.indexOf(selA.value), ib = dates.indexOf(selB.value);
            var short = function (v) { var x = Math.abs(v); return x >= 1e6 ? num(v / 1e6, 1) + 'M' : x >= 1e4 ? num(v / 1e3, 0) + 'k' : x >= 1e3 ? num(v / 1e3, 1) + 'k' : num(v, 0); };
            var chart = function (title, legend, cols, bars, fmt, names) {
                var vals = []; rows.forEach(function (r) { cols.forEach(function (c) { vals.push(c(r)); }); });
                var lo = Math.min(0, Math.min.apply(null, vals)), hi = Math.max(0, Math.max.apply(null, vals)); if (hi === lo) hi = lo + 1;
                var Y = function (v) { return mT + (H - mT - mB) * (1 - (v - lo) / (hi - lo)); }, s = '';
                [lo, hi].concat(lo < 0 && hi > 0 ? [0] : []).forEach(function (v) {
                    s += '<line class="grid" x1="2" x2="' + (W - mR) + '" y1="' + Y(v) + '" y2="' + Y(v) + '"/><text x="' + (W - mR + 5) + '" y="' + (Y(v) + 3) + '">' + fmt(v) + '</text>';
                });
                if (ib >= 0 && ib !== ia) s += '<line class="roll" x1="' + X(ib) + '" x2="' + X(ib) + '" y1="' + mT + '" y2="' + (H - mB) + '"/>';
                if (ia >= 0) s += '<line x1="' + X(ia) + '" x2="' + X(ia) + '" y1="' + mT + '" y2="' + (H - mB) + '" stroke="var(--text-secondary)" stroke-width="1"/>';
                s += '<text x="2" y="' + (H - 3) + '">' + day(dates[0]) + '</text><text text-anchor="end" x="' + (W - mR) + '" y="' + (H - 3) + '">' + day(dates[n - 1]) + '</text>';
                var bw = Math.max(1.5, (W - mR) / n * 0.7 / cols.length);
                cols.forEach(function (c, j) {
                    var color = bars === 2 ? null : 'var(--' + (j ? 'bear' : 'bull') + ')';
                    if (bars) rows.forEach(function (r, i) {
                        var v = c(r); if (!v) return; var y = Y(v), y0 = Y(0);
                        s += '<rect x="' + (X(i) + (j - cols.length / 2) * bw) + '" y="' + Math.min(y, y0) + '" width="' + bw + '" height="' + Math.max(1, Math.abs(y - y0)) + '" fill="' + (color || 'var(--' + (v < 0 ? 'bear' : 'bull') + ')') + '" opacity="0.85"/>';
                    });
                    // One session has no line to draw: a point stands for it.
                    else if (n === 1) s += '<circle cx="' + X(0) + '" cy="' + Y(c(rows[0])) + '" r="2.5" fill="' + color + '"/>';
                    else s += '<path d="' + rows.map(function (r, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(c(r)).toFixed(1); }).join('') + '" fill="none" stroke="' + color + '" stroke-width="1.6" stroke-linejoin="round"/>';
                });
                return '<div class="od-sk-ch"><div class="od-ch"><span>' + title + '</span>' + legend + '</div><svg role="img" aria-label="' + title + '. ' + rows.map(function (r, i) {
                    // The values of every session, for a reader who does not see the chart.
                    return day(dates[i]) + ': ' + cols.map(function (c, j) { return (names ? names[j] + ' ' : '') + fmt2(c(r)); }).join(', ');
                }).join('; ') + '" viewBox="0 0 ' + W + ' ' + H + '" width="' + W + '" height="' + H + '">' + s + '</svg></div>';
            };
            // GEX by strike is kept in thousands: three decimals of a million lose nothing.
            var fmt2 = function (v) { return v === Math.round(v) ? int(v) : num(v, 3); }, cp = [T.calls, T.puts];
            var lg = '<div><span class="bull"><i></i>' + T.calls + '</span><span class="bear"><i></i>' + T.puts + '</span></div>';
            var now = rows[ia] || rows[n - 1], was = rows[ib] || [0, 0];
            var peak = function (j) { var b = 0; rows.forEach(function (r, i) { if (r[j] > rows[b][j]) b = i; }); return int(rows[b][j]) + ' (' + day(dates[b]) + ')'; };
            var line = function (name, j) {
                var d = now[j] - was[j];
                return '<p><span>' + name + '</span><b>' + int(now[j]) + '</b><b class="' + cls(d) + '">' + (d ? sint(d) : '0') + '</b><span>' + T.skPeak + ' ' + peak(j) + '</span></p>';
            };
            return '<div class="od-sk"><div class="od-sk-h"><b>' + T.strike + ' ' + num(k, KD) + '</b><span>' + cur.sym + ' · ' + n + ' ' + T.skN + ', ' + day(dates[0]) + ' – ' + day(dates[n - 1]) +
                '</span><button type="button" class="od-sk-x" aria-label="' + T.skClose + '">×</button></div>' +
                '<div class="od-sk-s">' + line(T.calls, 0) + line(T.puts, 1) + '</div>' +
                '<div class="od-sk-g">' + chart(T.skOi, lg, [function (r) { return r[0]; }, function (r) { return r[1]; }], 0, short, cp) +
                chart(T.skVol, '', [function (r) { return r[2]; }, function (r) { return r[3]; }], 1, short, cp) +
                (gex ? chart('GEX, ' + T.mln, '', [function (r) { return r[4]; }], 2, function (v) { return num(v, top < 10 ? 2 : 0); }) : '') + '</div>' +
                '<p class="od-sk-n">' + T.skNote.split('{a}').join(day(selA.value)).split('{b}').join(day(selB.value)) + '</p></div>';
        }
        var toggle = function (e) {
            if (e.type === 'keydown' && e.key !== 'Enter' && e.key !== ' ') return;
            var row = e.target.closest('.od-lrow.act'), x = e.target.closest('.od-sk-x');
            if (!row && !x) return;
            if (e.type === 'keydown') e.preventDefault();
            var k = x ? open : +row.dataset.k;
            open = !x && open !== k ? k : null; ladder();
            var el = $('od-ladder').querySelector('.od-lrow[data-k="' + k + '"]'); if (el) el.focus({ preventScroll: true });
        };
        $('od-ladder').addEventListener('click', toggle); $('od-ladder').addEventListener('keydown', toggle);
        function ladder() {
            var a = cur.profile[selA.value], b = cur.profile[selB.value] || {}, D = (cur.marks || {})[selA.value] || L;
            // The expected range and a margin of a seventh of it on each side.
            var pad = (D.hi - D.lo) / 7, on = function (k, step) { return Math.abs(k / step - Math.round(k / step)) < 1e-6; };
            // A strike closed since the date of comparison keeps its row.
            var all = Object.keys(a).concat(Object.keys(b).filter(function (k) { return !a[k]; })).map(Number).filter(function (k) {
                return k >= D.lo - pad && k <= D.hi + pad && on(k, M.step);
            }).sort(function (x, y) { return y - x; }), ks = all;
            // A long ladder is thinned to a round step (1, 2 or 5 of a decimal order); around the
            // price it stays on the previous, finer step that the new one is a multiple of.
            var fine = [M.step];
            [2, 4, 5, 8, 10, 20, 40, 50, 100].some(function (mult) {
                if (ks.length <= LADDER_ROWS) return true;
                var step = M.step * mult, lead = step / Math.pow(10, Math.floor(Math.log(step) / Math.LN10 + 1e-9));
                if ([1, 2, 5].every(function (x) { return Math.abs(lead - x) > 1e-6; })) return false;
                var inner = fine.filter(function (x) { return on(step, x); }).pop();
                fine.push(step);
                ks = all.filter(function (k) { return on(k, step) || on(k, inner) && Math.abs(k - D.px) < inner * 9; });
            });
            var ww = wallsOf(a), W2 = [ww[0] && ww[0][0], ww[1] && ww[1][0]];
            if (mode < 2) W2.forEach(function (k) { if (k != null && ks.indexOf(k) < 0 && k >= D.lo - pad && k <= D.hi + pad) ks.push(k); });
            ks.sort(function (x, y) { return y - x; });
            if (ks.indexOf(open) < 0) open = null;
            var get = function (o, k) { return o[String(k)] || o[k.toString()] || [0, 0, 0, 0, 0]; };
            var max = 1; ks.forEach(function (k) { var x = get(a, k), y = get(b, k); max = mode === 1 ? Math.max(max, Math.abs(x[4] || 0), Math.abs(y[4] || 0)) : mode === 2 ? Math.max(max, x[2], x[3]) : Math.max(max, x[0], x[1], y[0], y[1], volBox.checked ? x[2] : 0, volBox.checked ? x[3] : 0); });
            var tags = [[D.mp, 'Max Pain ' + num(D.mp, KD), ''], [D.flip, G + '-flip ' + num(D.flip, KD), ''], [D.px, T.price + ' ' + num(D.px, PD), ' px']]
                .filter(function (t) { return t[0] != null; }).sort(function (x, y) { return y[0] - x[0]; });
            var hd = mode === 1 ? ['', '−', T.strike, '+', T.gexH] : ['Δ', T.putsH, T.strike, T.callsH, mode === 2 ? '' : 'Δ'];
            var h = '<div class="od-lrow hd"><span class="d l">' + (mode === 2 ? '' : hd[0]) + '</span><span style="text-align:right">' + hd[1] + '</span><span class="k">' + hd[2] + '</span><span>' + hd[3] + '</span><span class="d">' + hd[4] + '</span></div>';
            var rowOpen = function (k, extra) {
                return '<div class="od-lrow act' + extra + (k === open ? ' open' : '') + '" data-k="' + k + '" role="button" tabindex="0" aria-expanded="' + (k === open) + '">';
            };
            ks.forEach(function (k) {
                while (tags.length && tags[0][0] >= k - 1e-9) { var t = tags.shift(); h += '<div class="od-tag' + t[2] + '">' + t[1] + '</div>'; }
                var x = get(a, k), y = get(b, k), dc = x[0] - y[0], dp = x[1] - y[1], g = x[4] || 0, g0 = y[4] || 0;
                var bar = function (side, now, was, vol) {
                    return '<span class="od-bar ' + side + '"><b style="width:' + (now / max * 100) + '%"></b>' + (was == null ? '' :
                        // Growth since the date of comparison is the brighter end of the bar, a fall is the empty outline.
                        (now > was ? '<b class="grew" style="width:' + ((now - was) / max * 100) + '%;' + (side === 'p' ? 'right' : 'left') + ':' + (was / max * 100) + '%"></b>' : '') +
                        '<b class="was" style="width:' + (was / max * 100) + '%"></b>') +
                        (volBox.checked && vol ? '<b class="vol" style="width:' + (vol / max * 100) + '%"></b>' : '') + '</span>';
                };
                var wall = mode === 2 ? '' : k === W2[0] ? ' cw' : k === W2[1] ? ' pw' : '';
                if (mode === 1) h += rowOpen(k, wall) + '<span class="d l"></span>' + bar('p', Math.max(0, -g), Math.max(0, -g0)) + '<span class="k">' + num(k, KD) + '</span>' +
                    bar('c', Math.max(0, g), Math.max(0, g0)) + '<span class="d ' + cls(g) + '">' + (g ? sgn(g / 1e3, Math.abs(g) < 1e3 ? 2 : 1) : '') + '</span></div>';
                else if (mode === 2) h += rowOpen(k, '') + '<span class="d l">' + (x[3] ? int(x[3]) : '') + '</span>' + bar('p', x[3]) + '<span class="k">' + num(k, KD) + '</span>' +
                    bar('c', x[2]) + '<span class="d">' + (x[2] ? int(x[2]) : '') + '</span></div>';
                else h += rowOpen(k, wall) + '<span class="d l ' + cls(dp) + '">' + (dp ? sint(dp) : '') + '</span>' + bar('p', x[1], y[1], x[3]) + '<span class="k">' + num(k, KD) + '</span>' +
                    bar('c', x[0], y[0], x[2]) + '<span class="d ' + cls(dc) + '">' + (dc ? sint(dc) : '') + '</span></div>';
                if (k === open) h += detail(k);
            });
            $('od-ladder').innerHTML = h + '<p class="od-sk-hint">' + T.skHint + '</p>';
            $('od-vol-wrap').hidden = mode !== 0;
            var tot = [0, 0, 0, 0, 0, 0], ch = [], walls = [null, null];
            // A strike that is on one of the two dates only has gone to zero or come from it.
            Object.keys(a).concat(Object.keys(b).filter(function (k) { return !a[k]; })).forEach(function (k) {
                var x = a[k] || [0, 0, 0, 0, 0], y = b[k] || [0, 0];
                tot[0] += x[0]; tot[1] += x[1]; tot[2] += x[0] - y[0]; tot[3] += x[1] - y[1]; tot[4] += x[2]; tot[5] += x[3];
                ch.push([+k, 'Call', x[0] - y[0]], [+k, 'Put', x[1] - y[1]]);
                var g = x[4] || 0, side = g > 0 ? 0 : 1;
                if (g && (!walls[side] || Math.abs(g) > Math.abs(walls[side][1]))) walls[side] = [+k, g];
            });
            var head = cur.sym + ' · ' + day(selA.value), gex = function (x) { return x == null ? '—' : '<b class="' + cls(x) + '">' + sgn(m(x), 1) + '</b>'; };
            var was = (cur.marks || {})[selB.value] || {};
            $('od-prof-sub').innerHTML = mode === 1 ?
                head + ' · Net GEX ' + gex(((cur.marks || {})[selA.value] || {}).gex) + ' ' + T.mln + ' · ' + T.was + ' ' + gex(was.gex) + ' (' + day(selB.value) + ') · ' + T.walls + ' ' +
                    walls.filter(Boolean).map(function (w) { return num(w[0], KD) + ' (' + gex(w[1] * 1e3) + ')'; }).join(' · ') :
                mode === 2 ?
                head + ' · ' + T.vol + ' · ' + T.calls + ' ' + int(tot[4]) + ' · ' + T.puts + ' ' + int(tot[5]) + (tot[4] ? ' · Put/Call ' + num(tot[5] / tot[4], 2) : '') :
                head + ' ' + T.vs + ' ' + day(selB.value) + ' · ' + T.calls + ' ' + int(tot[0]) + ' (<b class="' + cls(tot[2]) + '">' + sint(tot[2]) +
                '</b>) · ' + T.puts + ' ' + int(tot[1]) + ' (<b class="' + cls(tot[3]) + '">' + sint(tot[3]) + '</b>)' + (ww[0] ? ' · ' + T.cw.toLowerCase() + ' <b>' + num(ww[0][0], KD) + '</b>' : '') + (ww[1] ? ' · ' + T.pw.toLowerCase() + ' <b>' + num(ww[1][0], KD) + '</b>' : '') +
                '<br>' + T.outline + ' ' + day(selB.value) + (volBox.checked ? ' · ' + T.volIn + ' ' + day(selA.value) : '');
            ch.sort(function (x, y) { return y[2] - x[2]; });
            var row = function (c) { return '<p><b>' + num(c[0], KD) + ' ' + c[1] + '</b><b class="' + cls(c[2]) + '">' + sint(c[2]) + '</b></p>'; };
            $('od-moves').innerHTML = '<div><span>' + T.grew + '</span>' + ch.filter(function (c) { return c[2] > 0; }).slice(0, 5).map(row).join('') + '</div>' +
                '<div><span>' + T.fell + '</span>' + ch.filter(function (c) { return c[2] < 0; }).slice(-5).reverse().map(row).join('') + '</div>';
        }
        selA.onchange = selB.onchange = ladder; ladder();

        /* ── Table ── */
        var head = [T.date, T.price, 'Max Pain', G + '-flip', 'Net GEX, ' + T.mln, 'ATM IV', 'HV', 'RR 25Δ', 'P/C OI'];
        $('od-table').innerHTML = '<tr>' + head.map(function (x) { return '<th>' + x + '</th>'; }).join('') + '</tr>' +
            days.slice(-10).reverse().map(function (x) {
                return '<tr><td>' + day(x.d) + '<small>' + x.sym + '</small></td><td>' + num(x.px, PD) + '</td><td>' + num(x.mp, KD) + '</td><td>' + num(x.flip, KD) +
                    '</td><td class="' + cls(x.gex) + '">' + num(m(x.gex), 1) + '</td><td>' + num(p(x.iv), 1) + '%</td><td>' + (x.hv == null ? '—' : num(p(x.hv), 1) + '%') +
                    '</td><td>' + sgn(p(x.rr), 1) + '</td><td>' + num(x.pc, 2) + '</td></tr>';
            }).join('');
        $('od-since').textContent = T.note(data.since || days[0].d);
    }

    // A page restored by Back after signing out still holds the numbers: ask again.
    window.addEventListener('pageshow', function (event) { if (event.persisted) location.reload(); });

    load();
})();
