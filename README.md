# Microcap Observatory

Warns people about penny-stock traps before they buy. Type in a ticker and see what looks risky, how often similar stocks fell sharply, and what to ask yourself first. It is not a tool for making money.

![A pen-drawn person walks along a thick black line, the usual path of 222 penny stocks that doubled in six days. Nobody texts them while it is flat or as it climbs. At the top their phone buzzes and they buy for $500. Two weeks later they have slid down to $374. 75 of 100 were lower](docs/video-loop.webp)

**[Watch the 51-second video](https://youtu.be/NADfKf5Ycu8)** (with sound), or **[check a stock yourself](https://jasonorjasor.github.io/Pennystock-Pump-Detector/)**.

| Part | Built with |
|---|---|
| The page | React and TypeScript in [`web/`](web/), tested with Vitest, and in a real browser with Playwright |
| The rating | A scikit-learn model trained on two years of the whole market, then frozen and [registered](docs/forward_test_registration.json) before its live test |
| The daily work | Python and pandas, run on a schedule, with a Docker image and an encrypted price backup on GitHub Actions |

Scores describe unusual activity. They are not fraud probabilities or trading recommendations. [Decisions](docs/DECISIONS.md) explains why each part works this way, and where it is weak.

## Check a stock before you buy it

![The first screen, black on yellow like a road sign. It says: You are not early. A thick line shows the usual path of 222 penny stocks that doubled in six days, with handwritten notes: nobody texts you here, before the rise; you hear about it here, at the top; and two weeks later, down 25%](docs/stock-check.jpg)

The page needs [Node 24](https://nodejs.org) once, to build it. The demo uses made-up companies and downloads nothing.

```powershell
npm --prefix web ci
npm --prefix web run build
.\.venv\Scripts\python.exe observatory.py page --demo
```

With real stocks, after setting up as described under "Start here" and running `discover` once:

```powershell
.\.venv\Scripts\python.exe observatory.py page          # rates every stock the first time; `daily` keeps it current
.\.venv\Scripts\python.exe observatory.py check ABCD    # one stock, as text
```

- The first screen lets you buy real past doublings with pretend money and see what happened next. The demo uses made-up ones.
- Every percentage is a count from past days the model had not been trained on: 272,034 for stocks at $5 or less, and 405,559 for stocks from $5 to $20.
- Each warning sign is shown with its own record. Of stocks that had just doubled in six days, 71% soon fell sharply, against 21% overall.
- It can also check two kinds of SEC filings that came before sharp falls. The SEC asks automated tools for a contact email, so this is off until you save yours in `runs/filings/contact.txt`. After the first run it sends one request a day, plus one larger file each quarter for the two signs below. Without it, the page says filings were not checked.
- It says when trading in a stock is stopped, who stopped it and since when, because then nobody can sell it.
- It names three warnings from a stock's past: it lost 90% in a year, only started trading recently, or already doubled within days once. Four other signs that paid tools show [did not pass the same test](docs/DECISIONS.md#34-test-what-other-tools-show-before-adding-it), so they are not on the page.
- It says when a company's latest report showed under six months of cash, or at least 1.5 times as many shares as a year before.
- It gives no rating to stocks it was not tested on: over $20, thinly traded, or not on a U.S. exchange.
- A stock that normally trades under $250,000 a day is rated only on a day it trades more, with counts from 52,207 days like that.
- Stocks from $5 to $20 have their own model and counts. A new one always comes with a caution, because the pumps the SEC described in December 2026 often looked calm until they collapsed.
- It asks how you heard about the stock, and answers with what the FBI and FINRA warn about. The answer is not saved and does not change the rating.
- `page --export FOLDER` saves a version that may be shared: ratings and signs, none of Yahoo's prices, TradingView's chart on request, and made-up stocks in the game. The daily run publishes it to GitHub Pages only if `runs/ratings/online.txt` exists.
- It never calls a stock safe. The best answer the page gives is "Nothing stands out", next to "That is not a green light."
- The model file is not in this repository. Without it, the rating uses the strongest single sign.

## What it found

Results as of December 23, 2026. "Fell sharply" is one fixed ten-session rule used everywhere below.

| Question | Answer |
|---|---|
| Do alerts logged in advance mark days that end badly? | Yes. 70% fell sharply (86 finished alerts), against 51% of ordinary days for the same tickers. |
| Does that hold outside the watchlist? | Yes, but smaller. Across 2,133 tickers, 37% of 14,676 alerts fell sharply, against 21% of ordinary days for equally volatile stocks. |
| Can a model do better? | Yes. With the same number of picks per day, gradient boosting hit 63%, the alert score 38%, and volatility alone 53%. |
| Do SEC filings warn before the price does? | Two of six kinds do. On days when the price looked calm, 28% of stocks that had recently registered shares for sale fell sharply, against 12% of others. |
| Does a stock's past warn before the price does? | Three of seven signs do. On calm days, 28% of stocks that had lost 90% in a year fell sharply, against 12% of others. |
| Do a company's own reports warn? | A little. On calm days, 15% of stocks low on cash or adding shares fast fell sharply, against 10% of others. Debts and missing sales did not pass. |
| Can you make money from it? | Not shown. Shorting every alert earns about nothing after 1% costs each way, before borrow fees. |
| Does social media see it coming? | No sign of it. Bluesky posts rise on the alert day, not in the five sessions before. Days with unusually many posters were not clearly worse either, but only 28 could be tested. |

The first row was recorded as it happened. The market and model rows look back over stocks still listed in late 2026, so companies that disappeared earlier are missing.

**Live test in progress.** The model was frozen on December 23, 2026. It now logs its picks after each close, before the next open. One verdict comes after 60 finished sessions, in April 2027 at the earliest. The rules were [registered in advance](docs/forward_test_registration.json).

## Start here

On Windows, from the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock
.\.venv\Scripts\python.exe observatory.py demo
.\.venv\Scripts\python.exe -m streamlit run dashboard/dashboard.py
```

Select **Observatory / demo_v2** in the sidebar for the offline demonstration. A fresh clone generates fictional data; if local historical bars exist, it replays those instead. Both use October 24, 2025 and evaluate through November 7. The data source is labeled explicitly. The local historical demo includes one invalid ticker and exits with status 1 for partial coverage; the synthetic demo exits with status 0.

After installing dependencies, subsequent starts only need the Streamlit command. On macOS/Linux, use `.venv/bin/python` instead of `.venv\Scripts\python.exe`.

## Daily use

Your personal watchlist and generated runs are local files excluded from Git. On a fresh clone, initialize the reviewed starting cohort:

```powershell
Copy-Item source/MAIN/watchlist.example.txt source/MAIN/watchlist.txt
# Edit watchlist.txt before the first run.
.\.venv\Scripts\python.exe observatory.py daily
```

```powershell
.\.venv\Scripts\python.exe observatory.py daily
.\.venv\Scripts\python.exe observatory.py report
```

`daily` uses the approved candidate registry, freezes the session's exact universe, scans it, recovers sessions missed while the computer was off, retries failed prices, updates fixed-session outcomes, refreshes readiness, and writes a briefing. It returns status 1 when market coverage is partial. The scanner defaults to the latest completed NYSE session plus a 30-minute completion buffer. Exchange holidays and early closes are respected.

Recommended schedule:

| When | Command | Purpose |
|---|---|---|
| Every trading day, 30–60 minutes after the close | `observatory.py daily` | Scan approved tickers and update outcomes |
| Once or twice per week after `daily` | `observatory.py discover` | Find a new review batch |
| After discovery | Streamlit dashboard | Review candidates and record decisions |
| Weekly | `observatory.py candidates revalidate` | Flag listing, identity, data, and corporate-action issues |

Recovered rows use the universe as it stood at that session's close. They are timestamped when they were made, so they count as late and stay out of the prospective result. `observatory.py catch-up` runs this step alone.

Run the workflow consistently for at least 12 weeks before drawing conclusions about alert quality. A session with no alerts is a valid result.

Discover and review new candidates separately:

```powershell
.\.venv\Scripts\python.exe observatory.py discover
.\.venv\Scripts\python.exe observatory.py candidates list --state needs_review
.\.venv\Scripts\python.exe observatory.py candidates hold TICKER --reason "Corporate action requires review"
.\.venv\Scripts\python.exe observatory.py candidates revalidate
```

Approval and rejection now require a structured review. The command form is:

```powershell
.\.venv\Scripts\python.exe observatory.py candidates approve TICKER --reason "Validated listing; 4.1x volume; no corporate action found" --identity-checked --liquidity-checked --catalyst-category none_found --corporate-action none_found --data-quality complete --evidence-url "https://www.sec.gov/edgar/search/"
```

The dashboard presents the same fields and also identifies older approvals that still need structured documentation.

Check the registered 12-week study without downloading data:

```powershell
.\.venv\Scripts\python.exe observatory.py study
```

The study freezes `activity-v2`, its threshold, and the fixed outcome version for the workspace. Each daily run also freezes a volume-only and largest-gainer comparison selected from that session's successfully scanned approved universe. The dashboard shows progress toward the 10-, 30-, and 60-session review gates. Progress counts sessions scanned before the next open, not days on the calendar. The study's alerts use no machine learning. The model below is tested separately and does not affect them.

Discovery reads official Nasdaq Trader symbol directories, applies security-type exclusions, computes `discovery-v1` features, and nominates no more than ten symbols. Human approval is required before a symbol enters routine scans. Approval means “include this security in future research scans.” A session's universe remains frozen, so approvals made afterward begin with the next uncaptured completed session.

Repeated discovery for the same session returns its saved result instead of redownloading the entire market. Use `--force` only when an intentional same-session retry is necessary. Provider failures remain incomplete coverage and are not scored as normal activity.

Replay or choose inputs explicitly:

```powershell
python observatory.py scan --session 2026-09-08 --historical-run runs/2025-11-07_2227_1y
python observatory.py scan --watchlist-mode override --watchlist source/MAIN/watchlist.txt
python observatory.py backtest --start 2025-01-01 --end 2025-11-07 --tickers FEMY PRPL
```

Live commands download data from Yahoo through yfinance. An old historical run supplies old tiers; create a new historical run when refreshing the monitored universe. Historical replays are retrospective, not proof of out-of-sample prediction. `--prices-dir` on scan, track, or backtest reads local `TICKER.csv` or `TICKER/signals.csv` instead of downloading.

Historical analysis writes a new v2 run with `MASTER_OUTCOMES.csv`, `ACTIVITY_EPISODES.csv`, and descriptive intervals.

## Market lab

Tests the same alert rule on every listed common stock at $5 or less, backtests it with costs, and compares it with trained models.

```powershell
.\.venv\Scripts\python.exe observatory.py lab download
.\.venv\Scripts\python.exe observatory.py lab build
```

`download` takes about ten minutes, saves as it goes, and resumes if interrupted. `build` takes about two minutes and writes `runs/market/results.json`.

- The vectorized rules are tested to match the study's frozen scoring and outcome functions exactly.
- Broken split adjustments are found by a price jump that arrives with falling volume. They are corrected from the recorded split, or the history is cut there.
- Alerts are compared with ordinary days in the same month and volatility tenth.
- The backtest enters at the next open, holds one position per ticker, and reports a range of trading costs and borrow fees. It has no data on whether shares could be borrowed.
- Models are retrained each quarter on days whose outcomes had already finished. Settings were fixed before the first run.
- Intervals take the wider of resampling whole tickers and resampling 20-session blocks. Model intervals use the blocks.

### Forward test

```powershell
.\.venv\Scripts\python.exe observatory.py lab freeze    # once: train, save and register the rules
.\.venv\Scripts\python.exe observatory.py lab log       # log the latest session; `daily` does this automatically
.\.venv\Scripts\python.exe observatory.py lab forward   # check the record and show progress
```

- `freeze` works once per folder. Logging stops if the model file, the feature code or the predictions change.
- Nothing counts unless its prices were in hand before the next open. A session this computer missed is logged from the backup below, or stays missed.
- Each entry is sealed with a hash of the entry before it, so edited or deleted sessions are detected.
- The model needs 22 sessions of prices. If fewer than 90% of the requested stocks have all of them, it retries, then logs nothing.
- The question, the 60-session target and the pass rule are written to `runs/forward_v1/registration.json` before the first pick.

## Docker and the price backup

The image holds the exact Python and package versions the frozen model was trained with, checked by hash.

```powershell
docker build -t microcap-observatory .
docker run --rm microcap-observatory demo
docker run --rm --entrypoint python microcap-observatory -m unittest discover -s tests
```

[A scheduled GitHub job](.github/workflows/backup.yml) builds that image after each close and saves the session's prices, in case the main computer is off. The next `daily` run logs any missed session from them.

- The backup stores prices, not picks. The frozen model produces the picks later, and neither the model nor the saved prices can change.
- Only the first upload counts, and GitHub's own upload time must be before the next open.
- Files are encrypted before upload, because the price data may not be republished. The key stays on the main computer.
- A missed session is only added before later ones are logged, never behind them.

## Running it in the cloud

```powershell
.\.venv\Scripts\python.exe observatory.py cloud run                 # do whatever the last session still needs
.\.venv\Scripts\python.exe observatory.py cloud compare <folder>    # check this record against another copy of runs/
```

A private repository holds the data and a scheduled job that runs this repository's Docker image after each close, then commits the result. GitHub may start a job hours late or skip it, so tries begin before the close, and every run checks what is missing and does only that. The job fails, and GitHub sends an email, when the last try before the next open leaves a session unfinished or when a whole day passed without a run.

## Social tracker

Measures whether people talk about these stocks before an alert or only after it.

```powershell
.\.venv\Scripts\python.exe observatory.py social collect
.\.venv\Scripts\python.exe observatory.py social halts
.\.venv\Scripts\python.exe observatory.py social build
```

`collect` fetches Bluesky cashtag posts for every scanned ticker and Reddit mention counts from ApeWisdom. It needs no API keys, fills gaps in Bluesky history, and records failed windows as missing rather than as zero. `halts` adds Nasdaq trading halts, at the feed's limit of one request a minute. `build` writes a self-contained results page to `runs/site/index.html`.

For daily Reddit counts across five feeds, run `python observatory.py social reddit`. On Windows, run `.\scripts\schedule_reddit.ps1` once to register a separate 3:30 PM local task (including weekends). It runs while signed in and can start late if the computer was asleep. A missed 24-hour window cannot be reconstructed. Successful feeds are saved once per Tijuana date in `runs/social/apewisdom.db`. Reruns retry missing feeds and rebuild the exports. This history is separate from the combined feed in the market workflow.

See `exports/reddit_daily/Claude.txt` for the data dictionary and `status.json` in that folder for coverage. The export includes the latest feeds, a 30-day extract of the stocks on the stock check page and dated history. The experimental attention score needs the 20 days before to have been saved. A symbol that a saved feed does not list had no mentions that day.

- Attention is distinct accounts per session, scored against the ticker's own last 20 sessions with a Gamma-Poisson model, which holds up when most days are zero.
- Posts made after the close count toward the next session.
- Accounts that repeat one template are labelled as automated, and results are shown with and without them.
- Intervals resample whole tickers.
- Accounts and post IDs are stored only as salted hashes, and post links are not kept. The page contains aggregates only.

StockTwits and Reddit are not collected directly, because their terms require approval.

## How it works

- One shared score with prior-session baselines and a strict `score > 50` threshold; maximum 130 points.
- Exactly ten exchange sessions for final outcomes; missing bars are never silently filled or compressed.
- Neutral outcomes: `sharp_reversal`, `sustained_gain`, `mixed`, or `pending`. These are price patterns, not manipulation findings.
- Immutable successful observations and finalized outcomes, atomic files, and a shared writer lock.
- Full scan-status records, archived input bars, per-rule explanations, and consistent dashboard denominators.
- A research queue, ticker event timeline, and editable notes with evidence URLs.
- Review-first candidate discovery, durable state transitions, approved-universe snapshots, and quiet comparisons.
- Coverage-aware imported social evidence and separate combined-evidence classifications.
- Separate legacy display and optional reconstruction workflow.

See [Decisions](docs/DECISIONS.md) for why it works this way and where it is weak. See [Methodology](docs/METHODOLOGY.md) for scoring, candidate selection, outcomes, and limitations. See [Data formats](docs/DATA_FORMATS.md) for workspace files and the social import contract.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The suite runs offline on fixed data, including the market lab, missed-session recovery, the social tracker, Streamlit interaction, discovery ranking, review gates, universe snapshots, social coverage, and repeatable daily runs. Local validation used Python 3.14.3. `tests/test_odd_data.py` tries the price rules on made-up histories and needs `pip install hypothesis`; without it, those tests are skipped. The page has its own tests: `npm --prefix web test`. `npm --prefix web run test:browser` opens the built page in a real browser at computer and phone size and checks it for people with poor eyesight or screen readers. It needs `npx playwright install chromium` once, inside `web/`. CI runs on Python 3.12 and 3.14, inside the Docker image, and on the page. `requirements.lock` pins every package with hashes for Python 3.14; `requirements-tested.txt` lists only the direct ones.

## License

MIT License. See [LICENSE](LICENSE).
