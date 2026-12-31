# Chess Review

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Mistake%20Trainer-1B365D?logo=githubpages&logoColor=white)](https://kristofferm1996.github.io/chess-review/)
![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![SQL Server & Azure SQL](https://img.shields.io/badge/T--SQL-SQL%20Server%20%2F%20Azure%20SQL-CC2927)
![Azure Functions](https://img.shields.io/badge/Azure-Functions%20%2B%20Key%20Vault%20%2B%20Bicep-0078D4)
![Power BI PBIP](https://img.shields.io/badge/Power%20BI-PBIP%20Star%20Schema-F2C811?logoColor=black)
![React & TypeScript](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black)
![Stockfish 19](https://img.shields.io/badge/Engine-Stockfish%2019-2A7B88)
![Tests](https://img.shields.io/badge/Tests-96%20Python%20%2B%2014%20Web%20%2B%205%20Integration-2E7D32)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569)](LICENSE)

An end-to-end **data integration, cloud automation, BI analytics, and interactive web** project: incrementally sync chess history from the Chess.com Published Data API into SQL Server / Azure SQL, pinpoint the first decisive mistake in lost games with Stockfish 19, publish annotated chapters to a private Lichess study with zero duplicates, reconcile both systems after every run, analyze 13 years of play in a Git-tracked Power BI Project (`.pbip`), and drill real game mistakes on an interactive React + TypeScript chessboard.

**Quick jump:** **[Play the live Mistake Trainer →](https://kristofferm1996.github.io/chess-review/)** · [Architecture](#architecture-at-a-glance) · [Power BI Report](#power-bi-report-what-can-8696-games-teach-me-about-my-chess) · [Interactive Mistake Trainer](#interactive-mistake-trainer-milestone-5--react--typescript) · [Live Azure Deployment](#live-azure-deployment-milestone-3) · [Data Model](docs/data-model.md) · [Tests](#tests)

| Verified milestone metric | Result |
|---|---|
| **Games synced & validated** | `8,696` across `55` monthly archives (`8,650` rated standard included; `46` excluded transparently) |
| **Stockfish 19 diagnostic sample** | `500` deterministic SHA-256 stratified losses (`depth = 12`, `±4.1 pp` at 95% CI, `100%` clock coverage) |
| **Duplicate Lichess chapters / Reconciliation diffs** | **`0` duplicates** · **`0` discrepancies** (verified both locally and live in Azure) |
| **Azure cloud deployment (`swedencentral`)** | Live with passwordless Managed Identity, RBAC Key Vault, SQL Free Offer `AutoPause`, and `USD 0` spend (`FreeTrial` + `spendingLimit: On`) |
| **Interactive practice trainer (`web/`)** | `60` anonymized, `python-chess`-verified Stockfish 19 puzzles in React 19 + strict TypeScript (`~93 kB` gzipped · [Live on GitHub Pages](https://kristofferm1996.github.io/chess-review/)) |
| **Automated quality gates** | `96` Python offline tests + `14` Vitest UI/engine tests + `5` LocalDB/Stockfish integration tests + `ruff` + Bicep compile/lint + `0` npm audit vulnerabilities |

---

## Architecture at a glance

```mermaid
flowchart LR
    ChessCom["Chess.com API<br/>(Sequential + ETag 304)"] --> Pipeline["Python Pipeline<br/>(CLI locally / Azure Functions Timer 04:00 UTC)"]
    KV["Azure Key Vault<br/>(RBAC · lichess-token)"] -. "Managed Identity" .-> Pipeline
    Pipeline <--> SF["Stockfish 19 UCI<br/>(Win-chance + CP loss)"]
    Pipeline -- "Atomic Archive Tx<br/>(ActiveDirectoryMsi · No SQL Passwords)" --> SQL["SQL Server LocalDB / Azure SQL<br/>dbo.* Operational + report.* Star Schema"]
    Pipeline -- "2-Phase Outbox + Read-Back Reconcile" --> Lichess["Lichess Private Study<br/>(64-Chapter Rollover · No Deletes)"]
    SQL -- "Privacy-Filtered Views<br/>(No Usernames / URLs / PGN)" --> PBI["Power BI PBIP<br/>(4 Pages · 57 DAX Measures)"]
    SQL -- "Anonymized FEN Export<br/>(--export-puzzles)" --> Web["React + TypeScript Trainer<br/>(60 Stockfish 19 Puzzles)"]
```

- **Milestones 1, 2, 4 & 5** are complete and verified end-to-end (Chess.com ETag sync, T-SQL schema + `report.*` star-schema views, Stockfish 19 analysis with deterministic SHA-256 stratified sampling, idempotent Lichess study export + reconciliation, a 4-page Power BI PBIP report, and an interactive React + TypeScript mistake trainer).
- **Milestone 3 (Azure)** is deployed live via Bicep (`infra/main.bicep`, `infra/budget.bicep`) in `swedencentral`: the first live end-to-end cloud run succeeded cleanly (`0` discrepancies, `8,696` games synced, `8,650` rated in `report.v_fact_games`, `2` Linux Stockfish 19 analyses, `1` pre-existing Lichess chapter recovered without a duplicate `POST` + `1` new chapter published). The automated daily `04:00 UTC` timer is currently collecting its 3 consecutive unattended runs.

---

## The problem

Chess.com exposes a read-only archive API, while Lichess Studies offer interactive review boards with comments and engine sidelines. Connecting two real external systems cleanly — and turning raw history into honest analytics — requires solving concrete engineering and modeling problems:

- Chess.com archives include unrated, aborted, or ambiguous games and rate-limit parallel calls.
- Raw centipawn drops fire constantly inside already-decided positions (`+9 → +6.5` or `-6 → -9`), burying real turning points.
- Lichess studies have a hard **64-chapter limit**, strict `HTTP 429` throttling, and **no idempotency key** on `POST /import-pgn` — a dropped response after Lichess creates a chapter must never produce a duplicate.
- Chess BI easily misleads if rating scales are blended across time classes, if Oslo daylight saving time (`CET/CEST`) breaks session boundaries, or if openings are ranked by raw win rate on tiny samples instead of **impact (`Rate × Volume`)**.

---

## Power BI report (*"What can 8,696 games teach me about my chess?"*)

Built as a Git-friendly Power BI Project ([power-bi/chess-review.pbip](power-bi/chess-review.pbip)) on top of privacy-filtered `report.*` star-schema T-SQL views ([docs/data-model.md](docs/data-model.md)). No opponent usernames, game URLs, or PGNs ever enter Power BI.

### Key findings from `8,650` rated games & `500` Stockfish 19 losses

| Question | Verified evidence (`n`, Elo-adjusted) | Takeaway |
|---|---|---|
| **Is the rating calibrated?** | `49.5%` actual vs. `49.5%` Elo expected (`-0.0 pp`); Rapid `5,987`, Blitz `2,219`, Bullet `434` *(Daily `n = 10` excluded from trend unless selected)* | Ratings are accurately calibrated; deviations by opening or time of day reflect genuine strengths/weaknesses. |
| **Which openings cost the most points?** | As Black: **Scotch Game** (`-14.6 pp`, `n = 286`, **`-41.6 net pts`**) and **Italian Game** (`-4.6 pp`, `n = 887`, **`-40.4 net pts`**) cost ~4× more total points than King's Gambit (`-10.8 pts`); as White, **Zukertort** adds **`+121.6 pts`** (`+7.2 pp`, `n = 1,692`) | Prioritizing by `Net Points = (Actual − Elo) × Games` highlights high-volume Black `1.e4` replies immediately. |
| **Does time of day or tilt matter?** | Elo-adjusted: **Morning (06–11)** beats **Evening (18–23)** by **`+3.4 pp`**; **Game 11+** drops to `47.4%`; **After Loss** (`-0.4 pp`, `n = 3,254`) ≈ **After Win** (`+0.2 pp`, `n = 2,918`) | Evenings are slightly weaker, but there is no clear sign of fatigue in long sessions, and **no tilt signal after losses**. |
| **Where & why are games actually lost?** | Stockfish 19 (`n = 500` stratified): **`94.7%`** of decisive blunders happen pre-endgame (`50.2%` middlegame, `44.4%` moves 1–10, `5.3%` endgame); **`92.4%`** happen with **>2 min left** (`70.4%` with `5m+`, only `1.4%` under `30s`) | Losses are **not time trouble** — and `62%–80%` of sampled Scotch, Italian, and Bishop's losses fail in moves 1–10, directly explaining Page 2. |

### 1. Overview — Volume, Elo calibration, rating trajectory & data hygiene
![Overview page](docs/images/overview.png)

### 2. Openings — Diverging Elo gap and `Net Points` impact prioritization (min. 50 games)
![Openings page](docs/images/openings.png)

### 3. When I play — Oslo local time (CET/CEST), 30-minute sessions & Elo-adjusted tilt check
![When I play page](docs/images/when-i-play.png)

### 4. Where games are lost — Stockfish 19 diagnostics (`n = 500` stratified random losses)
![Where games are lost page](docs/images/where-games-are-lost.png)

---

## Interactive mistake trainer (Milestone 5 — React & TypeScript)

**[Try the live Mistake Trainer on GitHub Pages →](https://kristofferm1996.github.io/chess-review/)**

Built in [`web/`](web/) using **React 19, strict TypeScript, Vite, and `chess.js`** with the same deep-navy & slate visual system as the Power BI report. Positions are exported through an explicit privacy firewall (`python -m chess_review --export-puzzles web/public/puzzles.json --limit 60`) that validates every FEN, legal move, and multi-move Stockfish continuation with `python-chess` while stripping all usernames, URLs, and PGN headers.

![Interactive React + TypeScript mistake trainer](docs/images/practice-trainer.png)

- **Train on real blunders:** Recognizes three outcomes — Stockfish's best move (`Solved`), your actual game blunder (`crimson callout` with win-chance drop), or another legal move — with click-to-move, drag-and-drop, inline pawn promotion picker (`Q/R/B/N`), and live material balance indicator.
- **Visual learning tools:** Evaluation bar, progressive 2-stage hints (pulsing piece highlight → solution reveal), **3-mode post-move inspection** (`Compare arrows` with teal best vs. crimson blunder, clickable SAN engine variation chips `5.Nh4` `5…h5`…, and `Play blunder` showing the live eval drop), keyboard shortcuts (`←/→`, `H`, `R`, `F`), phase/opening/time-class filters, and `localStorage` accuracy & streak tracking.

Run locally:

```powershell
.\.venv\Scripts\python.exe -m chess_review --export-puzzles web\public\puzzles.json --limit 60
cd web
npm install
npm run dev
```

---

## Live Azure deployment (Milestone 3)

Full architecture diagram, Stockfish-in-Azure hosting comparison, cost breakdown, approval-gated deployment commands, and one-line teardown live in [docs/azure-architecture.md](docs/azure-architecture.md).

### Verified live cloud run (`swedencentral`, `FreeTrial` with `spendingLimit: On`)

| Check | Live verified outcome |
|---|---|
| **Infrastructure as Code** | `infra/main.bicep` + `infra/budget.bicep` compiled, linted (`0` errors/warnings), validated via `what-if`, and deployed cleanly |
| **Zero-secret authentication** | Key Vault reference `LICHESS_TOKEN` = `Resolved` via Managed Identity; Azure SQL `azureADOnlyAuthentication: true` connected via `IDENTITY_ENDPOINT` + `SQL_COPT_SS_ACCESS_TOKEN` (zero SQL passwords) |
| **First end-to-end cloud run (`run_id = 1`)** | `status = completed` (`3m 02s` full initial backfill): `55` archives, `8,696` games inserted, `8,650` rated verified in `report.v_fact_games`, `2` Linux Stockfish 19 analyses, `1` existing Lichess chapter recovered with **zero duplicate POST** + `1` new chapter published, **`0` discrepancies** |
| **Cost guardrails** | Azure SQL Serverless Free Offer with `useFreeLimit: true` + `freeLimitExhaustionBehavior: 'AutoPause'` (never `BillOverUsage`), subscription `spendingLimit: On` (`USD 0`), monthly budget email alert (`50 NOK`), and single-command `az group delete` teardown |
| **Unattended schedule** | `daily_chess_review` (`0 0 4 * * *` UTC, `DAILY_LIMIT=2`) registered and actively collecting 3 consecutive automated runs |

---

## What it does

For a configured Chess.com username, the pipeline:

1. fetches monthly archives sequentially from the Chess.com Published Data API using `ETag` / `If-None-Match` (`304 Not Modified`) and transient-only retries (`429`/`5xx`, honoring `Retry-After`)
2. validates each game with `python-chess`, cross-checking both sides' API result codes against the PGN `Result` header, move list, and duplicate URLs; unclear records are flagged with `needs_review = 1` and an explicit `review_reason`
3. commits each archive's `last_fetched_at`, `ETag`, expected count, and games in a single T-SQL transaction
4. analyzes unanalyzed lost games with Stockfish 19 (newest-first or via deterministic SHA-256 proportional stratified sampling across time classes, with optional parallel local workers) using both centipawn loss (`>= 200 cp`) and Lichess's winning-chances curve (`>= 15 pp` drop), recording game phase, remaining clock time, FEN before the mistake, and a multi-move principal variation
5. publishes annotated chapters to a private Lichess study (`POST /api/study/{studyId}/import-pgn`, `study:write`) with the Chess.com URL embedded in `[Link]` and the root comment, oriented to the player's side, with the mistake comment and engine sideline
6. persists upload state (`sending` → `sent`) before and after every Lichess `POST`, always reads existing chapters (`GET /api/study/{studyId}.pgn`, `study:read`) before posting or retrying after a lost response, waits at least 60 seconds after `HTTP 429`, rolls over across studies at the 64-chapter limit, and never deletes anything on Lichess
7. reconciles SQL archive counts (`dbo.v_archive_reconciliation`) and `dbo.lichess_uploads` against live Lichess studies, logging fetched, analyzed, sent, review items, and discrepancies
8. serves a clean privacy-filtered `report.*` star schema directly to Power BI Desktop

Anything unclear is flagged for review. The program never guesses.

---

## Try it

Requirements: Python 3.12+, Microsoft SQL Server Express LocalDB on Windows (or Azure SQL), a local Stockfish binary (for `--analyze`), Power BI Desktop (to open `power-bi/chess-review.pbip`), and a private Lichess study + Personal Access Token with `study:read` and `study:write` (for `--publish`).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your Chess.com username, SQL connection string, Stockfish path, Lichess study ID(s), and token. Never commit `.env` to Git.

Initialize the database (both `dbo.*` operational tables and `report.*` Power BI views) and sync twice to verify idempotency:

```powershell
.\.venv\Scripts\python.exe -m chess_review --init-db
.\.venv\Scripts\python.exe -m chess_review
.\.venv\Scripts\python.exe -m chess_review
```

Analyze lost games (newest-first, or a deterministic stratified sample in parallel), preview Lichess uploads with `--dry-run`, then publish and reconcile:

```powershell
.\.venv\Scripts\python.exe -m chess_review --skip-sync --analyze --limit 1
.\.venv\Scripts\python.exe -m chess_review --skip-sync --analyze --stratified --limit 500 --depth 12 --workers 8 --verbose
.\.venv\Scripts\python.exe -m chess_review --skip-sync --publish --limit 1 --dry-run
.\.venv\Scripts\python.exe -m chess_review --skip-sync --publish --limit 1
```

Example output using a fictional player (`alice_chess`):

```text
# Dry run before publishing
Run summary (dry run — no writes)
  archives checked:      0
  archives unchanged:    0
  fetched:               0
  would insert:          0
  already stored:        0
  would flag for review: 0
  analyzed:              0
  sent:                  0
  discrepancies:         0
Preview of Lichess study uploads (1):
  - [would send] study=Study001 | 2026-02-10 | Sicilian Defense | 12...d6? | https://www.chess.com/game/live/100002
      comment: First major mistake (middlegame): 12...d6 drops evaluation from -0.10 to -2.60 (loss: 2.50 pawns, -21.5% win chance). Better: 12...Nc6 13.d4 cxd4. Clock: 9:00.

# Live publish + reconciliation
Run summary
  archives checked:      0
  archives unchanged:    0
  fetched:               0
  inserted:              0
  already stored:        0
  analyzed:              0
  sent:                  1
  discrepancies:         0
```

Useful CLI flags:

- `--init-db` creates the LocalDB database (if needed) and applies ordered `dbo.*` migrations and `report.*` Power BI views
- `--dry-run` previews database inserts and Lichess uploads without writing to SQL or posting to Lichess
- `--analyze --limit N [--stratified] [--depth D] [--workers W]` runs Stockfish on unanalyzed lost games
- `--publish --limit N` publishes analyzed mistakes to Lichess and reconciles studies
- `--game-url URL`, `--skip-sync`, `--archive YYYY-MM`, `--ignore-etag` control scope
- `--status`, `--show-review`, `--reconcile` inspect local DB state, flagged records, and DB ↔ Lichess parity
- `--export-puzzles PATH --limit N` exports anonymized, `python-chess`-verified Stockfish mistake puzzles for `web/`

---

## Choices worth explaining

**A lost Lichess response — or a fresh database — never creates a duplicate chapter.** `LichessClient.import_chapter()` never blindly retries `POST /import-pgn`. `publisher.py` always reads existing study chapters first and persists `upload_status = 'sending'` before posting; if a response is lost, it reads back `GET /api/study/{studyId}.pgn` and searches for the canonical Chess.com game URL before attempting another `POST`. This was proven live when the freshly created Azure SQL database automatically recovered the chapter previously uploaded from LocalDB without creating a duplicate.

**The 64-chapter Lichess cap is handled defensively.** Exceeding 64 chapters can return either `HTTP 400` or `HTTP 200` with an empty `chapters` array. The publisher handles both shapes, tracks capacity in `dbo.lichess_studies`, rolls over across `LICHESS_STUDY_IDS`, or parks remaining items as `study_full`.

**Mistake detection combines centipawns with winning chances.** Using Lichess's logistic winning-chances curve alongside the `200 cp` threshold filters out meaningless swings inside already-decided positions.

**Games and `last_fetched_at` commit atomically.** If inserting a game fails mid-archive, SQL Server rolls back both `dbo.games` and `dbo.archive_sync`, so the next run retries that month rather than skipping it with `304 Not Modified`.

**Linux Azure Functions Managed Identity + Serverless `AutoPause` wakeup.** On Linux App Service / Functions, Managed Identity is served via `IDENTITY_ENDPOINT` + `IDENTITY_HEADER` (not VM IMDS `169.254.169.254`), and a paused Serverless Azure SQL DB returns transient `40613` or `TCP Provider: Timeout error [258]` while resuming after `autoPauseDelay: 60`. `chess_review/db.py` acquires the Entra ID token directly from `IDENTITY_ENDPOINT`, injects it via `SQL_COPT_SS_ACCESS_TOKEN (1256)`, and retries wakeup errors automatically — zero SQL passwords, zero extra identity SDK bloat.

**Subscription preflight dictated `Y1` in `swedencentral` over `FC1` in `norwayeast`.** Checking `az account` and running `az deployment group validate` *before* provisioning revealed that `FreeTrial` (`spendingLimit: On`) blocks Flex Consumption (`FC1`) and assigns `Y1` quota `0` in `norwayeast`, while granting full `Y1` + Azure SQL Free Offer quota in adjacent `swedencentral`. Deploying there preserved the hard `spendingLimit: On` cap (`USD 0` spend) while keeping the upgrade path to `FC1` on Pay-As-You-Go documented in [docs/azure-architecture.md](docs/azure-architecture.md).

**All BI rules live in `report.*` T-SQL views and version-controlled PBIP.** UTC-to-Oslo conversion (`AT TIME ZONE 'Central European Standard Time'`) handles DST cleanly while computing >30-minute session gaps in UTC so clock shifts never distort sessions. Rating measures guard with `HASONEVALUE(time_class)`, opening tables prioritize by `Net Points vs. Elo = (Score − Elo) × Games`, and combo charts share an honest `38%–62%` secondary axis.

**Zero secrets in code or Git.** `.gitignore` excludes `.env`, `notes/`, `tools/`, `*.pbix`, `*.abf`, and Power BI `.pbi/`/`TMDLScripts/` folders; CI tests validate PBIP layout/references, SQL views, and Bicep security/cost guardrails, and GitHub Actions compiles and lints both Bicep templates on every push.

---

## Tests

```powershell
# Python (ruff + 96 offline tests)
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest

# Web (strict TypeScript + 14 Vitest tests + production Vite build)
cd web
npm ci
npm run typecheck
npm test
npm run build
```

Offline Python tests (`96` tests) run without internet, Stockfish, Azure, or SQL Server using fictional players and games, covering Chess.com HTTP/ETag/retry rules, PGN validation, Stockfish winning-chances detection (including mate-loss phrasing and clock-preserved Lichess PGNs) and parallel worker persistence, Lichess 429/64-chapter/lost-response deduplication, SQL view privacy/key consistency, PBIP layout/reference/relationship validation, anonymized puzzle export legality, opening-family SQL parity & PII stripping, ER-diagram & Markdown link integrity, Azure Functions pipeline orchestration, MSI token retries & `40613`/`[258]` wakeup helpers, and Bicep security/`AutoPause` guardrails. Web tests (`14` Vitest + Testing Library tests) verify chess move evaluation across all 60 exported puzzles (`python-chess` ↔ `chess.js` parity), Player-POV eval bar polarity & `#-N` mate parsing, pawn promotion picker (including Escape/backdrop dismissal), clickable SAN PV playback, blunder-eval comparison without spoiling the best move, material balance, `Unsolved only` filter/reset pinning, honest 1st-try accuracy & streaks with `localStorage` persistence, modifier- and focus-safe keyboard shortcuts, and atomic hints. GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs Python 3.12 & 3.13, Bicep `build` + `lint`, and the React/TypeScript `web` build & test job on every push.

Optional local integration tests verify real SQL Server LocalDB (`4` tests) and real Stockfish (`1` test):

```powershell
$env:LOCALDB_TEST_CONNECTION_STRING = "Server=(localdb)\MSSQLLocalDB;Database=ChessReview_Test;Trusted_Connection=yes;Encrypt=no"
.\.venv\Scripts\python.exe -m pytest -m localdb

$env:STOCKFISH_PATH = "tools\stockfish\stockfish\stockfish-windows-x86-64-universal.exe"
.\.venv\Scripts\python.exe -m pytest -m stockfish
```

---

## Limits

- Milestone 3's Azure deployment passed its first live end-to-end cloud run (`0` discrepancies); the daily `04:00 UTC` timer is currently collecting its 3 consecutive unattended runs.
- Linux Consumption (`Y1`) is supported by Microsoft until September 30, 2028; migrating to Flex Consumption (`FC1`) requires a Pay-As-You-Go subscription.
- Chess.com Published Data API archives can lag 12–24 hours behind live play.
- Chess.com and Lichess HTTP calls are strictly sequential to stay safely within API rate limits.
- Stockfish analysis is CPU-bound; large historical samples (such as the 500-game Page 4 sample) are best run locally with `--workers`, while daily cloud runs stay capped via `DAILY_LIMIT`.
- Bullet (`n = 25` in the 500-game sample) and Daily (`n = 10` overall) have small sample sizes and are explicitly marked as such rather than over-interpreted.

---

## Files

| Path | Contents |
|---|---|
| [`chess_review/`](chess_review/) | Core Python package (`chesscom_client`, `parser`, `analyzer`, `lichess_client`, `publisher`, `puzzles`, `db`, `models`, `sync`, `cli`, `config`, `sql_loader`) |
| [`sql/`](sql/) | Ordered T-SQL migrations (`schema/`), reconciliation/queue views (`views/`), and parameterized queries (`queries/`) |
| [`power-bi/`](power-bi/) | `report.*` star-schema SQL views (`sql/`), DAX measures (`dax/`), slate theme (`theme.json`), PBIP report (`chess-review.pbip`), and Norwegian build guide (`Oppskrift.md`) |
| [`infra/`](infra/) | Bicep templates (`main.bicep`, `budget.bicep`) and Managed Identity SQL grant script (`sql_grant_managed_identity.sql`) |
| [`azure_function/`](azure_function/) | Azure Functions Python v2 timer trigger (`function_app.py`, `host.json`, `requirements.txt`) |
| [`web/`](web/) | Milestone 5 React 19 + strict TypeScript interactive mistake trainer (`src/`, `public/puzzles.json`, Vitest tests) |
| [`docs/`](docs/) | Data model & star schema ([`data-model.md`](docs/data-model.md)), Azure architecture & cost estimate ([`azure-architecture.md`](docs/azure-architecture.md)), and Power BI + web screenshots (`images/`) |
| [`tests/`](tests/) | `96` offline unit/PBIP/Bicep/puzzle/doc-sync tests plus opt-in LocalDB (`-m localdb`) and Stockfish (`-m stockfish`) integration suites |
| [`.github/workflows/`](.github/workflows/) | GitHub Actions CI ([`ci.yml`](.github/workflows/ci.yml): Python 3.12/3.13, Bicep, React/TypeScript) and static GitHub Pages deploy ([`pages.yml`](.github/workflows/pages.yml)) |
| [`LICENSE`](LICENSE) | MIT License |

The code was written with AI coding agents.
