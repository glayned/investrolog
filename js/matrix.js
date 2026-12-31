(() => {
    'use strict';

    const SNAPSHOT_URL = '/next/snapshot.json';
    const ARCHIVE_URL = '/next/archive';
    const ARCHIVE_CUTOFF_HOUR_UTC = 22; // same as scripts/archive_matrix.py
    const FETCH_TIMEOUT_MS = 8000;
    const MIN_ALIGNED = 4;
    const MAX_EVENTS = 3;
    const BOT_URL = 'https://t.me/DiTradeApp';
    // scripts/subscribe_function.py, released by hand to Yandex Cloud Functions.
    const SUBSCRIBE_URL = 'https://functions.yandexcloud.net/d4e10a35209hoff21u3p';
    const LANG = document.documentElement.lang === 'en' ? 'en' : 'ru';
    const TERMINAL_URL = LANG === 'en' ? '/en/terminal/' : '/terminal/';
    const STRINGS = {
        ru: {
            locale: 'ru-RU',
            horizons: { weeks: 'Недели', days: 'Дни', minutes: 'Минуты', context: 'Фон' },
            states: { bull: 'бычий', bear: 'медвежий', flat: 'нейтрально', na: 'нет данных' },
            vol: ['спокойно', 'повышена', 'стресс'],
            direction: { bull: 'вверх', bear: 'вниз' },
            consensus: 'Согласие',
            wholeMarket: 'рынок целиком',
            aligned: 'слои сошлись',
            todayAligned: (n, total) => `согласие: ${n} из ${total}`,
            todayNone: 'согласия нет ни на одном рынке',
            notAligned: 'согласия нет',
            noneAligned: 'Сегодня слои нигде не сошлись — это тоже информация.',
            inTerminal: 'В Терминале',
            openTerminal: 'Открыть Терминал',
            bot: 'Telegram-бот',
            aboutModule: 'О модуле',
            history: 'История рынка по дням',
            voters: 'Голосующие слои',
            context: 'Контекст рынка',
            demoTitle: 'Демо Терминала · NG',
            demoLink: 'Открыть демо',
            collapse: 'Свернуть −',
            rowClosed: 'Проверьте сценарий по семи слоям в Telegram и изучите опционы и MCP на сайте.',
            cellClosed: 'Полный разбор слоя и алерты в момент события.',
            notCovered: 'Этот слой пока не покрывает рынок.',
            demo: 'демо',
            demoBadge: 'Демо-данные',
            demoExcept: labels => `Демо, кроме ${labels}`,
            report: date => `отчёт ${date}`,
            snapshot: stamp => `Снимок · ${stamp} МСК`,
            eventTime: time => `${time} МСК`,
            eventsNone: 'Сегодня ключевых релизов нет',
            eventsDone: 'Сегодня ключевых релизов больше нет',
            verdictAligned: (c, dir) => `${c.lead} из ${c.total} слоёв с данными ${c.lead === 1 ? 'смотрит' : 'смотрят'} ${dir}, против — ни одного.`,
            verdictSplit: c => `Слои расходятся: ${c.bull} вверх, ${c.bear} вниз.`,
            verdictShort: (c, dir, min) => `${c.lead} из ${c.total} слоёв с данными ${c.lead === 1 ? 'смотрит' : 'смотрят'} ${dir} — для согласия нужно не меньше ${min}.`,
            verdictNone: 'Ни один слой не даёт направления.',
            verdictNoData: 'По этому рынку пока нет данных ни в одном слое, который входит в счёт согласия.',
            inDays: (d, h) => `через ${d} д ${h} ч`,
            inHours: (h, m) => `через ${h} ч ${m} мин`,
            inMinutes: m => `через ${m} мин`,
            subscribeSent: 'Проверьте почту и подтвердите подписку.',
            subscribeFailed: 'Не удалось отправить. Попробуйте позже.',
            subscribeRate: 'Слишком много заявок. Попробуйте позже.',
            subscriptionConfirmed: 'Подписка подтверждена.',
            subscriptionUnsubscribed: 'Вы отписаны.',
            subscriptionExpired: 'Ссылка устарела. Оставьте адрес ещё раз.',
            subscribeInvalid: 'Проверьте адрес почты.',
            unavailable: 'Данные не загрузились.',
            partial: 'Данные неполные',
            missing: labels => `Нет актуальных данных: ${labels}.`,
            missingBrief: labels => `Нет данных: ${labels}`,
            retry: 'Повторить',
            loading: 'Загружаем данные…',
            regimeTitle: 'Режим волатильности',
            deltaTitle: date => `Изменения с ${date}`,
            visit: 'С моего визита',
            focusLayer: name => `Выделить столбец: ${name}`,
            deltaCells: n => `${n} ${['клетка', 'клетки', 'клеток'][n % 10 === 1 && n % 100 !== 11 ? 0 : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 1 : 2]}`,
            deltaNone: 'Сигналы без изменений',
            deltaPartial: 'Сопоставимые сигналы без изменений',
            deltaMetrics: ids => `Новые значения: ${ids}`,
            deltaUnavailable: 'Нет данных для сравнения',
            deltaAligned: (id, dir) => `${id}: слои сошлись ${dir}`,
            deltaLost: id => `${id}: согласия больше нет`,
            was: (date, label) => `Было ${date}: ${label}`,
            changed: 'изменилось',
            regimes: { calm: 'спокойный', neutral: 'нейтральный', caution: 'настороженный', stress: 'стресс' },
            curves: {
                contango: 'кривая VIX в контанго', flat: 'кривая VIX плоская',
                spot_stress: 'стресс на споте VIX', backwardation: 'кривая VIX в бэквордации'
            },
            regimeRank: rank => `VIX на ${rank}-м перцентиле`,
            regimeDate: date => `на закрытие ${date}`
        },
        en: {
            locale: 'en-GB',
            horizons: { weeks: 'Weeks', days: 'Days', minutes: 'Minutes', context: 'Regime' },
            states: { bull: 'bullish', bear: 'bearish', flat: 'neutral', na: 'no data' },
            vol: ['calm', 'elevated', 'stress'],
            direction: { bull: 'up', bear: 'down' },
            consensus: 'Consensus',
            wholeMarket: 'whole market',
            aligned: 'layers aligned',
            todayAligned: (n, total) => `consensus: ${n} of ${total}`,
            todayNone: 'no market has consensus',
            notAligned: 'no consensus',
            noneAligned: 'No market has its layers aligned today — that is information too.',
            inTerminal: 'In the Terminal',
            openTerminal: 'Open the Terminal',
            bot: 'Telegram bot',
            aboutModule: 'About the module',
            history: 'Market history by day',
            voters: 'Voting layers',
            context: 'Market context',
            demoTitle: 'Terminal demo · NG',
            demoLink: 'Open demo',
            collapse: 'Collapse −',
            rowClosed: 'Check seven layers in Telegram and explore options and MCP on the website.',
            cellClosed: 'Full breakdown of the layer and alerts at the moment of the event.',
            notCovered: 'This layer does not cover the market yet.',
            demo: 'demo',
            demoBadge: 'Demo data',
            demoExcept: labels => `Demo, except ${labels}`,
            report: date => `report of ${date}`,
            snapshot: stamp => `Snapshot · ${stamp} MSK`,
            eventTime: time => `${time} MSK`,
            eventsNone: 'No key releases today',
            eventsDone: 'No more key releases today',
            verdictAligned: (c, dir) => `${c.lead} of ${c.total} layers with data ${c.lead === 1 ? 'points' : 'point'} ${dir}, none against.`,
            verdictSplit: c => `Layers disagree: ${c.bull} up, ${c.bear} down.`,
            verdictShort: (c, dir, min) => `${c.lead} of ${c.total} layers with data ${c.lead === 1 ? 'points' : 'point'} ${dir} — consensus needs at least ${min}.`,
            verdictNone: 'No layer gives a direction.',
            verdictNoData: 'No layer that counts toward consensus has data for this market yet.',
            inDays: (d, h) => `in ${d}d ${h}h`,
            inHours: (h, m) => `in ${h}h ${m}m`,
            inMinutes: m => `in ${m}m`,
            subscribeSent: 'Check your inbox to confirm.',
            subscribeFailed: 'Could not send. Try again later.',
            subscribeRate: 'Too many requests. Try again later.',
            subscriptionConfirmed: 'Subscription confirmed.',
            subscriptionUnsubscribed: 'You are unsubscribed.',
            subscriptionExpired: 'The link has expired. Enter your address again.',
            subscribeInvalid: 'Check the email address.',
            unavailable: 'Market data could not be loaded.',
            partial: 'Partial data',
            missing: labels => `Current data unavailable: ${labels}.`,
            missingBrief: labels => `No data: ${labels}`,
            retry: 'Retry',
            loading: 'Loading data…',
            regimeTitle: 'Volatility regime',
            deltaTitle: date => `Changes since ${date}`,
            visit: 'Since my visit',
            focusLayer: name => `Highlight column: ${name}`,
            deltaCells: n => `${n} ${n === 1 ? 'cell' : 'cells'}`,
            deltaNone: 'Signals unchanged',
            deltaPartial: 'Comparable signals unchanged',
            deltaMetrics: ids => `Updated values: ${ids}`,
            deltaUnavailable: 'No data for comparison',
            deltaAligned: (id, dir) => `${id}: layers aligned ${dir}`,
            deltaLost: id => `${id}: consensus is gone`,
            was: (date, label) => `On ${date}: ${label}`,
            changed: 'changed',
            regimes: { calm: 'calm', neutral: 'neutral', caution: 'cautious', stress: 'stress' },
            curves: {
                contango: 'VIX curve in contango', flat: 'VIX curve flat',
                spot_stress: 'stress in spot VIX', backwardation: 'VIX curve in backwardation'
            },
            regimeRank: rank => `VIX at percentile ${rank}`,
            regimeDate: date => `as of the ${date} close`
        }
    };
    const T = STRINGS[LANG];
    const HORIZONS = T.horizons;
    const STATE_LABELS = T.states;
    const VOL_LABELS = T.vol;
    const DIRECTION_WORDS = T.direction;
    const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const MSK = 'Europe/Moscow';

    const grid = document.getElementById('cmx');
    const statusEl = document.getElementById('cmxStatus');
    const detailEl = document.getElementById('cmxDetail');
    if (!grid || !statusEl || !detailEl) return;

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let snapshot = null;
    let filter = 'all';
    let selection;
    const notice = el('div', { class: 'cmx-notice', hidden: true });
    const message = el('span', { role: 'status' });
    const retry = el('button', { type: 'button', text: T.retry });
    notice.append(message, retry);
    grid.before(notice);

    function showNotice(text) {
        notice.hidden = !text;
        message.textContent = text;
    }

    function el(tag, props, ...children) {
        const node = document.createElement(tag);
        for (const [key, value] of Object.entries(props || {})) {
            if (value === null || value === undefined || value === false) continue;
            if (key === 'class') node.className = value;
            else if (key === 'text') node.textContent = value;
            else node.setAttribute(key, value === true ? '' : value);
        }
        for (const child of children) if (child) node.append(child);
        return node;
    }

    /* ── Snapshot validation: anything malformed degrades to "no data" ── */
    /* Text may be a plain string or {ru, en}; a missing translation falls back to Russian */
    function text(value, max) {
        const localized = value && typeof value === 'object' ? value[LANG] || value.ru : value;
        return typeof localized === 'string' && localized.length <= max ? localized.trim() : '';
    }

    /* Labels of a context layer's three levels; without them the volatility wording is used */
    function scale(value) {
        const labels = value && typeof value === 'object' ? value[LANG] || value.ru : null;
        return Array.isArray(labels) && labels.length === 3 && labels.every(l => text(l, 16))
            ? labels.map(l => text(l, 16))
            : null;
    }

    function layerPath(value) {
        return typeof value === 'string' && /^\/next\/layers\/[a-z0-9_-]+\.json$/.test(value) ? value : null;
    }

    function httpsUrl(value) {
        try {
            const url = new URL(value);
            return url.protocol === 'https:' ? url.href : null;
        } catch (_) {
            return null;
        }
    }

    function normalizeCell(raw, layer) {
        const cell = { state: 'na', level: null, metric: '', note: '', scale: layer.scale };
        if (!raw || typeof raw !== 'object') return cell;
        if (layer.votes) {
            cell.state = { 1: 'bull', '-1': 'bear', 0: 'flat' }[raw.signal] || 'na';
            if (typeof raw.signal !== 'number') cell.state = 'na';
        } else if ([0, 1, 2].includes(raw.level)) {
            cell.state = 'ctx';
            cell.level = raw.level;
        }
        if (cell.state !== 'na') {
            cell.metric = text(raw.metric, 12);
            cell.note = text(raw.note, 240);
        }
        return cell;
    }

    function normalizeSnapshot(raw) {
        if (!raw || raw.schema !== 1 || !Array.isArray(raw.layers) || !Array.isArray(raw.instruments)) {
            throw new Error('Unsupported snapshot format');
        }
        const layers = raw.layers
            .filter(l => l && text(l.id, 24) && text(l.label, 24) && HORIZONS[l.horizon])
            .map(l => ({
                id: text(l.id, 24),
                label: text(l.label, 24),
                short: text(l.short, 6) || text(l.label, 24),
                horizon: l.horizon,
                votes: l.votes === true,
                scale: scale(l.scale),
                about: text(l.about, 240),
                closed: text(l.closed, 240),
                url: httpsUrl(l.url),
                source: layerPath(l.source),
                live: null
            }));
        const voting = layers.filter(l => l.votes);
        const instruments = raw.instruments
            .filter(i => i && text(i.id, 8) && text(i.name, 40))
            .map(i => {
                const cells = {};
                for (const layer of layers) cells[layer.id] = normalizeCell((i.cells || {})[layer.id], layer);
                return { id: text(i.id, 8), name: text(i.name, 40), cells, consensus: null };
            });
        if (!voting.length || !instruments.length) throw new Error('Snapshot has no layers or instruments');

        const generated = new Date(raw.generated_at);
        return {
            demo: raw.demo === true,
            generatedAt: Number.isNaN(generated.getTime()) ? null : generated,
            layers, voting, instruments,
            eventsSource: layerPath(raw.events_source),
            events: [],
            regimeSource: layerPath(raw.regime_source),
            regime: null
        };
    }

    /* The calendar file is public schedule only: a title, a market and a UTC time */
    function normalizeEvents(raw) {
        if (!raw || raw.schema !== 1 || raw.layer !== 'calendar' || !Array.isArray(raw.events) || expired(raw)) return [];
        const events = raw.events
            .map(e => ({ title: text(e && e.title, 60), asset: text(e && e.asset, 24), at: new Date(e && e.at) }))
            .filter(e => e.title && !Number.isNaN(e.at.getTime()))
            .sort((a, b) => a.at - b.at);
        events.valid = true;
        return events;
    }

    /* Layer files carry the last day they may be shown; past it the data reads as missing even if the site copy was not refreshed */
    function expired(raw) {
        const until = raw && raw.valid_until;
        return typeof until === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(until)
            && until < new Date().toISOString().slice(0, 10);
    }

    /* The VIX file is one reading for the whole page: a regime step, a curve shape and a percentile */
    function normalizeRegime(raw) {
        if (!raw || raw.schema !== 1 || raw.layer !== 'vix' || typeof raw.report_date !== 'string' || expired(raw)) return null;
        const reportDate = new Date(`${raw.report_date}T00:00:00Z`);
        const rank = raw.vix_percentile;
        const known = (labels, key) => typeof key === 'string' && Object.prototype.hasOwnProperty.call(labels, key);
        if (Number.isNaN(reportDate.getTime()) || !known(T.regimes, raw.regime)
            || !known(T.curves, raw.curve) || !Number.isInteger(rank) || rank < 0 || rank > 100) return null;
        return { regime: raw.regime, curve: raw.curve, rank, reportDate };
    }

    /* A layer with its own file replaces that column; if the file is missing the column reads "no data" */
    function applyLayer(data, layer, raw) {
        const reportDate = raw && typeof raw.report_date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(raw.report_date)
            ? new Date(`${raw.report_date}T00:00:00Z`)
            : null;
        const valid = reportDate && !Number.isNaN(reportDate.getTime())
            && reportDate.toISOString().slice(0, 10) === raw.report_date
            && raw.schema === 1 && raw.layer === layer.id && !expired(raw)
            && raw.cells && typeof raw.cells === 'object';
        for (const instrument of data.instruments) {
            instrument.cells[layer.id] = normalizeCell(valid ? raw.cells[instrument.id] : null, layer);
        }
        if (valid && data.instruments.some(i => i.cells[layer.id].state !== 'na')) {
            layer.live = { source: text(raw.source, 24), reportDate };
        }
    }

    function liveLabel(layer, compact) {
        const date = reportFormat.format(layer.live.reportDate);
        return [layer.live.source, compact ? date : T.report(date)].filter(Boolean).join(', ');
    }

    /* Counted over the layers that have data; MIN_ALIGNED on one side still means at least that many have it */
    function consensus(instrument, voting) {
        const states = voting.map(layer => instrument.cells[layer.id].state);
        const bull = states.filter(s => s === 'bull').length;
        const bear = states.filter(s => s === 'bear').length;
        const lead = Math.max(bull, bear);
        return {
            states, bull, bear, lead,
            total: states.filter(s => s !== 'na').length,
            dir: bull > bear ? 'bull' : bear > bull ? 'bear' : 'flat',
            aligned: lead >= MIN_ALIGNED && Math.min(bull, bear) === 0
        };
    }

    /* ── Building blocks ── */
    function glyph() { return el('span', { class: 'cmx-glyph', 'aria-hidden': 'true' }); }

    function meter(level) {
        return el('span', { class: 'cmx-meter', 'data-level': String(level), 'aria-hidden': 'true' },
            el('i'), el('i'), el('i'));
    }

    function mark(cell) { return cell.state === 'ctx' ? meter(cell.level) : glyph(); }

    function stateLabel(cell) {
        return cell.state === 'ctx' ? (cell.scale || VOL_LABELS)[cell.level] : STATE_LABELS[cell.state];
    }

    function scoreText(c) { return c.total ? `${c.lead}/${c.total}` : '—'; }

    function shortMetric(cell) {
        const metric = cell.metric || (cell.state === 'flat' ? stateLabel(cell) : '');
        return metric.replace(/медведи (\d+%)/, '$1 медв.').replace('нейтрально', 'нейтр.');
    }

    /* ── Matrix ── */
    function renderMatrix() {
        const { layers, instruments } = snapshot;
        const horizonRow = el('div', { class: 'cmx-row', 'aria-hidden': 'true' }, el('span'));
        for (let i = 0; i < layers.length;) {
            let span = 1;
            while (i + span < layers.length && layers[i + span].horizon === layers[i].horizon) span++;
            const head = el('span', { class: 'cmx-horizon', text: HORIZONS[layers[i].horizon] });
            head.style.gridColumn = `span ${span}`;
            horizonRow.append(head);
            i += span;
        }

        const headRow = el('div', { class: 'cmx-row' }, el('span'));
        for (const layer of layers) {
            headRow.append(el('button', {
                class: `cmx-col${layer.live ? ' is-live' : ''}`, type: 'button', 'data-layer': layer.id,
                'aria-label': T.focusLayer(layer.label), 'aria-pressed': 'false'
            },
                el('span', { class: 'cmx-long', text: layer.label }),
                el('span', { class: 'cmx-short', text: layer.short })));
        }
        headRow.append(el('span', { class: 'cmx-col', text: T.consensus }));

        const rows = instruments.map((instrument, index) => {
            const c = instrument.consensus;
            const row = el('div', { class: `cmx-row${c.aligned ? ' is-aligned' : ''}`, 'data-r': String(index), 'data-market': instrument.id });
            row.append(el('button', {
                class: 'cmx-btn cmx-name', type: 'button', 'data-kind': 'row',
                'aria-label': `${instrument.name}: ${T.wholeMarket}`
            }, el('span', { class: 'cmx-ticker', text: instrument.id }),
               el('span', { class: 'cmx-fullname', text: instrument.name })));

            for (const layer of layers) {
                const cell = instrument.cells[layer.id];
                const metric = shortMetric(cell);
                row.append(el('button', {
                    class: 'cmx-btn cmx-cell', type: 'button', 'data-kind': 'cell',
                    'data-layer': layer.id, 'data-s': cell.state,
                    'aria-label': `${instrument.name}, ${layer.label}: ${stateLabel(cell)}${cell.metric ? `, ${cell.metric}` : ''}`
                }, mark(cell), metric && el('span', { class: 'cmx-metric', text: metric })));
            }

            const bar = el('span', { class: 'cmx-bar', 'aria-hidden': 'true' });
            for (const state of c.states) bar.append(el('i', { 'data-s': state }));
            row.append(el('button', {
                class: 'cmx-btn cmx-sum', type: 'button', 'data-kind': 'row',
                'aria-label': `${instrument.name}, ${T.consensus}: ${scoreText(c)} ${DIRECTION_WORDS[c.dir] || ''}${c.aligned ? `, ${T.aligned}` : ''}`
            }, bar, el('span', { class: 'cmx-score' },
                el('span', { text: scoreText(c) }),
                el('span', { class: 'cmx-score-dir', 'data-s': c.dir }, glyph()))));
            return row;
        });

        grid.replaceChildren(horizonRow, headRow, ...rows);
        renderVisit();
    }

    const visitKey = 'investrolog.matrix.visit.v1';
    // A tab refresh must still compare against the visit before this page load.
    let previousVisit;
    try { previousVisit = JSON.parse(localStorage.getItem(visitKey)); } catch (_) {}
    const visitButton = el('button', { class: 'cmx-visit', type: 'button', 'aria-pressed': 'false', hidden: true });
    const changes = el('div', { class: 'cmx-changes', hidden: true });
    grid.before(visitButton, changes);

    // A home page load alone is not a visit to the matrix.
    const seen = new IntersectionObserver(entries => {
        if (entries.at(-1).intersectionRatio < 0.25 || document.hidden || !snapshot || snapshot.demo || snapshot.missing.length) return;
        const states = {};
        for (const market of snapshot.instruments) {
            for (const layer of snapshot.voting) {
                const state = market.cells[layer.id].state;
                if (state !== 'na') states[`${market.id}.${layer.id}`] = state;
            }
        }
        try { localStorage.setItem(visitKey, JSON.stringify({ at: Date.now(), states })); } catch (_) {}
        seen.disconnect();
    }, { threshold: 0.25 });

    function renderVisit() {
        if (snapshot.demo) return;
        const previous = previousVisit;
        seen.observe(grid);
        if (!Number.isSafeInteger(previous?.at) || previous.at <= 0 || previous.at > Date.now() || !previous.states) return;
        const date = T.eventTime(stampFormat.format(previous.at));
        changes.replaceChildren(el('span', { text: T.deltaTitle(date) }));
        let count = 0, comparable = 0;
        for (const button of grid.querySelectorAll('.cmx-cell')) {
            const market = button.parentElement.dataset.market;
            const layer = snapshot.voting.find(item => item.id === button.dataset.layer);
            if (!layer || button.dataset.s === 'na') continue;
            const was = previous.states[`${market}.${layer.id}`];
            if (!['bull', 'flat', 'bear'].includes(was)) continue;
            comparable++;
            if (was === button.dataset.s) continue;
            count++;
            button.classList.add('visit-change');
            const jump = el('button', {
                type: 'button', text: `${market} · ${layer.label}: ${STATE_LABELS[was]} → ${STATE_LABELS[button.dataset.s]}`
            });
            jump.onclick = () => {
                button.focus({ preventScroll: true });
                button.click();
            };
            changes.append(jump);
        }
        if (!count) changes.append(el('span', {
            text: !comparable ? T.deltaUnavailable : snapshot.partial ? T.deltaPartial : T.deltaNone
        }));
        visitButton.textContent = `${T.visit} · ${count}`;
        visitButton.hidden = false;
    }

    function setVisit(enabled) {
        changes.hidden = !enabled;
        visitButton.setAttribute('aria-pressed', String(enabled));
        grid.parentElement.classList.toggle('is-visit', enabled);
    }
    visitButton.onclick = () => {
        if (filter !== 'all') {
            filter = 'all';
            applyFilter();
        }
        setVisit(changes.hidden);
    };

    /* ── First-screen strip: one tile per market, linking to its page ── */
    function renderToday(data) {
        const strip = document.getElementById('today');
        const tiles = document.getElementById('todayGrid');
        const count = document.getElementById('todayCount');
        if (!strip || !tiles || !count) return;
        strip.hidden = false;
        if (!data) {
            count.textContent = T.unavailable;
            const button = el('button', { type: 'button', class: 'cmx-retry', text: T.retry });
            button.addEventListener('click', refresh);
            tiles.replaceChildren(button);
            return;
        }
        const { instruments } = data;
        const aligned = instruments.filter(i => i.consensus.aligned).length;
        count.textContent = data.partial ? T.partial : aligned ? T.todayAligned(aligned, instruments.length) : T.todayNone;
        tiles.replaceChildren(...instruments.map(instrument => {
            const c = instrument.consensus;
            const bar = el('span', { class: 'cmx-bar', 'aria-hidden': 'true' });
            for (const state of c.states) bar.append(el('i', { 'data-s': state }));
            const score = `${scoreText(c)} ${DIRECTION_WORDS[c.dir] || ''}`.trim();
            return el('a', {
                class: `today-tile${c.aligned ? ' is-aligned' : ''}`,
                'aria-label': `${instrument.id} ${instrument.name}, ${T.consensus}: ${score}${c.aligned ? `, ${T.aligned}` : ''}`,
                href: `${LANG === 'en' ? '/en' : ''}/markets/${instrument.id.toLowerCase()}/`
            }, el('span', { class: 'today-top' },
                el('span', { class: 'today-ticker', text: instrument.id }),
                el('span', { class: 'today-name', text: instrument.name })),
            bar,
            el('span', { class: 'today-score', text: score }));
        }));
    }

    function dataRows() { return [...grid.querySelectorAll('.cmx-row[data-r]')]; }

    function applyFilter() {
        let visible = 0;
        for (const row of dataRows()) {
            row.hidden = filter === 'aligned' && !snapshot.instruments[Number(row.dataset.r)].consensus.aligned;
            if (!row.hidden) visible++;
        }
        statusEl.hidden = visible > 0;
        if (!visible) statusEl.textContent = snapshot.partial ? T.partial : T.noneAligned;
        document.querySelectorAll('.cmx-filter-btn').forEach(btn => {
            btn.setAttribute('aria-pressed', String(btn.dataset.filter === filter));
        });
        const active = grid.querySelector('.cmx-btn.is-active');
        const firstVisible = dataRows().find(row => !row.hidden);
        const target = active && !active.parentElement.hidden
            ? active
            : firstVisible && firstVisible.querySelector('.cmx-name');
        if (!target) {
            detailEl.hidden = true;
            grid.querySelector('.cmx-reader')?.remove();
        } else if (target !== active || detailEl.hidden) select(target);
    }

    /* ── Reading panel ── */
    function closedBlock(body, moduleUrl, moduleLabel) {
        const links = el('div', { class: 'cmx-closed-links' },
            el('a', { class: 'btn', href: TERMINAL_URL, text: T.openTerminal }),
            // main.js opens the module window for a[data-module] when the page has the module's card
            moduleUrl
                ? el('a', { class: 'btn', href: moduleUrl, target: '_blank', rel: 'noopener noreferrer', 'data-module': moduleLabel, text: T.aboutModule })
                : el('a', { class: 'btn external-link', href: BOT_URL, target: '_blank', rel: 'noopener noreferrer', text: T.bot }));
        return el('div', { class: 'cmx-closed' },
            el('span', { class: 'cmx-detail-kicker', text: T.inTerminal }),
            el('p', { text: body }), links);
    }

    function verdict(c) {
        if (c.aligned) return T.verdictAligned(c, DIRECTION_WORDS[c.dir]);
        if (c.bull && c.bear) return T.verdictSplit(c);
        if (c.lead) return T.verdictShort(c, DIRECTION_WORDS[c.dir], MIN_ALIGNED);
        return c.total ? T.verdictNone : T.verdictNoData;
    }

    function renderRowDetail(instrument) {
        const c = instrument.consensus;
        const lines = el('ul', { class: 'cmx-lines' });
        const context = el('ul', { class: 'cmx-lines' });
        for (const layer of snapshot.layers) {
            const cell = instrument.cells[layer.id];
            const body = cell.state === 'na'
                ? STATE_LABELS.na
                : [cell.metric, cell.note || stateLabel(cell)].filter(Boolean).join(' — ');
            const list = layer.votes ? lines : context;
            list.append(el('li', { class: 'cmx-line' },
                el('span', { class: 'cmx-line-label', text: layer.label }),
                el('span', { class: 'cmx-line-mark', 'data-s': cell.state }, mark(cell)),
                el('span', { text: body })));
        }
        const chip = c.aligned
            ? el('span', { class: 'cmx-state is-aligned', 'data-s': c.dir }, glyph(), el('span', { text: T.aligned }))
            : el('span', { class: 'cmx-state', text: c.total ? T.notAligned : STATE_LABELS.na });
        const historyLink = /^[A-Z0-9]+$/.test(instrument.id) && el('a', {
            class: 'cmx-history', text: T.history,
            href: `/${LANG === 'en' ? 'en/' : ''}markets/${instrument.id.toLowerCase()}/`
        });
        const ngCalcLink = LANG !== 'en' && instrument.id === 'NG' && el('a', {
            class: 'cmx-history', text: 'Калькулятор NG ↔ MOEX',
            href: '/ng-moex/'
        });
        return [
            el('div', { class: 'market-summary' },
                el('div', null,
                    el('h3', { class: 'cmx-detail-title' }, el('span', { text: instrument.name }), chip),
                    el('p', { class: 'cmx-detail-text', text: verdict(c) })),
                (historyLink || ngCalcLink) && el('div', { class: 'cmx-history-links' }, historyLink, ngCalcLink)),
            el('div', null,
                el('div', { class: 'cmx-detail-kicker', text: `${instrument.id} · ${T.voters}` }), lines),
            el('div', { class: 'cmx-context' },
                el('div', { class: 'cmx-detail-kicker', text: T.context }), context,
                el('div', { class: 'cmx-closed' },
                    el('span', { class: 'cmx-detail-kicker', text: T.demoTitle }),
                    el('p', { text: T.rowClosed }),
                    el('a', { class: 'btn', href: '#demo', text: T.demoLink })))
        ];
    }

    function wasLine(cell) {
        const before = cell.was || cell.previousMetric;
        if (!before) return null;
        const label = [stateLabel(before), before.metric].filter(Boolean).join(' · ');
        return el('p', { class: 'cmx-detail-was', text: T.was(reportFormat.format(snapshot.previous.date), label) });
    }

    function renderCellDetail(instrument, layer) {
        const cell = instrument.cells[layer.id];
        const chip = el('span', { class: 'cmx-state', 'data-s': cell.state }, mark(cell),
            el('span', { text: [stateLabel(cell), cell.metric].filter(Boolean).join(' · ') }));
        const note = cell.state === 'na' ? (layer.source && !layer.live ? T.missing(layer.label) : T.notCovered) : cell.note;
        const origin = layer.live ? liveLabel(layer) : snapshot.demo ? T.demo : '';
        const closed = layer.closed ? layer.closed.charAt(0).toUpperCase() + layer.closed.slice(1) + '.' : '';
        const ngCellLink = LANG !== 'en' && instrument.id === 'NG' && (layer.id === 'options' || layer.id === 'moex') && el('a', {
            class: 'cmx-history', text: 'Перевести уровни NYMEX ↔ MOEX',
            href: '/ng-moex/'
        });
        return [
            el('div', null,
                el('span', { class: 'cmx-detail-kicker', text: [HORIZONS[layer.horizon], layer.label, origin].filter(Boolean).join(' · ') }),
                el('h3', { class: 'cmx-detail-title' }, el('span', { text: instrument.name }), chip),
                note && el('p', { class: 'cmx-detail-text', text: note }),
                wasLine(cell),
                layer.about && el('p', { class: 'cmx-detail-about', text: layer.about }),
                ngCellLink),
            closedBlock(closed || T.cellClosed, layer.id === 'moex' ? BOT_URL : layer.url, layer.label)
        ];
    }

    function nudgeElement(element) {
        if (!element || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)) return;
        element.classList.remove('is-nudge');
        void element.offsetWidth;
        element.classList.add('is-nudge');
        const finish = event => {
            if (event.target !== element) return;
            element.classList.remove('is-nudge');
            element.removeEventListener('animationend', finish);
        };
        element.addEventListener('animationend', finish);
    }

    function cellKey(button) {
        if (!button) return null;
        return { market: button.parentElement.dataset.market, layer: button.dataset.layer, sum: button.classList.contains('cmx-sum') };
    }

    function findCell(key) {
        if (!key) return null;
        const row = dataRows().find(r => r.dataset.market === key.market);
        if (!row || row.hidden) return null;
        if (!key.layer) return row.querySelector(key.sum ? '.cmx-sum' : '.cmx-name');
        return [...row.querySelectorAll('.cmx-cell')].find(b => b.dataset.layer === key.layer);
    }

    function renderReader(row, instrument, layer) {
        grid.querySelector('.cmx-reader')?.remove();
        const close = el('button', { type: 'button', text: T.collapse });
        const reader = el('div', { class: 'cmx-reader' },
            el('strong', { text: `${instrument.id} · ${instrument.name}` }), close);
        close.onclick = () => {
            reader.remove();
            row.querySelector('.is-active')?.focus();
        };
        const cells = row.querySelectorAll('.cmx-cell');
        snapshot.layers.forEach((item, index) => {
            const cell = instrument.cells[item.id];
            const option = el('button', {
                type: 'button', class: 'metric-option', 'aria-pressed': String(item === layer)
            }, el('span', { text: item.label }), el('b', { text: shortMetric(cell) || '—' }));
            option.onclick = () => {
                cells[index].click();
                grid.querySelector('.metric-option[aria-pressed=true]')?.focus({ preventScroll: true });
            };
            reader.append(option);
        });
        reader.append(el('a', { href: '#demo', text: LANG === 'en' ? 'NG demo' : 'Демо NG' }));
        if (layer) {
            const note = detailEl.querySelector('.cmx-detail-text');
            if (note) reader.append(note.cloneNode(true));
            reader.append(detailEl.querySelector('.cmx-closed').cloneNode(true));
        }
        row.after(reader);
    }

    function select(button, animate = true) {
        const row = button.parentElement;
        const instrument = snapshot.instruments[Number(row.dataset.r)];
        if (!instrument) return;
        selection = cellKey(button);
        grid.querySelectorAll('.cmx-btn.is-active').forEach(b => b.classList.remove('is-active'));
        button.classList.add('is-active');
        const layer = button.dataset.kind === 'cell' && snapshot.layers.find(l => l.id === button.dataset.layer);
        detailEl.replaceChildren(...(layer ? renderCellDetail(instrument, layer) : renderRowDetail(instrument)));
        detailEl.hidden = false;
        renderReader(row, instrument, layer);
        if (animate) nudgeElement(detailEl);
    }

    /* ── Stamp + events ── */
    const stampFormat = new Intl.DateTimeFormat(T.locale, {
        day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: MSK
    });
    const reportFormat = new Intl.DateTimeFormat(T.locale, { day: 'numeric', month: 'short', timeZone: 'UTC' });
    const eventFormat = new Intl.DateTimeFormat(T.locale, {
        weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: MSK
    });

    /* The Moscow date as YYYY-MM-DD, built from parts: the order a locale prints them in is not a contract */
    const mskDate = new Intl.DateTimeFormat('en-US', { timeZone: MSK, year: 'numeric', month: '2-digit', day: '2-digit' });
    const mskDay = {
        format(at) {
            const part = Object.fromEntries(mskDate.formatToParts(at).map(p => [p.type, p.value]));
            return `${part.year}-${part.month}-${part.day}`;
        }
    };

    /* An empty strip is stated in words, but only by a calendar written on this Moscow day: a stale file stays silent */
    function emptyDay(events, writtenOn, now) {
        if (writtenOn !== mskDay.format(now)) return null;
        if (events.some(e => e.at.getTime() > now)) return null;
        return events.some(e => mskDay.format(e.at) === mskDay.format(now)) ? 'done' : 'none';
    }

    function countdown(ms) {
        const minutes = Math.floor(ms / 60000);
        const d = Math.floor(minutes / 1440), h = Math.floor((minutes % 1440) / 60), m = minutes % 60;
        if (d) return T.inDays(d, h);
        if (h) return T.inHours(h, m);
        return T.inMinutes(Math.max(m, 1));
    }

    function renderEvents() {
        const box = document.getElementById('cmxEvents');
        const list = document.getElementById('cmxEventsList');
        if (!box || !list) return;
        const now = Date.now();
        const upcoming = snapshot.events.filter(e => e.at.getTime() > now).slice(0, MAX_EVENTS);
        list.replaceChildren(...upcoming.map(e => el('li', null,
            el('b', { text: e.title }),
            ` ${e.asset ? `· ${e.asset} ` : ''}· ${T.eventTime(eventFormat.format(e.at))} · `,
            el('span', { class: 'cmx-in', text: countdown(e.at.getTime() - now) }))));
        const empty = emptyDay(snapshot.events, snapshot.eventsDay, now);
        if (empty) list.replaceChildren(el('li', { text: empty === 'done' ? T.eventsDone : T.eventsNone }));
        box.hidden = !upcoming.length && !empty;
    }

    function renderRegime() {
        const r = snapshot.regime;
        if (!r) return;
        grid.before(el('p', { class: 'cmx-regime', 'data-regime': r.regime },
            el('span', { class: 'cmx-regime-title', text: T.regimeTitle }),
            el('b', { text: T.regimes[r.regime] }),
            ` · ${T.curves[r.curve]} · ${T.regimeRank(r.rank)} · ${T.regimeDate(reportFormat.format(r.reportDate))}`));
    }

    /* What moved since the last finished day of the archive: new and lost consensus first, then the number of cells */
    function renderDelta() {
        const p = snapshot.previous;
        if (!p) {
            grid.before(el('p', { class: 'cmx-delta', text: T.deltaUnavailable }));
            return;
        }
        const gained = [], lost = [];
        for (const instrument of snapshot.instruments) {
            const c = instrument.consensus, before = instrument.alignedBefore;
            if (before === undefined) continue;
            if (c.aligned && before !== c.dir) gained.push(el('b', { text: T.deltaAligned(instrument.id, DIRECTION_WORDS[c.dir]) }));
            else if (!c.aligned && before) lost.push(el('span', { text: T.deltaLost(instrument.id) }));
        }
        const cells = snapshot.instruments.flatMap(i => Object.values(i.cells));
        const signals = cells.filter(cell => cell.was).length;
        const updated = snapshot.instruments.filter(i => Object.values(i.cells).some(cell => cell.previousMetric));
        const strip = el('p', { class: 'cmx-delta' },
            el('span', { class: 'cmx-delta-title', text: T.deltaTitle(reportFormat.format(p.date)) }));
        if (signals) strip.append(el('span', null, el('i', { class: 'cmx-delta-mark', 'aria-hidden': 'true' }), T.deltaCells(signals)));
        else if (!gained.length && !lost.length) strip.append(el('span', { text: snapshot.missing.length ? T.deltaPartial : T.deltaNone }));
        if (updated.length) strip.append(el('span', { text: T.deltaMetrics(updated.map(i => i.id).join(', ')) }));
        strip.append(...gained, ...lost);
        grid.before(strip);
    }

    function renderMeta() {
        const demo = document.getElementById('cmxDemo');
        const stamp = document.getElementById('cmxStamp');
        const live = snapshot.layers.filter(layer => layer.live);
        if (demo) {
            demo.hidden = !snapshot.demo;
            demo.textContent = live.length ? T.demoExcept(live.map(layer => layer.label).join(', ')) : T.demoBadge;
        }
        if (!stamp) return;
        if (live.length) stamp.textContent = live.map(layer => `${layer.label}: ${liveLabel(layer, layer.id !== 'cot')}`).join(' · ');
        else stamp.textContent = snapshot.generatedAt ? T.snapshot(stampFormat.format(snapshot.generatedAt)) : '';
    }

    /* ── Wiring ── */
    let pinnedColumn = '';
    function highlight(target) {
        const column = target?.dataset.layer || pinnedColumn;
        const row = target?.closest('.cmx-row[data-r]');
        for (const item of grid.querySelectorAll('[data-layer]')) {
            const same = item.dataset.layer === column;
            item.classList.toggle('in-focus', same || item.parentElement === row);
            item.classList.toggle('muted-cell', !!column && !same && item.parentElement !== row);
            if (item.classList.contains('cmx-col')) item.setAttribute('aria-pressed', String(item.dataset.layer === pinnedColumn));
        }
    }
    grid.addEventListener('pointerover', event => {
        if (event.pointerType === 'mouse') highlight(event.target.closest('.cmx-btn, button.cmx-col'));
    });
    grid.addEventListener('pointerleave', () => highlight(null));
    grid.addEventListener('focusin', event => highlight(event.target.closest('.cmx-btn, button.cmx-col')));
    grid.addEventListener('focusout', () => highlight(null));
    grid.addEventListener('click', event => {
        const header = event.target.closest('button.cmx-col');
        if (header) {
            pinnedColumn = pinnedColumn === header.dataset.layer ? '' : header.dataset.layer;
            highlight(null);
            return;
        }
        const button = event.target.closest('.cmx-btn');
        if (!button || !snapshot) return;
        pinnedColumn = '';
        highlight(button);
        select(button);
        const target = window.matchMedia('(max-width: 768px)').matches ? grid.querySelector('.cmx-reader') : detailEl;
        target.scrollIntoView({ block: 'nearest', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
    });

    grid.addEventListener('keydown', event => {
        if (event.key === 'Escape') {
            pinnedColumn = '';
            highlight(null);
        }
        const step = ARROWS[event.key];
        const button = step && event.target.closest('.cmx-btn');
        if (!button) return;
        const rows = dataRows().filter(row => !row.hidden);
        const r = rows.indexOf(button.parentElement) + step[1];
        const c = [...button.parentElement.children].indexOf(button) + step[0];
        const next = rows[r] && rows[r].children[c];
        if (next) {
            event.preventDefault();
            next.focus();
        }
    });

    document.querySelectorAll('.cmx-filter-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            setVisit(false);
            if (!snapshot || btn.dataset.filter === filter) return;
            filter = btn.dataset.filter;
            applyFilter();
        });
    });

    const subscribeForm = document.getElementById('subscribe');
    if (subscribeForm) {
        const input = document.getElementById('subscribeEmail');
        const status = document.getElementById('subscribeStatus');
        const button = subscribeForm.querySelector('button[type="submit"]');
        const say = (text, kind) => {
            status.textContent = text;
            status.className = 'subscribe-status' + (kind ? ` is-${kind}` : '');
            if (kind === 'ok') nudgeElement(status);
        };
        const post = (action, body) => fetch(`${SUBSCRIBE_URL}?action=${action}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        // A link in a letter opens this page with a token; the page hands it to the function.
        const query = new URLSearchParams(location.search);
        const linkAction = ['confirm', 'unsubscribe'].find(name => query.get(name));
        if (linkAction) {
            const outcomes = {
                confirmed: [T.subscriptionConfirmed, 'ok'],
                unsubscribed: [T.subscriptionUnsubscribed, ''],
                expired: [T.subscriptionExpired, 'error']
            };
            const token = query.get(linkAction);
            history.replaceState(null, '', location.pathname + location.hash);
            post(linkAction, { token })
                .then(response => (response.ok ? response.json() : {}))
                .then(answer => say(...(outcomes[answer.result] || [T.subscribeFailed, 'error'])))
                .catch(() => say(T.subscribeFailed, 'error'));
        }
        subscribeForm.addEventListener('submit', async event => {
            event.preventDefault();
            if (!input.value.trim() || !input.checkValidity()) {
                say(T.subscribeInvalid, 'error');
                return;
            }
            button.disabled = true;
            say('', '');
            try {
                const response = await post('subscribe', {
                    email: input.value.trim(),
                    lang: LANG,
                    website: subscribeForm.elements.website.value
                });
                if (response.ok) say(T.subscribeSent, 'ok');
                else if (response.status === 400) say(T.subscribeInvalid, 'error');
                else if (response.status === 429) say(T.subscribeRate, 'error');
                else say(T.subscribeFailed, 'error');
            } catch (error) {
                say(T.subscribeFailed, 'error');
            } finally {
                button.disabled = false;
            }
        });
    }

    async function fetchJson(url) {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
        try {
            const response = await fetch(url, { signal: controller.signal, cache: 'no-cache' });
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return await response.json();
        } finally {
            clearTimeout(timer);
        }
    }

    /* The archive day closes at the cut-off: before it "the previous day" is yesterday's file, after it today's */
    function previousDay(days, now) {
        const current = new Date(now.getTime() + (24 - ARCHIVE_CUTOFF_HOUR_UTC) * 3600000).toISOString().slice(0, 10);
        const earlier = (Array.isArray(days) ? days : [])
            .filter(day => typeof day === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(day) && day < current).sort();
        return earlier.length ? earlier[earlier.length - 1] : null;
    }

    async function loadPrevious() {
        const index = await fetchJson(`${ARCHIVE_URL}/index.json`);
        const day = previousDay(index && index.days, new Date());
        if (!day) return null;
        const raw = await fetchJson(`${ARCHIVE_URL}/${day}.json`);
        if (!raw || raw.schema !== 1 || raw.date !== day || !raw.markets || typeof raw.markets !== 'object') return null;
        return { date: new Date(`${day}T00:00:00Z`), markets: raw.markets };
    }

    /* A cell counts as changed only when both days have data: a layer that went silent is not a market move */
    function applyPrevious(data, previous) {
        if (!previous) return;
        for (const instrument of data.instruments) {
            const market = previous.markets[instrument.id];
            if (!market || !market.cells || typeof market.cells !== 'object') continue;
            let comparable = false;
            let sameVoters = true;
            for (const layer of data.layers) {
                const cell = instrument.cells[layer.id];
                const was = normalizeCell(market.cells[layer.id], layer);
                if (layer.votes && (cell.state === 'na') !== (was.state === 'na')) sameVoters = false;
                if (cell.state === 'na' || was.state === 'na') continue;
                comparable = true;
                if (cell.state !== was.state || cell.level !== was.level) cell.was = was;
                else if (cell.metric && was.metric && cell.metric !== was.metric) cell.previousMetric = was;
            }
            if (!comparable) continue;
            data.previous = previous;
            const c = market.consensus;
            if (sameVoters && c && typeof c.aligned === 'boolean') instrument.alignedBefore = c.aligned ? c.dir : null;
        }
    }

    async function loadSnapshot(onConsensus) {
        const data = normalizeSnapshot(await fetchJson(SNAPSHOT_URL));
        const optional = (source, name) => source
            ? fetchJson(source).catch(error => {
                console.warn(`Consensus matrix: ${name}:`, error);
                return null;
            })
            : null;
        const loadLayer = async layer => {
            if (layer.source) applyLayer(data, layer, await optional(layer.source, `layer ${layer.id}`));
        };
        const votes = Promise.all(data.voting.map(loadLayer));
        const context = Promise.all([
            optional(data.eventsSource, 'calendar'),
            optional(data.regimeSource, 'VIX regime'),
            ...data.layers.filter(layer => !layer.votes).map(loadLayer)
        ]);
        await votes;
        for (const instrument of data.instruments) instrument.consensus = consensus(instrument, data.voting);
        if (!data.instruments.some(i => i.consensus.total)) throw new Error('No voting data available');
        const empty = data.instruments.filter(i => !i.consensus.total);
        data.partial = data.voting.some(layer => layer.source && !layer.live) || empty.length > 0;
        if (onConsensus) onConsensus(data);

        const [events, regime] = await context;
        const missing = data.layers.filter(layer => layer.source && !layer.live);
        data.missing = [...missing.map(layer => layer.label), ...empty.map(i => i.id)];
        data.events = normalizeEvents(events);
        /* The day the calendar was last written: only a file of today may say "nothing today" */
        data.eventsDay = data.events.valid && typeof events.report_date === 'string' ? events.report_date : null;
        data.regime = normalizeRegime(regime);
        return data;
    }

    /* The archive never holds back the matrix: the marks arrive on top of a page that already works */
    function showPrevious(previous) {
        applyPrevious(snapshot, previous);
        renderDelta();
        if (!snapshot.previous) return;
        for (const button of grid.querySelectorAll('.cmx-cell')) {
            const instrument = snapshot.instruments[Number(button.parentElement.dataset.r)];
            if (!instrument.cells[button.dataset.layer].was) continue;
            button.classList.add('is-changed');
            button.setAttribute('aria-label', `${button.getAttribute('aria-label')}, ${T.changed}`);
        }
        /* The open card gets its line in place: rebuilding it would drop the keyboard focus inside */
        const active = grid.querySelector('.cmx-cell.is-active');
        const about = active && detailEl.querySelector('.cmx-detail-about');
        const line = active && wasLine(snapshot.instruments[Number(active.parentElement.dataset.r)].cells[active.dataset.layer]);
        if (line) about ? about.before(line) : detailEl.firstElementChild.append(line);
    }

    /* The matrix grows after the browser has jumped to #access or #contact: put the anchor back unless the reader moved */
    let moved = false;
    for (const type of ['wheel', 'touchmove', 'keydown', 'pointerdown']) {
        addEventListener(type, () => { moved = true; }, { once: true, passive: true });
    }
    function keepAnchor() {
        const target = !moved && location.hash.length > 1 && document.getElementById(location.hash.slice(1));
        if (target) target.scrollIntoView({ behavior: 'auto' });
    }

    const frame = grid.parentElement;
    let eventsTimer;
    let suspended = false;
    window.addEventListener('musicviewhide', () => {
        suspended = true;
        clearInterval(eventsTimer);
    }, { once: true });
    function resetStrips() {
        seen.disconnect();
        setVisit(false);
        visitButton.hidden = true;
        pinnedColumn = '';
        clearInterval(eventsTimer);
        frame.querySelectorAll('.cmx-regime, .cmx-delta').forEach(node => node.remove());
    }

    // Share the validated snapshot with the demo. Option walls are independent
    // of the voting layers and must never delay the matrix or its retry button.
    function updateDemo(data) {
        const gas = data?.instruments.find(item => item.id === 'NG');
        const detail = {
            events: data && !data.demo ? data.events : [],
            layers: gas && !data.demo ? data.layers : [],
            gas: data?.demo ? null : gas,
            verdict: gas ? verdict(gas.consensus) : '',
            bridge: fetchJson('/next/layers/ng_bridge.json').catch(() => null)
        };
        document.dispatchEvent(new CustomEvent('matrixsnapshot', { detail }));
    }

    async function refresh() {
        if (suspended || retry.disabled) return;
        retry.disabled = true;
        const todayRetry = document.querySelector('#todayGrid .cmx-retry');
        if (todayRetry) {
            todayRetry.disabled = true;
            todayRetry.textContent = T.loading;
        }
        if (!notice.hidden) message.textContent = T.loading;
        const previous = loadPrevious().catch(error => {
            console.warn('Consensus matrix: archive:', error);
            return null;
        });
        try {
            // Only the initial paint can run ahead of the matrix. Refresh both together.
            const firstPaint = !snapshot;
            const data = await loadSnapshot(firstPaint ? renderToday : null);
            if (suspended) return;
            const focused = document.activeElement;
            const focusedCell = grid.contains(focused) ? cellKey(focused) : null;
            const comparingVisits = !changes.hidden;
            resetStrips();
            snapshot = data;
            frame.classList.remove('is-unavailable');
            showNotice(data.missing.length ? T.missingBrief(data.missing.join(', ')) : '');
            renderMeta();
            renderRegime();
            renderMatrix();
            if (comparingVisits && !visitButton.hidden) setVisit(true);
            if (!firstPaint) renderToday(data);
            const preferred = findCell(selection);
            const aligned = grid.querySelector('.cmx-row.is-aligned .cmx-name');
            select(preferred || aligned || grid.querySelector('.cmx-name'), false);
            applyFilter();
            if (focusedCell) findCell(focusedCell)?.focus({ preventScroll: true });
            if (focused?.href && !focused.isConnected) {
                const links = document.querySelectorAll('#cmxDetail a, #todayGrid a');
                [...links].find(link => link.href === focused.href)?.focus({ preventScroll: true });
            }
            renderEvents();
            updateDemo(data);
            if (data.events.length || data.eventsDay) eventsTimer = setInterval(renderEvents, 60000);
            keepAnchor();
            previous.then(archive => {
                if (suspended || snapshot !== data) return;
                showPrevious(archive);
                keepAnchor();
            });
        } catch (error) {
            if (suspended) return;
            console.warn('Consensus matrix:', error);
            snapshot = null;
            resetStrips();
            frame.classList.add('is-unavailable');
            grid.replaceChildren();
            statusEl.hidden = detailEl.hidden = true;
            renderToday(null);
            updateDemo(null);
            const events = document.getElementById('cmxEvents');
            if (events) events.hidden = true;
            showNotice(T.unavailable);
            keepAnchor();
        } finally {
            retry.disabled = false;
        }
    }
    retry.addEventListener('click', refresh);
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') refresh();
    });
    window.addEventListener('pageshow', event => {
        if (event.persisted) refresh();
    });
    refresh();
})();
