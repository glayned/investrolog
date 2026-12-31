(() => {
    'use strict';
    const get = id => document.getElementById(id);
    const en = document.documentElement.lang === 'en';
    const locale = en ? 'en-GB' : 'ru-RU';
    const date = new Intl.DateTimeFormat(locale, { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
    const price = new Intl.NumberFormat(locale, { minimumFractionDigits: 3, maximumFractionDigits: 3 });
    const count = new Intl.NumberFormat(locale);
    const loading = en ? 'Loading NG data…' : 'Загружаем данные NG…';
    const noLayers = en ? 'NG layers unavailable. Try again later.' : 'Слои NG недоступны. Попробуйте позже.';
    const noWalls = en ? 'No current NG option report.' : 'Актуальный отчёт по опционам NG недоступен.';

    function node(tag, text, className) {
        const element = document.createElement(tag);
        element.textContent = text;
        if (className) element.className = className;
        return element;
    }

    function press(button) {
        for (const item of button.parentElement.querySelectorAll('button')) {
            item.setAttribute('aria-pressed', String(item === button));
        }
    }

    const offers = {
        site: {
            name: en ? 'Website' : 'Сайт',
            price: 1000,
            short: en ? 'Advanced options and MCP' : 'Расширенные опционы и MCP',
            label: en ? 'Private website area' : 'Закрытый раздел сайта',
            title: en ? 'Check levels by strike' : 'Проверьте уровни по страйкам',
            purpose: en ? 'Compare positions across days or ask your AI agent to prepare a session brief.'
                : 'Сравните позиции за разные дни в браузере или поручите своему ИИ-агенту собрать сводку к сессии.',
            features: en ? ['Options for six markets', 'Open interest history by strike', 'Personal MCP key for AI agents']
                : ['Опционный модуль по шести рынкам', 'История открытого интереса по страйкам', 'Личный MCP-ключ для ИИ-агентов']
        },
        tg: {
            name: 'Telegram',
            price: 2000,
            short: en ? 'All modules and community' : 'Все модули и сообщество',
            label: 'DiTrade ◆ Terminal',
            title: en ? 'Spend less time gathering data' : 'Меньше времени на сбор данных',
            purpose: en ? 'Open your market brief to see what changed, where signals disagree and what to check before trading.'
                : 'Откройте сводку по своему рынку. Сразу видно, что изменилось, где сигналы расходятся и что проверить перед сделкой.',
            features: en
                ? ['Unlimited access to all Telegram modules', 'Timely updates on each layer, news and calendar events', 'Discuss scenarios and review mistakes with other traders in private']
                : ['Все модули Telegram без ограничений', 'Оперативные обновления по каждому слою, новости и календарь событий', 'Закрытый чат трейдеров для обсуждения сценариев и разбора ошибок'],
            summary: en ? 'All DiTrade ◆ Terminal modules, timely market analysis and a private trading community.'
                : 'Все модули DiTrade ◆ Terminal, оперативные разборы рынков и закрытое сообщество трейдеров.'
        },
        bundle: {
            name: en ? 'Website + Telegram' : 'Сайт + Telegram',
            price: 2500,
            short: en ? 'Terminal, options and MCP' : 'Терминал, опционы и MCP',
            summary: en ? 'All Telegram modules and community plus advanced options and MCP on the website. Save 500 ₽ every 30 days.'
                : 'Все модули и сообщество в Telegram, расширенные опционы и MCP на сайте. Экономия 500 ₽ за 30 дней.'
        }
    };

    function rubles(plan) {
        return count.format(plan.price) + ' ₽';
    }

    function selectPlan(key) {
        const plan = offers[key];
        press(get('prices').querySelector(`[data-offer="${key}"]`));
        get('summary').textContent = plan.summary || plan.features.join(' · ');
        get('continue').textContent = (en ? 'Continue for ' : 'Продолжить за ') + rubles(plan);
        get('continue').href = (en ? '/en' : '') + '/terminal/#plan-' + key;
    }

    for (const [key, plan] of Object.entries(offers)) {
        const button = node('button', '');
        button.dataset.offer = key;
        const amount = node('div', rubles(plan));
        amount.append(node('small', en ? ' / 30 days' : ' / 30 дней'));
        button.append(node('strong', plan.name), node('span', plan.short), amount);
        button.onclick = () => selectPlan(key);
        get('prices').append(button);
    }

    function showDemo(button) {
        const key = button.dataset.view;
        const plan = offers[key];
        press(button);
        get('site').hidden = key !== 'site';
        get('tg').hidden = key !== 'tg';
        get('channel').textContent = plan.label;
        get('promise').textContent = plan.title;
        get('purpose').textContent = plan.purpose;
        get('benefits').replaceChildren(...plan.features.map(feature => node('li', feature)));
        get('explore').hidden = key !== 'tg';
        get('amount').textContent = rubles(plan);
        get('choose').textContent = (en ? 'Choose ' : 'Выбрать ') + (key === 'site' ? (en ? 'website' : 'сайт') : 'Telegram');
        get('choose').onclick = () => {
            selectPlan(key);
            get('plans').scrollIntoView({ block: 'start' });
            get('prices').querySelector('[aria-pressed=true]').focus({ preventScroll: true });
        };
        selectPlan(key);
    }

    document.querySelectorAll('[data-view]').forEach(button => button.onclick = () => showDemo(button));
    const modes = document.querySelectorAll('[data-mode]');
    modes.forEach(button => button.onclick = () => {
        press(button);
        modes.forEach(mode => get(mode.dataset.mode).hidden = mode !== button);
    });

    // The summary and the sample agent answers share the same readings as the matrix.
    let votes = loading;
    let walls = loading;
    let query = 'walls';
    let selectedLayer = '';
    let currentSnapshot;

    function showAnswer() {
        get('answer').textContent = query === 'walls' ? walls : votes;
    }

    document.querySelectorAll('[data-query]').forEach(button => button.onclick = () => {
        press(button);
        query = button.dataset.query;
        showAnswer();
    });

    function brief(origin, headline, reading, watch) {
        get('origin').textContent = origin;
        get('headline').textContent = headline;
        get('reading').textContent = reading;
        get('watch').textContent = watch;
        get('watch').hidden = !watch;
    }

    function renderBrief({ gas, layers, verdict }) {
        const choices = get('lenses');
        const focused = choices.contains(document.activeElement);
        choices.replaceChildren();
        const available = layers.filter(layer => layer.live && gas.cells[layer.id].state !== 'na');
        const dates = available.map(layer => layer.live.reportDate.getTime());
        const stamp = get('report-date');
        stamp.textContent = dates.length ? date.formatRange(Math.min(...dates), Math.max(...dates)) : '';
        const flow = gas?.cells.flow;
        const levels = gas?.cells.levels;
        const hasFlow = available.some(layer => layer.id === 'flow') && flow.metric;
        const hasLevels = available.some(layer => layer.id === 'levels');
        get('question').textContent = hasFlow && hasLevels
            ? (en ? `Volume ${flow.metric}. Does price confirm the move?` : `Объём ${flow.metric}. Что показывает цена?`)
            : (en ? 'Is there consensus on gas?' : 'Есть ли согласие по газу?');
        if (!available.length) {
            votes = noLayers;
            brief('NG', noLayers, '', '');
            return;
        }
        const voting = layers.filter(layer => layer.votes);
        const names = state => voting.filter(layer => gas.cells[layer.id].state === state).map(layer => layer.label).join(', ');
        const missing = layers.filter(layer => !available.includes(layer)).map(layer => layer.label);
        const lines = [
            [en ? 'Up' : 'Вверх', names('bull')],
            [en ? 'Down' : 'Вниз', names('bear')],
            [en ? 'Neutral' : 'Нейтрально', names('flat')],
            [en ? 'Unavailable' : 'Нет данных', missing.join(', ')]
        ];
        const breakdown = lines.filter(([, list]) => list).map(([label, list]) => label + ' — ' + list + '.').join(' ');
        const headline = gas.consensus.total ? verdict : (en ? 'No voting data' : 'Нет голосующих данных');
        votes = [stamp.textContent, headline, breakdown].join('\n');
        const comparison = [hasFlow && flow.note, hasLevels && levels.note].filter(Boolean).join(' ');
        const summary = () => brief(en ? 'NG · Voting layers' : 'NG · Голосующие слои', headline, breakdown, comparison);
        function addChoice(id, label, metric, read) {
            const button = node('button', label);
            button.append(node('span', metric));
            button.dataset.lens = id;
            button.setAttribute('aria-pressed', 'false');
            button.onclick = () => {
                selectedLayer = id;
                press(button);
                read();
            };
            choices.append(button);
            return button;
        }
        const overview = addChoice('', en ? 'Summary' : 'Сводка', `${available.length}/${layers.length}`, summary);
        let selected = overview;
        for (const layer of layers) {
            const cell = gas.cells[layer.id];
            const button = addChoice(layer.id, layer.label, cell.metric || '—', () => {
                const source = [layer.live.source, date.format(layer.live.reportDate)].filter(Boolean).join(' · ');
                brief(source, [layer.label, cell.metric].filter(Boolean).join(' · '), cell.note, layer.about);
            });
            button.disabled = !available.includes(layer);
            if (!button.disabled && layer.id === selectedLayer) selected = button;
        }
        selected.click();
        if (focused) selected.focus({ preventScroll: true });
    }

    function optionReport(raw) {
        if (raw?.schema !== 1 || raw.layer !== 'ng_bridge' || !/^\d{4}-\d{2}-\d{2}$/.test(raw.report_date)) return null;
        const day = new Date(raw.report_date + 'T00:00:00Z');
        const today = new Date().toISOString().slice(0, 10);
        // Same six-day freshness window as the Terminal's public MCP example.
        if (!Number.isFinite(+day) || day.toISOString().slice(0, 10) !== raw.report_date ||
            raw.report_date > today || Date.now() >= +day + 7 * 86400000 ||
            (raw.valid_until && raw.valid_until < today)) return null;
        const cme = raw.cme;
        if (typeof cme?.symbol !== 'string' || !cme.symbol || !Number.isFinite(cme.settle) || cme.settle <= 0) return null;
        const rows = [];
        for (const [side, entries] of [['Call', cme.call_walls], ['Put', cme.put_walls]]) {
            if (!Array.isArray(entries)) continue;
            for (const pair of entries) {
                if (!Array.isArray(pair)) continue;
                const [strike, oi] = pair;
                if (Number.isFinite(strike) && strike > 0 && Number.isSafeInteger(oi) && oi > 0) {
                    rows.push({ side, strike, oi });
                }
            }
        }
        if (!rows.length) return null;
        const priceLabel = cme.price_type === 'settle'
            ? (en ? 'Settlement' : 'Расчётная цена')
            : (en ? 'Futures price' : 'Цена фьючерса');
        return { day, symbol: cme.symbol, settle: cme.settle, priceLabel, rows: rows.sort((a, b) => b.strike - a.strike) };
    }

    function renderOptions(report, message) {
        const list = get('strikes');
        const focused = list.contains(document.activeElement);
        const previous = list.querySelector('[aria-pressed=true]')?.dataset.strike;
        list.replaceChildren();
        get('contract').textContent = report ? 'NYMEX · ' + report.symbol : 'NYMEX · NG';
        get('option-date').textContent = report ? date.format(report.day) : '';
        document.querySelector('.strike-head').hidden = !report;
        get('insight').textContent = message;
        walls = message;
        if (!report) return;

        const { rows, settle, day, symbol, priceLabel } = report;
        const largest = rows.reduce((best, row) => row.oi > best.oi ? row : best);
        const maximum = rows.filter(row => row.oi === largest.oi);
        const top = maximum.map(row => row.side + ' ' + price.format(row.strike)).join(', ');
        const label = en ? 'Largest open interest among the strikes shown' : 'Максимум открытого интереса среди показанных страйков';
        walls = `${symbol} · ${date.format(day)}\n${label} — ${top} (${count.format(largest.oi)}).\n${priceLabel} ${price.format(settle)}`;
        const line = node('div', '', 'settle');
        line.append(node('span', price.format(settle)), priceLabel);
        let selected;
        for (const row of rows) {
            const { side, strike, oi } = row;
            if (strike < settle && !line.parentNode) list.append(line);
            const button = node('button', '', 'strike ' + side);
            button.dataset.strike = `${symbol}-${side}-${strike}`;
            const bar = node('i', '');
            bar.style.setProperty('--volume', (oi / largest.oi * 100) + '%');
            button.append(node('span', price.format(strike)), node('span', side), bar, node('b', count.format(oi)));
            button.onclick = () => {
                press(button);
                const distance = ((strike - settle) / settle).toLocaleString(locale, {
                    style: 'percent', signDisplay: 'exceptZero', maximumFractionDigits: 2
                });
                const note = en ? `Strike vs futures price: ${distance}. Open interest: ${count.format(oi)} contracts.`
                    : `Отклонение от цены фьючерса — ${distance}. Открытый интерес — ${count.format(oi)} контр.`;
                get('insight').replaceChildren(node('b', side + ' · ' + price.format(strike)), ' ' + note);
            };
            list.append(button);
            if (previous === button.dataset.strike || (!selected && row === largest)) selected = button;
        }
        if (!line.parentNode) list.append(line);
        selected.click();
        if (focused) selected.focus({ preventScroll: true });
    }

    document.addEventListener('matrixsnapshot', async event => {
        const snapshot = event.detail;
        currentSnapshot = snapshot;
        renderBrief(snapshot);
        showAnswer();
        const bridge = await snapshot.bridge;
        if (snapshot !== currentSnapshot) return;
        renderOptions(optionReport(bridge), noWalls);
        showAnswer();
    });

    get('explore').onclick = () => get('topics').showModal();
    get('topics').addEventListener('click', event => {
        if (event.target !== get('topics')) return;
        const rect = event.target.getBoundingClientRect();
        if (event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom) event.target.close();
    });
    brief('NG', loading, '', '');
    renderOptions(null, loading);
    showAnswer();
    showDemo(document.querySelector('[data-view=tg]'));
    get('demo').hidden = get('plans').hidden = false;
})();
