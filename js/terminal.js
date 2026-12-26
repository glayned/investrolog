/* Private section: sign-in with a one-time link from the Telegram bot or from a letter.
   The function behind API is scripts/terminal_function.py. */
(function () {
    'use strict';

    // The `matrix-subscribe` cloud function: it passes `login`, `session`, `logout`, `agent`, `email`, `bind` and `signin` to terminal_function.py.
    var API = 'https://functions.yandexcloud.net/d4e10a35209hoff21u3p';
    /* The agent's address: networks of data centres reach the domain where they fail to reach the function's own (scripts/mcp_worker.js). */
    var MCP = 'https://mcp.investrolog.pro/';
    var KEY = 'ms-terminal-session';
    var root = document.getElementById('terminal');
    if (!root) return;

    // The sign-in form differs by state (guest, expired, replaced): go to the visible one.
    function focusSignin() {
        var forms = root.querySelectorAll('[data-signin]');
        for (var i = 0; i < forms.length; i++) {
            if (!forms[i].offsetParent) continue;
            forms[i].scrollIntoView({ block: 'center' });
            forms[i].querySelector('input').focus({ preventScroll: true });
            return true;
        }
        return false;
    }

    function show(state, access) {
        var until = access && access.expires_at ? new Date(access.expires_at) : null;
        var text = until && !isNaN(until) ?
            (document.documentElement.lang === 'en' ?
                until.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) :
                until.toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric' })) : '';
        root.querySelectorAll('[data-until]').forEach(function (el) { el.textContent = text; });
        // The last week of a subscription: the status line counts the days and offers to renew.
        var days = state === 'ok' && text ? Math.ceil((until - Date.now()) / 86400000) : 0;
        var soon = days > 0 && days <= 7;
        root.toggleAttribute('data-soon', soon);
        root.querySelectorAll('[data-left]').forEach(function (el) {
            el.textContent = !soon ? '' : document.documentElement.lang === 'en' ?
                days + (days === 1 ? ' day left' : ' days left') : 'осталось ' + days + ' дн.';
        });
        // Signed in with no site subscription ever, as a Telegram subscriber: there is nothing to renew.
        root.toggleAttribute('data-never', state === 'ended' && !text);
        root.setAttribute('data-state', state);
        checkoutViewer(state === 'ok' || state === 'ended' ? stored() : '');
        // Guests pay right under the plans; signed-in visitors pay at the end of the cabinet.
        var plans = root.querySelector('#plans');
        if (checkoutBox && plans) {
            if (state === 'guest') plans.parentNode.insertBefore(checkoutBox, plans.nextSibling);
            else root.appendChild(checkoutBox);
        }
        if (location.hash === '#signin') focusSignin();
    }

    function stored(value) {
        try {
            if (value === undefined) return localStorage.getItem(KEY);
            if (value) localStorage.setItem(KEY, value); else localStorage.removeItem(KEY);
        } catch (e) { /* private mode: the session lasts for this page only */ }
        return null;
    }

    function ask(action, payload) {
        return fetch(API + '?action=' + action, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
            referrerPolicy: 'no-referrer'
        }).then(function (response) {
            if (!response.ok) throw new Error('unavailable');
            return response.json();
        });
    }

    /* The key of the subscriber's AI agent (scripts/mcp_function.py). The block stays hidden until the
       function answers `agent`: a release without it has nothing to offer. */
    var box = root.querySelector('.tm-agent');

    /* How each agent program takes the address: [where, what to paste, a tip], in Russian and English. */
    var APPS = {
        hermes: [['Файл ~/.hermes/config.yaml', 'File ~/.hermes/config.yaml'],
            function (u) { return 'mcp_servers:\n  investrolog:\n    url: "' + u + '"'; },
            ['Если mcp_servers в файле уже есть, добавьте под него только строки investrolog. Затем перезапустите Hermes. В Hermes Desktop то же — Settings → MCP servers.',
             'If the file already has mcp_servers, add only the investrolog lines under it. Then restart Hermes. In Hermes Desktop: Settings → MCP servers.']],
        claudeai: [['Customize → Connectors → Add → Custom → Web', 'Customize → Connectors → Add → Custom → Web'],
            function (u) { return u; },
            ['Вход — No sign-in. Только в личном аккаунте: в организации ключом пользовались бы все её участники.',
             'Authentication: No sign-in. Personal account only: in an organization, every member would use the key.']],
        chatgpt: [['chatgpt.com/plugins → + → Add custom MCP server', 'chatgpt.com/plugins → + → Add custom MCP server'],
            function (u) { return u; },
            ['Вход — No authentication. Доступно не на всех тарифах ChatGPT.', 'Authentication: No authentication. Not available on every ChatGPT plan.']],
        openclaw: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'openclaw mcp add investrolog --url "' + u + '" --transport streamable-http'; },
            ['Проверка: openclaw mcp doctor investrolog --probe', 'Check: openclaw mcp doctor investrolog --probe']],
        pi: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'pi mcp add investrolog --url "' + u + '"'; },
            ['Pi 0.99 и новее. В открытой сессии — /reload.', 'Pi 0.99 or later. In an open session, run /reload.']],
        opencode: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'opencode mcp add investrolog --global --url "' + u + '"'; },
            ['Вход по OAuth не нужен: ключ уже в адресе.', 'No OAuth sign-in is needed: the key is in the address.']],
        deepseek: [['Настройки → MCP → HTTP-сервер', 'Settings → MCP → HTTP server'],
            function (u) { return u; }, ['', '']],
        zcode: [['Настройки → MCP Servers → New MCP Server → HTTP', 'Settings → MCP Servers → New MCP Server → HTTP'],
            function (u) { return u; }, ['', '']],
        kimi: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'kimi mcp add --transport http investrolog "' + u + '"'; },
            ['Проверка: kimi mcp test investrolog. Приложение Kimi Code видит те же серверы — откройте новую сессию.',
             'Check: kimi mcp test investrolog. The Kimi Code app sees the same servers; open a new session.']],
        cursor: [['Файл ~/.cursor/mcp.json', 'File ~/.cursor/mcp.json'],
            function (u) { return JSON.stringify({ mcpServers: { investrolog: { url: u } } }, null, 2); },
            ['Если mcpServers в файле уже есть, добавьте в него только запись investrolog.',
             'If the file already has mcpServers, add only the investrolog entry to it.']],
        claude: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'claude mcp add --transport http investrolog "' + u + '"'; }, ['', '']],
        codex: [['Файл ~/.codex/config.toml', 'File ~/.codex/config.toml'],
            function (u) { return '[mcp_servers.investrolog]\nurl = "' + u + '"'; },
            ['Этот же файл читают приложение Codex и расширение для редактора. Затем перезапустите приложение.',
             'The Codex app and the editor extension read the same file. Then restart the app.']],
        gemini: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'gemini mcp add --transport http --scope user investrolog "' + u + '"'; }, ['', '']],
        vscode: [['Команда MCP: Open User Configuration → mcp.json', 'Command MCP: Open User Configuration → mcp.json'],
            function (u) { return JSON.stringify({ servers: { investrolog: { type: 'http', url: u } } }, null, 2); },
            ['Если servers в файле уже есть, добавьте в него только запись investrolog.',
             'If the file already has servers, add only the investrolog entry to it.']],
        windsurf: [['Cascade → MCP → Open MCP config file', 'Cascade → MCP → Open MCP config file'],
            function (u) { return JSON.stringify({ mcpServers: { investrolog: { serverUrl: u } } }, null, 2); },
            ['Если mcpServers в файле уже есть, добавьте в него только запись investrolog.',
             'If the file already has mcpServers, add only the investrolog entry to it.']],
        grok: [['Команда в терминале', 'Command in a terminal'],
            function (u) { return 'grok mcp add --transport http investrolog "' + u + '"'; },
            ['Проверка: grok mcp doctor investrolog', 'Check: grok mcp doctor investrolog']]
    };
    var APP = 'ms-terminal-agent-app';
    var address = '';
    var picker = box && box.querySelector('[data-agent-app]');

    function setup() {
        var app = APPS[picker.value] || APPS.hermes, en = document.documentElement.lang === 'en' ? 1 : 0;
        box.querySelector('[data-agent-where]').textContent = app[0][en];
        box.querySelector('[data-agent-setup]').textContent = address ? app[1](address) : '';
        box.querySelector('[data-agent-tip]').textContent = app[2][en];
    }

    if (picker) {
        try { if (APPS[localStorage.getItem(APP)]) picker.value = localStorage.getItem(APP); } catch (e) { /* private mode */ }
        picker.addEventListener('change', function () {
            try { localStorage.setItem(APP, picker.value); } catch (e) { /* private mode */ }
            setup();
        });
    }

    function agent(what) {
        var session = stored();
        if (!box || !session) return;
        if (what) box.setAttribute('data-busy', '');
        ask('agent', { session: session, 'do': what || 'show' }).then(function (answer) {
            box.removeAttribute('data-busy');
            if (answer.result !== 'ok') return start();
            var made = answer.agent && new Date(answer.agent.created);
            box.querySelector('[data-agent-created]').textContent = made && !isNaN(made) ?
                made.toLocaleDateString(document.documentElement.lang === 'en' ? 'en-GB' : 'ru-RU') : '';
            if (answer.key) {
                address = MCP + '?key=' + encodeURIComponent(answer.key);
                box.querySelector('[data-agent-url]').textContent = address;
                setup();
            }
            box.setAttribute('data-agent', answer.key ? 'new' : answer.agent ? 'has' : 'none');
        }).catch(function () {
            box.removeAttribute('data-busy');
            // Asked by the page itself, a failure shows nothing; after a press it says so.
            if (what) box.setAttribute('data-agent', 'failed');
        });
    }

    /* Sign-in by e-mail: the address of the account in the cabinet, the form for those without Telegram. */
    var SAID = {
        sent: ['Если адрес привязан к подписке, письмо со ссылкой придёт в течение минуты. Проверьте почту и папку «Спам».',
               'If the address is linked to a subscription, a letter with a link arrives within a minute. Check your inbox and spam.'],
        confirm: ['Письмо отправлено. Откройте ссылку из него, чтобы привязать адрес.',
                  'Letter sent. Open the link in it to link the address.'],
        invalid: ['Проверьте адрес.', 'Check the address.'],
        limit: ['Слишком много запросов. Попробуйте позже.', 'Too many requests. Try again later.'],
        down: ['Не получилось. Попробуйте ещё раз через минуту.', 'It did not work. Try again in a minute.'],
        bound: ['Адрес привязан: теперь на сайт можно войти по письму.', 'Address linked: you can now sign in by letter.'],
        stale: ['Ссылка из письма устарела. Запросите новую в кабинете.', 'The link from the letter has expired. Ask for a new one in your account.'],
        elsewhere: ['Откройте ссылку, войдя в кабинет.', 'Sign in and reopen the link.'],
        removed: ['Адрес отвязан.', 'Address unlinked.'],
        protected: ['Этот адрес нужен для входа. Его нельзя отвязать.', 'This address is required for sign-in and cannot be unlinked.']
    };
    var card = root.querySelector('[data-email]');

    function say(el, what, bad) {
        if (!el) return;
        el.textContent = what ? SAID[what][document.documentElement.lang === 'en' ? 1 : 0] : '';
        el.classList.toggle('is-error', !!bad);
        el.classList.toggle('is-ok', !!what && !bad);
    }

    var currentHint = '';

    function mail(hint) {
        currentHint = hint || '';
        if (!card) return;
        card.setAttribute('data-email', hint ? 'has' : 'none');
        card.querySelector('[data-email-hint]').textContent = hint || '';
    }

    function send(form, action, payload, done) {
        var status = form.closest('[data-email]') ? card.querySelector('[data-mail-status]') : form.querySelector('[data-mail-status]');
        if (form.hasAttribute('data-busy')) return;
        form.setAttribute('data-busy', '');
        payload.lang = document.documentElement.lang === 'en' ? 'en' : 'ru';
        ask(action, payload).then(function (answer) {
            if (answer.result === 'ok') { say(status, done); form.reset(); }
            else if (answer.result === 'invalid' || answer.result === 'limit') say(status, answer.result, true);
            else settle(answer, 'guest');
        }).catch(function () { say(status, 'down', true); })
            .then(function () { form.removeAttribute('data-busy'); });
    }

    root.addEventListener('submit', function (event) {
        var form = event.target, address = (form.querySelector('input[type="email"]') || {}).value || '';
        if (form.matches('[data-signin]')) {
            event.preventDefault();
            send(form, 'signin', { email: address }, 'sent');
        } else if (form.matches('[data-email-set]')) {
            event.preventDefault();
            send(form, 'email', { session: stored(), 'do': 'set', email: address }, 'confirm');
        }
    });

    function settle(answer, missing) {
        if (answer.result !== 'ok') {
            stored('');
            // Newer sign-ins of the same subscriber closed this one: the page says so.
            return show(answer.reason === 'replaced' ? 'replaced' : missing);
        }
        if (answer.session) stored(answer.session);
        mail(answer.email);
        show(answer.access.active ? 'ok' : 'ended', answer.access);
        if (answer.access.active) agent();
    }

    /* The account a session or a sign-in link belongs to: both carry its id after the purpose. */
    function owner(token) {
        var id = String(token || '').split('.')[1] || '';
        return /^\d{1,16}$/.test(id) ? id : '';
    }

    // Telegram accounts by their id; site accounts (ids from 2^52) by the masked address they sign in with.
    function accountLabel(id, hint) {
        var en = document.documentElement.lang === 'en';
        if (id && Number(id) < Math.pow(2, 52)) return 'Telegram ID ' + id;
        return hint || (en ? 'email account' : 'аккаунт по e-mail');
    }

    function exchange(token) {
        return ask('login', { token: token }).then(function (answer) {
            // A link opened twice by someone already signed in falls back to their session.
            if (answer.result !== 'ok' && stored()) return resume();
            settle(answer, 'expired');
        }).catch(function () { pending = token; show('down'); });
    }

    /* A link to another account never replaces a live session by itself: the visitor
       sees both accounts and chooses. A stale session gives way without asking. */
    var switching = null;
    function confirmSwitch(token, session) {
        return ask('session', { session: session }).then(function (answer) {
            if (answer.result !== 'ok') return exchange(token);
            switching = token;
            root.querySelectorAll('[data-switch-now]').forEach(function (el) {
                el.textContent = accountLabel(owner(session), answer.email);
            });
            root.querySelectorAll('[data-switch-new]').forEach(function (el) {
                el.textContent = accountLabel(owner(token));
            });
            show('switch');
        }).catch(function () { pending = token; show('down'); });
    }

    function start() {
        show('loading');
        var match = /^#login=([\w.-]+)$/.exec(location.hash);
        // The token leaves the address bar at once: it must not stay in history or be copied with the link.
        if (match) history.replaceState(null, '', location.pathname);
        // Before the function is released there is nothing to ask: the page explains how sign-in works.
        if (!API) return show('guest');
        var bind = /^#bind=([\w.-]+)$/.exec(location.hash);
        if (bind) {
            history.replaceState(null, '', location.pathname);
            var notice = root.querySelector('[data-notice]');
            // Only the account that asked for the letter binds the address: the function compares the sign-in.
            return ask('bind', { token: bind[1], session: stored() || '' })
                .then(function (answer) {
                    say(notice, answer.result === 'ok' ? 'bound' :
                        (answer.result === 'protected' || answer.result === 'elsewhere' ? answer.result : 'stale'),
                        answer.result !== 'ok');
                })
                .catch(function () { say(notice, 'down', true); })
                .then(resume);
        }
        if (match) {
            var current = stored();
            if (current && owner(current) !== owner(match[1])) return confirmSwitch(match[1], current);
            return exchange(match[1]);
        }
        return resume();
    }

    function resume() {
        var session = stored();
        if (!session) return show('guest');
        return ask('session', { session: session })
            .then(function (answer) { settle(answer, 'guest'); })
            .catch(function () { show('down'); });
    }

    var pending = null;
    root.addEventListener('click', function (event) {
        if (event.target.closest('[data-logout]')) {
            // The function forgets the sign-in too; the page does not wait for it.
            var session = stored();
            if (session) ask('logout', { session: session }).catch(function () { /* it expires by itself */ });
            stored('');
            show('guest');
        } else if (event.target.closest('[data-email-remove]')) {
            ask('email', { session: stored(), 'do': 'remove' }).then(function (answer) {
                if (answer.result !== 'ok') return settle(answer, 'guest');
                mail(answer.email);
                say(card.querySelector('[data-mail-status]'), 'removed');
            }).catch(function () { say(card.querySelector('[data-mail-status]'), 'down', true); });
        } else if (event.target.closest('[data-agent-do]')) {
            if (!box.hasAttribute('data-busy')) agent(event.target.closest('[data-agent-do]').getAttribute('data-agent-do'));
        } else if (event.target.closest('[data-switch]') && switching) {
            var choice = switching;
            switching = null;
            if (event.target.closest('[data-switch]').getAttribute('data-switch') === 'go') {
                show('loading');
                exchange(choice);
            } else {
                // Asked again: another tab may have changed the stored session meanwhile.
                show('loading');
                resume();
            }
        } else if (event.target.closest('[data-retry]')) {
            if (pending) { location.hash = 'login=' + pending; pending = null; }
            start();
        } else if (event.target.closest('[data-period]')) {
            setPeriod(event.target.closest('[data-period]').getAttribute('data-period'));
        } else if (event.target.closest('[data-theme-toggle]')) {
            toggleTheme(event.target.closest('[data-theme-toggle]'));
        } else if (event.target.closest('[data-video-toggle]')) {
            toggleVideo();
        }
    });

    /* Guest showcase: tariff period switcher & theme toggle. */
    var PLANS = {
        site:   { 1: ['s1', 1000],  3: ['s3', 2500],  6: ['s6', 4500],   12: ['s12', 7900] },
        bundle: { 1: ['b1', 2500],  3: ['b3', 6200],  6: ['b6', 11200],  12: ['b12', 18900] },
        tg:     { 1: ['m1', 2000],  3: ['m3', 4900],  6: ['m6', 8900],   12: ['m12', 14900] }
    };
    var PERIOD_LABELS = {
        ru: { 1: '/ 30 дней', 3: '/ 90 дней', 6: '/ 180 дней', 12: '/ 365 дней' },
        en: { 1: '/ 30 days', 3: '/ 90 days', 6: '/ 180 days', 12: '/ 365 days' }
    };

    function fmtRub(n) {
        return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00a0') + '\u00a0₽';
    }

    function setPeriod(months) {
        var m = Number(months) || 1;
        var en = document.documentElement.lang === 'en';
        var labels = en ? PERIOD_LABELS.en : PERIOD_LABELS.ru;
        root.querySelectorAll('[data-period]').forEach(function (btn) {
            btn.setAttribute('aria-pressed', Number(btn.getAttribute('data-period')) === m ? 'true' : 'false');
        });
        root.querySelectorAll('[data-plan]').forEach(function (card) {
            var key = card.getAttribute('data-plan');
            var info = PLANS[key] && PLANS[key][m];
            if (!info) return;
            var code = info[0], price = info[1], base = PLANS[key][1][1];
            var priceEl = card.querySelector('[data-plan-price]');
            var periodEl = card.querySelector('[data-plan-period]');
            var metaEl = card.querySelector('[data-plan-meta]');
            var ctaEl = card.querySelector('[data-plan-cta]');
            if (priceEl) priceEl.textContent = fmtRub(price);
            if (periodEl) periodEl.textContent = labels[m] || '';
            if (metaEl) {
                if (m === 1) {
                    metaEl.textContent = key === 'bundle' ?
                        (en ? 'Save 500 ₽/mo vs separate plans' : 'Экономия 500 ₽/мес против раздельной покупки') : '';
                } else {
                    var perMonth = Math.round(price / m);
                    var pct = Math.round((1 - price / (base * m)) * 100);
                    metaEl.textContent = en ?
                        fmtRub(perMonth) + '/mo · −' + pct + '%' :
                        fmtRub(perMonth) + '/мес · −' + pct + '%';
                }
            }
            if (ctaEl) {
                var web = checkoutEnabled && (key === 'site' || checkoutTelegram);
                ctaEl.setAttribute('href', web ? '#web-checkout' : 'https://t.me/DiTradeApp?start=buy_' + code);
                if (web) ctaEl.removeAttribute('target');
                var altEl = card.querySelector('[data-plan-alt]');
                if (altEl) {
                    altEl.hidden = !web;
                    altEl.setAttribute('href', 'https://t.me/DiTradeApp?start=buy_' + code);
                }
            }
        });
        // One period for the page: the payment form follows the switcher.
        if (checkoutForm) {
            checkoutForm.elements.period.value = String(m);
            checkoutPrice();
        }
    }

    var checkoutBox = root.querySelector('[data-checkout]');
    var checkoutForm = checkoutBox && checkoutBox.querySelector('form');
    var checkoutEnabled = false;
    var checkoutTelegram = false; // guests may buy Telegram plans here
    var checkoutSession = '';
    var checkoutNonce;
    var checkoutSelection;
    var checkoutOrder = /^#checkout=([a-f0-9]{32})$/.exec(location.hash);
    if (checkoutOrder) {
        checkoutOrder = checkoutOrder[1];
        history.replaceState(null, '', location.pathname);
        try { sessionStorage.setItem('ms-terminal-order', checkoutOrder); } catch (e) {}
    } else {
        try { checkoutOrder = sessionStorage.getItem('ms-terminal-order'); } catch (e) {}
    }

    function checkoutViewer(session) {
        if (!checkoutForm) return;
        checkoutSession = session || '';
        var id = Number(checkoutSession.split('.')[1]);
        var telegram = id > 0 && id < Math.pow(2, 52);
        var mailLabel = checkoutForm.querySelector('[data-checkout-mail]');
        mailLabel.hidden = !!checkoutSession;
        mailLabel.querySelector('input').required = !checkoutSession;
        var siteOnly = !!checkoutSession && !telegram;
        root.toggleAttribute('data-site-account', siteOnly);
        checkoutForm.querySelector('[data-checkout-bot]').hidden = !siteOnly;
        if (!checkoutSession && !checkoutTelegram) siteOnly = true;
        root.querySelectorAll('[data-email-remove], [data-email-set]').forEach(function (element) {
            element.hidden = !!checkoutSession && !telegram;
        });
        checkoutBox.querySelectorAll('[data-checkout-guest]').forEach(function (element) {
            element.hidden = !!checkoutSession;
        });
        checkoutBox.querySelectorAll('[data-checkout-member]').forEach(function (element) {
            element.hidden = !checkoutSession;
        });
        // The account the payment goes to, so a visitor signed in by someone else's link notices it.
        checkoutBox.querySelectorAll('[data-checkout-account]').forEach(function (element) {
            element.textContent = checkoutSession ? accountLabel(owner(checkoutSession), currentHint) : '';
        });
        checkoutForm.querySelector('[data-checkout-product]').hidden = siteOnly;
        var products = checkoutForm.elements.product;
        Array.prototype.forEach.call(products.options, function (option) {
            option.disabled = option.value !== 's' && siteOnly;
        });
        if (siteOnly) products.value = 's';
        checkoutPrice();
    }

    function checkoutPrice() {
        var products = { s: 'site', m: 'tg', b: 'bundle' };
        var plan = PLANS[products[checkoutForm.elements.product.value]][checkoutForm.elements.period.value];
        checkoutForm.querySelector('button').textContent =
            (document.documentElement.lang === 'en' ? 'Pay ' : 'Оплатить ') + fmtRub(plan[1]);
        // What happens after payment, for a buyer who is not signed in.
        var telegramPlan = checkoutForm.elements.product.value !== 's';
        checkoutForm.querySelectorAll('[data-checkout-after]').forEach(function (element) {
            element.hidden = !!checkoutSession ||
                (element.getAttribute('data-checkout-after') === 'telegram') !== telegramPlan;
        });
    }

    var CHECKOUT = {
        pending: ['Проверяем оплату. Если вы закроете эту страницу, письмо со ссылкой всё равно придёт на почту.', 'Checking payment. If you paid by email, the letter with your link will arrive even if you close this page.'],
        link: ['Оплата получена. Остался один шаг: откройте бота, он включит подписку на вашем аккаунте Telegram и пришлёт приглашение. Эта же ссылка отправлена на почту.', 'Payment received. One step left: open the bot, it activates the subscription on your Telegram account and sends the invite. The same link was sent to your email.'],
        paid: ['Оплата получена. Для «Сайта» ссылка для входа придёт на почту, подписку Telegram подтвердит бот @DiTradeApp.', 'Payment received. For Website access the sign-in link arrives by email; a Telegram subscription is confirmed by the @DiTradeApp bot.'],
        expired: ['Счёт истёк. Если деньги списались, обратитесь в поддержку.', 'The invoice expired. If you were charged, contact support.'],
        unknown: ['Этот заказ не найден.', 'This order was not found.'],
        closed: ['Этот счёт закрыт. Выберите срок и создайте новый.', 'This invoice is closed. Select a period and create a new one.'],
        signin: ['Сеанс истёк. Войдите снова.', 'Your session expired. Sign in again.'],
        telegram: ['Для этого тарифа нужен аккаунт Telegram.', 'This plan requires a Telegram account.']
    };

    function checkoutMessage(state) {
        var words = CHECKOUT[state];
        var element = checkoutBox.querySelector('[data-checkout-status]');
        if (words) element.textContent = words[document.documentElement.lang === 'en' ? 1 : 0];
        else say(element, SAID[state] ? state : 'down', true);
        var link = checkoutBox.querySelector('[data-checkout-link]');
        link.hidden = state !== 'link';
        if (state === 'link') link.href = 'https://t.me/DiTradeApp?start=web_' + checkoutOrder;
    }

    function pollCheckout(attempt) {
        ask('checkout-status', { order: checkoutOrder }).then(function (answer) {
            checkoutMessage(answer.result);
            // A signed-in buyer sees the renewed access and its new date without reloading.
            if (answer.result === 'paid' && stored()) resume();
            if (answer.result === 'pending' && attempt < 60) {
                window.setTimeout(function () { pollCheckout(attempt + 1); }, 5000);
            } else if (answer.result !== 'pending' && answer.result !== 'link') {
                try { sessionStorage.removeItem('ms-terminal-order'); } catch (e) {}
            }
        }).catch(function () {
            checkoutMessage('down');
            if (attempt < 60) window.setTimeout(function () { pollCheckout(attempt + 1); }, 10000);
        });
    }

    if (checkoutForm) {
        if (checkoutOrder) {
            checkoutBox.hidden = false;
            checkoutMessage('pending');
            pollCheckout(0);
        }
        ask('checkout-config', {}).then(function (answer) {
            if (answer.enabled !== true) return;
            checkoutEnabled = true;
            checkoutTelegram = answer.telegram === true;
            checkoutViewer(checkoutSession);
            checkoutBox.hidden = checkoutForm.hidden = false;
            root.setAttribute('data-pay', '');
            // «Продлить» on the options page leads here before the form is shown.
            if (location.hash === '#web-checkout') checkoutBox.scrollIntoView();
            root.querySelectorAll('[data-checkout-on]').forEach(function (element) { element.hidden = checkoutTelegram; });
            root.querySelectorAll('[data-checkout-all]').forEach(function (element) { element.hidden = !checkoutTelegram; });
            root.querySelectorAll('[data-checkout-off]').forEach(function (element) { element.hidden = true; });
            var activePeriod = root.querySelector('[data-period][aria-pressed="true"]');
            setPeriod(activePeriod && activePeriod.getAttribute('data-period'));
        }).catch(function () {});
        checkoutForm.addEventListener('change', function (event) {
            if (event.target.name === 'period') setPeriod(event.target.value);
            else checkoutPrice();
        });
        root.addEventListener('click', function (event) {
            if (!event.target.closest('[href="#signin"]')) return;
            if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
            if (focusSignin()) event.preventDefault();
        });
        root.addEventListener('click', function (event) {
            var cta = event.target.closest('[href="#web-checkout"]');
            if (!checkoutEnabled || !cta) return;
            var card = cta.closest('[data-plan]');
            var product = { site: 's', tg: 'm', bundle: 'b' }[card && card.getAttribute('data-plan')];
            var option = product && checkoutForm.elements.product.querySelector('[value="' + product + '"]');
            if (option && !option.disabled) checkoutForm.elements.product.value = product;
            var period = root.querySelector('[data-period][aria-pressed="true"]');
            if (period) checkoutForm.elements.period.value = period.getAttribute('data-period');
            checkoutPrice();
        });
        checkoutForm.addEventListener('submit', function (event) {
            event.preventDefault();
            var button = checkoutForm.querySelector('button');
            if (button.disabled) return;
            var email = checkoutForm.querySelector('input').value.trim();
            var tariff = checkoutForm.elements.product.value + checkoutForm.elements.period.value;
            var selection = [checkoutSession, email, tariff].join(':');
            if (selection !== checkoutSelection) {
                checkoutSelection = selection;
                checkoutNonce = Array.from(crypto.getRandomValues(new Uint8Array(16)), function (n) {
                    return ('0' + n.toString(16)).slice(-2);
                }).join('');
            }
            button.disabled = true;
            ask('checkout-start', { session: checkoutSession, email: checkoutSession ? '' : email,
                tariff: tariff, nonce: checkoutNonce, lang: document.documentElement.lang }).then(function (answer) {
                if (answer.result === 'redirect' && /^https:\/\//.test(answer.url)) {
                    location.assign(answer.url);
                    return;
                }
                if (answer.result === 'closed') checkoutSelection = null;
                checkoutMessage(answer.result);
            }).catch(function () { checkoutMessage('down'); }).then(function () { button.disabled = false; });
        });
    }

    function runThemeWave(trigger, apply) {
        var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (typeof document.startViewTransition !== 'function' || reduceMotion) {
            apply();
            return;
        }
        var root = document.documentElement;
        var rect = trigger && trigger.getBoundingClientRect();
        var x = rect ? rect.left + rect.width / 2 : window.innerWidth;
        var y = rect ? rect.top + rect.height / 2 : 0;
        var radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
        var applied = false;
        var applyOnce = function () {
            applied = true;
            apply();
        };
        root.classList.add('is-theme-wave');
        var transition;
        try {
            transition = document.startViewTransition(applyOnce);
        } catch (error) {
            root.classList.remove('is-theme-wave');
            if (!applied) applyOnce();
            return;
        }
        var skip = function () {
            try {
                if (typeof transition.skipTransition === 'function') transition.skipTransition();
            } catch (error) {}
        };
        transition.ready.then(function () {
            return root.animate({
                clipPath: ['circle(0px at ' + x + 'px ' + y + 'px)', 'circle(' + radius + 'px at ' + x + 'px ' + y + 'px)']
            }, {
                duration: 650,
                easing: 'cubic-bezier(0.22, 1, 0.36, 1)',
                pseudoElement: '::view-transition-new(root)'
            });
        }).catch(skip);
        transition.finished
            .finally(function () { root.classList.remove('is-theme-wave'); })
            .catch(skip);
    }

    function toggleTheme(trigger) {
        var dark = document.documentElement.getAttribute('data-theme') === 'dark';
        runThemeWave(trigger || root.querySelector('[data-theme-toggle]'), function () {
            var meta = document.querySelector('meta[name="theme-color"]');
            if (dark) {
                document.documentElement.removeAttribute('data-theme');
                if (meta) meta.setAttribute('content', '#f2f0eb');
                try { localStorage.setItem('ms-theme', 'light'); } catch (e) {}
            } else {
                document.documentElement.setAttribute('data-theme', 'dark');
                if (meta) meta.setAttribute('content', '#080808');
                try { localStorage.setItem('ms-theme', 'dark'); } catch (e) {}
            }
            applyAccent();
        });
    }

    function applyAccent() {
        var dark = document.documentElement.getAttribute('data-theme') === 'dark';
        var saved = null;
        try {
            saved = localStorage.getItem(dark ? 'ms-accent-dark' : 'ms-accent-light');
            if (dark && !saved) saved = localStorage.getItem('ms-accent');
        } catch (e) {}
        if (saved === 'cyan' || saved === 'amber') {
            document.documentElement.setAttribute('data-accent', saved);
        } else {
            document.documentElement.removeAttribute('data-accent');
        }
    }

    var demoVideo = root.querySelector('.tms-video-frame video');
    var videoBtn = root.querySelector('[data-video-toggle]');

    function syncVideoButton() {
        if (!demoVideo || !videoBtn) return;
        var en = document.documentElement.lang === 'en';
        videoBtn.textContent = demoVideo.paused ? (en ? 'Play' : 'Смотреть') : (en ? 'Pause' : 'Пауза');
    }

    function toggleVideo() {
        if (!demoVideo) return;
        if (demoVideo.paused) {
            if (!demoVideo.hasAttribute('src')) demoVideo.src = demoVideo.dataset.src;
            var p = demoVideo.play();
            if (p && p.catch) p.catch(syncVideoButton);
        } else {
            demoVideo.pause();
        }
        syncVideoButton();
    }

    if (demoVideo) {
        demoVideo.addEventListener('play', syncVideoButton);
        demoVideo.addEventListener('pause', syncVideoButton);
        if (window.matchMedia && window.matchMedia(
            '(hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)'
        ).matches) {
            demoVideo.autoplay = true;
            demoVideo.src = demoVideo.dataset.src;
        }
        syncVideoButton();
    }

    setPeriod(1);
    start();
})();
