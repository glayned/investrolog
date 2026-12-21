InvestroLog × DataMatrix 
проект о трейдинге, опционах, волатильности:
https://investrolog.pro

Матрица данных и рыночных реакций:
https://t.me/investrolog

Алгоритмы × Музыка:
трейдинг, словно симфония чисел

(c) Дмитрий Мальцев

## Localized pages

- `/` is the canonical Russian page and the source for shared markup.
- `/en/` is a generated static English page.
- English copy is maintained in `locales/en.json`.

Rebuild after changing shared markup or localized copy:

```bash
python3 scripts/build_locales.py
```

Verify that the committed English page is current:

```bash
python3 scripts/build_locales.py --check
```

## About pages (`/about/`, `/en/about/`)

`about/index.html` is the Russian source: skills, projects, contacts and the order form that the home page showed before the matrix took its place. `/en/about/` is generated from it with `locales/en.json`:

```bash
python3 scripts/build_about.py          # rebuild /en/about/
python3 scripts/build_about.py --check  # verify it is current
```

## Consensus matrix (home page)

- `index.html` is the Russian home page with the matrix; `/en/` is generated from it by `build_locales.py`.
- English copy of the matrix is in `locales/home.en.json`; copy shared with the About page is in `locales/en.json`.
- Page code: `js/matrix.js`, `css/matrix.css`. Other pages: `/markets/<ticker>/` (generated), `/methodology/`, `/privacy/`, each with an `/en/` twin.
- Data stays under `next/`: `next/snapshot.json`, `next/layers/*.json`, `next/archive/*.json`. These are data addresses, not pages; the workflows and the cloud functions write and read them there.
- `next/**/index.html` are redirects from the addresses the pages had as a prototype. Keep them: confirmation and unsubscribe links in letters already sent point there. `scripts/test_site_seo.py` checks them together with canonical, hreflang, robots and `sitemap.xml`.

```bash
python3 scripts/update_matrix_cot.py           # refresh the COT layer from CFTC
python3 scripts/sync_layers.py                 # pull validated public layers (sentiment, levels, flow) into next/layers/
python3 scripts/update_matrix_options.py       # Options and Vol layers, plus next/layers/moves.json: daily change of each market in percent (needs the options database keys)
python3 scripts/archive_matrix.py              # write today's snapshot of the matrix into next/archive/
python3 scripts/build_market_pages.py          # rebuild /markets/ and /en/markets/ from next/archive/
python3 scripts/build_market_pages.py --check  # verify they are current
python3 scripts/build_track.py                 # rebuild the consensus journal /track/ and /en/track/ from next/archive/ and moves.json
python3 scripts/build_track.py --check         # verify it is current
```

Since [16 Dec 2026](https://www.cftc.gov/PressRoom/PressReleases/9336-26), CFTC publishes
Monday positions on Wednesday and Wednesday positions on Friday at 15:30 ET.
`sync-layers.yml` checks the two local dates between 15:40 and 16:40 New York time
on those days and refreshes each lagging dataset before archiving. The next sync retries
missing markets even if the matrix date is current. Independent scheduled backups check
at 20:47 UTC on Wed/Fri and Thu/Mon; complete, current datasets need no CFTC request.
`update-cot.yml` calls the same sync in COT-only mode; a manual run forces a refresh.
The F+O strip and futures-only matrix use their own CFTC report dates. Both rank the
latest position against 260 weekly observations, taking the closest report to each
seven-day step back from the latest date (ties prefer the newer report).
The website and MCP calendar use the same `next/layers/calendar.json`. During the existing
sync, `sync_layers.py` replaces the feed's COT entries with the 15:30 New York releases.
Refresh `COT_SKIPPED` and `COT_DELAYED` from the [CFTC schedule](https://www.cftc.gov/MarketReports/CommitmentsofTraders/ReleaseSchedule/index.htm)
when holiday dates change or CFTC publishes the 2028 calendar.

`scripts/sync_trigger.py` is not run from this repository: it is a Yandex Cloud Function
(`matrix-sync-trigger`, timer at :05, :25 and :45) in the cloud that owns the layers bucket.
It starts `sync-layers.yml` when a layer file changed and `update-options.yml` at 04:45 and
08:45 UTC, because GitHub runs `schedule` workflows hours late. Settings: `GITHUB_TOKEN`
(fine-grained, Actions read and write on this repository only), `GITHUB_REPO`, `LAYERS_BUCKET`.
After editing the script, release a new function version; the workflow schedules stay as a fallback.

`scripts/subscribe_function.py` is not run from this repository either: it is a Yandex Cloud Function
(`matrix-subscribe`, public) in the cloud that holds the Postbox address of investrolog.pro. The form on
the home page posts to it; addresses are kept in the private bucket `investrolog-matrix-subscribers`
(`pending/` is deleted by a lifecycle rule after 30 days, `limits/` after a day) and never reach this
repository. Settings: `SUBSCRIBERS_BUCKET`, `TOKEN_SECRET`. Keep `TOKEN_SECRET` when
releasing a new version: links in letters already sent are signed with it.

`scripts/weekly_letter_function.py` is the letter with the week of the matrix for confirmed subscribers.
It is released together with `subscribe_function.py` (it imports it) as a separate function without
public access, with the same `SUBSCRIBERS_BUCKET` and `TOKEN_SECRET`. It reads the week from
`/next/archive/` of the live site. A timer message or `{"send": "all"}` sends the finished week to every active subscriber once
(markers in `weekly/<monday>/` of the bucket); `{"test_to": "address"}` sends one letter to that address only
(`"week": "YYYY-MM-DD"` picks the week of that date for such a test).
One run sends at most 100 letters (it draws from the daily counter of the signup letters, so
confirmations keep a share of the Postbox day) and stops before the function timeout; a second run on the same
weekend (the timer ticks on Saturday and on Sunday) sends the rest.

`scripts/terminal_function.py` signs a DiTrade Terminal subscriber in to the private section `/terminal/`
(`js/terminal.js`). The bot (glayned/termbot) can hand a subscriber a one-time link, and the page
posts its token to `matrix-subscribe` (`?action=login`, then `?action=session`), which hands these two actions
to `terminal_function.handler`: the cloud's limit of 12 functions leaves no room for a separate one. The
function asks the bot's `/site/subscription` what the subscription covers, on every request. Release
`matrix-subscribe` with both files. Its extra settings: `SITE_SHARED_SECRET` (the same value as in the bot),
`SESSION_SECRET` (changing it signs everyone out), `BOT_API_URL` (the bot's API Gateway); used one-time links
are marked in `limits/logins/` of `SUBSCRIBERS_BUCKET`. A subscriber keeps two sign-ins at a time (`sessions/` of the
same bucket; a third closes the oldest, `?action=logout` closes one), and gets 200 answers with data a day: the
count and the hashed networks of each day stay in `usage/<date>/`, which nothing deletes — it is the record of a
shared sign-in. A signed-in subscriber can link one e-mail address (`?action=email`, confirmed by a letter,
`?action=bind`) and later sign in without Telegram: `?action=signin` queues the request (`limits/signin-queue/`, the address sealed
with `SITE_CHECKOUT_KMS_KEY_ID`) and the checkout's minute timer sends a login link signed like the bot's. The
links are kept in `accounts/` of the bucket as keyed hashes, without the address; the form answers the same, and in
the same time, for known and unknown addresses; 40 letters a day, apart from the mailing's 150. Releasing this version signs everyone out once: sessions issued before it carry no sign-in id.

`scripts/mcp_function.py` lets a subscriber's AI agent read the matrix: an MCP server (Streamable HTTP, no sessions,
read-only) behind `matrix-subscribe?action=mcp`. The subscriber makes a key on `/terminal/` (`?action=agent` of
`terminal_function.py`; one key per subscriber, a new one or "revoke" stops the old one; only its id is kept, in
`agents/` of `SUBSCRIBERS_BUCKET`) and gives the agent's program the address with `&key=<key>`. The cloud answers
403 to an `Authorization` header before `functions.yandexcloud.net` passes it to the function; the header is still
read for calls that do not pass through that gateway. Tools: `market_state`, `market`, `week_dynamics`, `calendar`, `ng_moex` (the public
files of the live site) and `options_overview`, `options_market` (the subscribers' options files, cut down to the
day's numbers and levels, without the strikes). Every call of a tool asks the bot about the subscription and is
counted in `usage/<date>/agent-<hash>.json`, 200 a day, apart from the pages' count. Release `matrix-subscribe`
with `subscribe_function.py`, `terminal_function.py`, `terminal_checkout.py`, `mcp_function.py` and
`archive_matrix.py` (the rules of the page's consensus) and `ng_live_function.py` (shared contract pairing).

`ng_moex` reads the NG ↔ MOEX calculator snapshot without making live quote requests.
It reports contract compatibility, price sources and timestamps, CME levels and their MOEX equivalents,
nearest walls, and a separate Settle reference. Missing, stale or incompatible quotes suppress conversion.
`history_days` is optional: 0 (default) omits the series, and 1–120 returns up to that many calendar days
ending on the report date, with source and timing per observation. The norm is the median of 20
previous exact Settle observations for the same pair, excluding the report date; it is null until enough
comparable observations exist. `lang` accepts `ru` (default) or `en`.

`/terminal/` gives the agent `https://mcp.investrolog.pro/?key=<key>`: the Cloudflare worker `mcp-relay`
(`scripts/mcp_worker.js`, a custom domain in the account of the `investrolog.pro` zone, no secrets) passes it to
`matrix-subscribe?action=mcp` and repeats a request that did not get through. Networks of data centres often fail to
connect to `functions.yandexcloud.net` (16.12.2026: 17 of 40 requests from one, none of 150 through the worker); the
function's own address answers as before. The worker is put out by hand: paste the file into the worker in the
Cloudflare dashboard, or `wrangler deploy scripts/mcp_worker.js --name mcp-relay`. Every call counts as coming from
Cloudflare's network in `usage/`.

Website checkout is disabled unless `SITE_CHECKOUT_ENABLED=1`. Before enabling, release termbot with
the two new API Gateway routes and set the same dedicated `SITE_CHECKOUT_SECRET` on both functions.
Set `SITE_CHECKOUT_KMS_KEY_ID` to a symmetric key with encrypt/decrypt access for the function service
account. Set `SITE_CHECKOUT_TIMER_ID` to a Cloud Functions timer (once a minute) targeting
`matrix-subscribe`; its trigger service account needs function invocation rights. The function's
service account needs to list/read/write/delete checkout objects in the existing private bucket and
send through Postbox. Give `checkout/mail/` a 3-day lifecycle as a backstop for failed timer runs;
do not enable versioning on the bucket without also expiring noncurrent ciphertext versions.
Leave the flag off on the public version until a controlled end-to-end payment is verified.

`matrix-subscribe` is released by hand from GitHub: Actions → "Release the site function" → Run workflow, on `main`
(`.github/workflows/release-function.yml`, `scripts/release_function.py`). The new version takes every setting of
the current one and replaces the code with the files listed in `release_function.FUNCTIONS`; then the live function
is asked what a visitor without a sign-in would ask, and the run fails if it answers otherwise. The repository
secret `SITE_YC_AUTHORIZED_KEY_JSON` is the authorized key (the JSON file) of a service account of the site's cloud
that may release versions of the function.

`ng-live` (`scripts/ng_live_function.py`) is a separate public GET endpoint for the NG ↔ MOEX
calculator. It reads the current pair from the published `ng_bridge.json`, requests both last
quotes from Finam, and returns their prices and UTC times. It does not use symbols from the
client. The response includes a spread only when both legs are at most 60 seconds old and
their timestamps are at most 30 seconds apart. It caches upstream results for 15 seconds per
instance, and recalculates quote ages on every response.

Before creating this function, check the cloud's function quota (documented limit: 12). If
full, request a quota increase or use a separate cloud with a release service account scoped
to that function; do not replace an existing function. With the owner's approval, create
`ng-live` in Yandex Cloud Functions and upload the initial Python 3.12 version with **only**
`ng_live_function.py`, entry point `ng_live_function.handler`, and a timeout of at least 35 s.
In the Yandex Cloud console, set the initial version's `FINAM_API_TOKEN` environment variable
to a dedicated read-only token from the Finam test account. No Lockbox binding is needed.
Users who can view function versions in the Yandex Cloud folder can see this value. Limit
folder access and do not use a trading-enabled token or commit the value to the repository.
Enable public HTTP invocation and set the
repository variable `NG_LIVE_FUNCTION_ID` to the new function ID. The release account behind
`SITE_YC_AUTHORIZED_KEY_JSON` needs permission to create versions of that function. Subsequent
versions use the manual **Release the site function → ng-live** workflow on `main`, preserving
its settings and environment variables without logging their values. The release stops before
creating a version if the current version has no `FINAM_API_TOKEN` environment value.
Check for `status: ok` during an overlapping trading session
before wiring the frontend. No timer is needed.

### NG levels card in Telegram

`post-ng-card.yml` publishes the calculator's vertical PNG to `@investrolog` after a successful
main-branch **Update options layers** run, only for a fresh report newer than the last post.
The card uses the calculator in snapshot mode, not live quotes. Add a dedicated Telegram bot as
an administrator in the channel with **Post messages** only; it does not need edit, delete,
invite, or administrator-management permissions. Put its token in **Settings → Secrets and
variables → Actions → New repository secret** as `NG_CARD_BOT_TOKEN`. Do not share the token in chat.
Automatic runs skip when the secret is absent.

In Actions → **Post the NG levels card** → **Run workflow** on `main`, use **check** first
(the default): it verifies the bot identity and channel permission, then uploads the
`ng-card-preview` artifact without posting. **post** uses the same freshness and dedupe
checks as an automatic run and can publish to the channel. Posting requires a report dated
at least the previous weekday in Moscow time (weekends are skipped, exchange holidays are
not). All modes require a compatible contract pair and a usable, non-stale MOEX price.
A local preview without a token:
`python3 scripts/ng_card_autopost.py render --output /path/to/ng-card.png`
(requires Playwright and Chrome or Chromium on PATH).

The workflow commits the last `report_date` and Telegram `message_id` to
`.github/ng_card_post_state.json`; the workflow token needs permission to push that file
to `main`, like the layer updates. A pending date is committed before sending to prevent
duplicates if delivery succeeds but the run stops before saving the ID. If a run reports
an unresolved publication, check the channel before changing the state: record the confirmed
date and message ID and remove the pending date, or remove only the pending date if you
have confirmed no post was sent. Do not blindly retry an ambiguous send.

`/terminal/options/?m=<TICKER>` (`js/terminal-options.js`) is the subscribers' options page of a market; the
markets are listed in `build_terminal_options.TICKERS`, `terminal_function.OPTIONS_MARKETS` and `MARKETS` of the
script. A scale under the cards puts the levels of both contracts (expected range, gamma flip, Max Pain,
call and put walls by GEX) on one axis with the distance from the price. The strike ladder switches between the front contract and the one after it and shows open interest,
GEX or the session's volume by strike; a row opens the history of its strike over the sessions of the chosen
contract (open interest, volume, GEX), from the same file. Every card carries the change on a session and on
five sessions and, where it tells something, the percentile over the history of the file; under the cards is the
IV of the front contract and the two after it (`term` of the file, the Terminal's `iv_term_curve`), against the
same curve five sessions before. Its numbers are
never in the repository or on the site: `update-options.yml` builds them with `scripts/build_terminal_options.py`
and uploads `terminal/options/<TICKER>.json` to `SUBSCRIBERS_BUCKET` (repository secrets `TERMINAL_S3_BUCKET`,
`TERMINAL_S3_ACCESS_KEY_ID`, `TERMINAL_S3_SECRET_ACCESS_KEY`: a static key that may write to that bucket; without
them the upload is skipped). `matrix-subscribe` gives the file out on `?action=options` to a signed-in visitor
whose subscription is active. Without `?m=` the page is the overview of all markets, one row each, from
`terminal/options/ALL.json` of the same run (`build_terminal_options.overview`); until the function is released
with `OPTIONS_OVERVIEW`, the page opens the first market instead. A new market is added to `TICKERS` in the builder and `OPTIONS_MARKETS` in the function.

`next/archive/YYYY-MM-DD.json` is the matrix as the page showed it at 22:00 UTC of that trading day:
the side of every layer per market, the consensus and the VIX regime, without the notes.
`sync-layers.yml` rewrites the file of the current day on every run; after the cut-off it is final.
There are no files for Saturdays and Sundays.
`next/archive/index.json` lists the archived days; the page reads it to compare the matrix with the last finished day
(the "changes since" strip and the amber corner of a cell that changed side).
