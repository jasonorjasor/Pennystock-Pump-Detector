# Data formats

Generated workspaces live under `runs/` and are excluded from Git. JSON files use UTF-8, ISO 8601 timestamps, explicit schema or score versions, and UTC for social-event normalization.

## Market workspace

| Path | Contents |
|---|---|
| `workspace.json` | Workspace kind, schema version, score version, and provider mode |
| `observations.csv` | Ticker/session observations and explicit scan status |
| `outcomes.csv` | Provisional and final ten-session outcomes |
| `alerts.csv` | Derived alert and outcome export |
| `summary.json` | Cohort metrics |
| `briefing.md` | Generated daily briefing |
| `latest_scan.json` | Latest scan manifest, universe, coverage, and counts |
| `latest_tracking.json` | Latest outcome-update manifest |
| `daily_jobs.json` | Daily job attempts and completion status |
| `study.json` | Registered study start, frozen rule versions, and evaluation gates |
| `baseline_outcomes.csv` | Prospective volume-only and largest-gainer selections and fixed outcomes |
| `notes.json` | Local observation notes and evidence links |
| `discovery/` | Discovery history, one compressed file per day |
| `attempts/<id>/` | Attempt manifest, archived bars, hashes, and per-ticker results |

The natural key for a market observation or outcome is ticker, session, and score version. The first successful observation and finalized outcome under that key are preserved.

## Candidate registry

`candidates.json` contains these record groups:

- `identities`: symbol, issuer, venue, security type, directory status, listing deficiency, source, and retrieval time
- `candidates`: current state, first-seen time, latest transition time, reason, reviewer, and quiet-comparison flag
- `transitions.review`: identity/liquidity checks, catalyst category, corporate-action status, data quality, and optional evidence URL for human decisions
- `transitions`: prior state, new state, timestamp, reason, reviewer, and source snapshot
- `discovery_runs`: session, configuration, score version, coverage counts, and status
- `observations`: ticker, as-of time, market features, discovery score, collection status, and context flags
- `universe_snapshots`: approved tickers captured for a market session
- `revalidation_runs`: dated identity and data-health reviews
- `files`: name and SHA-256 of every file in `discovery/`

`identities` and `observations` grow by thousands of rows per scan, so they are stored in `discovery/<group>_<date>.json.gz`, one file per day. `read_registry` joins them back together and refuses a file whose contents no longer match its hash. An older registry with everything in `candidates.json` is still read, and is split the next time it is saved.

`approved_watchlist.txt` is a generated newline-delimited export of approved symbols. `source/MAIN/watchlist.txt` remains a local manual seed or override. `source/MAIN/watchlist.example.txt` is the shareable template.

## Social import schema

Imports are limited to 10 MB with at most 10,000 observations and 10,000 coverage records. The entire payload is validated before anything is saved.

```json
{
  "schema_version": 1,
  "data_kind": "research",
  "observations": [
    {
      "source": "reddit:example-community",
      "query_scope": "cashtag:DEMO",
      "source_post_id": "example-1",
      "url": "https://www.reddit.com/r/example/comments/example-1",
      "published_at": "2026-09-10T17:55:00Z",
      "collected_at": "2026-09-10T18:00:00Z",
      "raw_ticker_text": "$DEMO",
      "text": "$DEMO example observation",
      "author_id": "source-author-id",
      "language": "en",
      "engagement": {"score": 3}
    }
  ],
  "coverage": [
    {
      "source": "reddit:example-community",
      "ticker": "DEMO",
      "query_scope": "cashtag:DEMO",
      "start": "2026-09-09T18:00:00Z",
      "end": "2026-09-10T18:00:00Z",
      "collected_at": "2026-09-10T18:00:00Z",
      "status": "complete"
    }
  ]
}
```

Required observation fields are `source`, `query_scope`, `source_post_id`, `url`, `published_at`, `collected_at`, and `text`. Optional fields are `raw_ticker_text`, `author_id`, `language`, and `engagement`.

Required coverage fields are `source`, `ticker`, `query_scope`, `start`, `end`, `collected_at`, and `status`. Valid statuses are `complete`, `not_collected`, `unavailable`, and `failed`; an optional `error` may describe collection failure.

Publication time must not exceed collection time. Collection time must not exceed import time. All timestamps require a timezone.

Posts are deduplicated by source, source post ID, and query scope. Conflicting content under the same identity rejects the batch. Normalized storage keeps a salted author hash rather than the supplied raw author identifier. Ambiguous and multi-ticker posts remain available for review but are excluded from ticker scores.

## Stock check page

`runs/ratings/ratings.json` holds one entry per stock: its state, level, warning signs, and the past rates behind them. `runs/ratings/prices.json` holds the last 65 closes for the chart. `runs/ratings/trades.json` holds the pretend trades for the game: each stock's closes around the day it had doubled, with that day as 1. They are separate because ratings may be shared, but Yahoo's prices may not. `web/demo/` has the same three files for made-up companies, and a test keeps their fields the same. The page's types are in `web/src/data.ts`.

The first two files are rewritten every trading day. `trades.json` changes only when the past rates are rebuilt with `observatory.py lab reference`, and the page works without it, but has no game.

`doubling` is the line on the first screen: the middle stock's price on each day around a doubling (`path`), how many stocks it covers, and how often they were lower after `hold` sessions. `pitch` marks the signs a promoter would show you, such as a big rise.

`cik` is the company's number at the SEC. A stock without one had no filings checked. `year` means its past year of prices was looked at. `similar_past` is how many warnings its past and filings hold, with 2 for two or more. It means `fell` and `higher` count only past days that also had as many. `reported` means a recent report gave its cash or share count, and `reports_through` is the last filing date of the reports used. `filings_through` is the last date covered, or `null` when filings were not used.

`halts` holds the time Nasdaq's list of trading stops was read, and for each stopped stock the day it began (`since`) and the reason (`why`). It is `null` when the list could not be read.

`runs/ratings/year.parquet` keeps a year of Yahoo's prices for the signs that need them. The page's server does not serve it. If it is deleted, the next run downloads it again.

### SEC filings

`runs/filings/` sits next to the workspace and is never committed:

- `contact.txt`: the email address sent to the SEC. Nothing is requested without it.
- `companies.json`: ticker to company number, asked for again after 30 days.
- `2026Q4.parquet` and so on: company number, form and filing date for the forms used.
- `reports_2026Q3.parquet` and so on: each company's cash, spending and share growth from one quarter's reports.
- `reports.json`: the quarter last asked for, and when.
- `status.json`: the day of the last request, and what each file covers.

## Local-only files

The following are excluded from Git:

- Personal watchlists and approved-universe exports
- Market and social research workspaces
- Imported source exports
- Notes and evidence collections
- Provider caches
- SQLite databases and journals
- Credentials, environment files, and private keys
- IDE, agent, and local planning files

Synthetic fixtures intended for automated tests remain under `tests/`.
