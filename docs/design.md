# How Chess Review works

[Back to the project](../README.md)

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

## Architecture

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

## The problem

Chess.com exposes a read-only archive API, while Lichess Studies offer interactive review boards with comments and engine sidelines. Connecting two real external systems cleanly — and turning raw history into honest analytics — requires solving concrete engineering and modeling problems:

- Chess.com archives include unrated, aborted, or ambiguous games and rate-limit parallel calls.
- Raw centipawn drops fire constantly inside already-decided positions (`+9 → +6.5` or `-6 → -9`), burying real turning points.
- Lichess studies have a hard **64-chapter limit**, strict `HTTP 429` throttling, and **no idempotency key** on `POST /import-pgn` — a dropped response after Lichess creates a chapter must never produce a duplicate.
- Chess BI easily misleads if rating scales are blended across time classes, if Oslo daylight saving time (`CET/CEST`) breaks session boundaries, or if openings are ranked by raw win rate on tiny samples instead of **impact (`Rate × Volume`)**.

## Choices worth explaining

**A lost Lichess response — or a fresh database — never creates a duplicate chapter.** `LichessClient.import_chapter()` never blindly retries `POST /import-pgn`. `publisher.py` always reads existing study chapters first and persists `upload_status = 'sending'` before posting; if a response is lost, it reads back `GET /api/study/{studyId}.pgn` and searches for the canonical Chess.com game URL before attempting another `POST`. This was proven live when the freshly created Azure SQL database automatically recovered the chapter previously uploaded from LocalDB without creating a duplicate.

**The 64-chapter Lichess cap is handled defensively.** Exceeding 64 chapters can return either `HTTP 400` or `HTTP 200` with an empty `chapters` array. The publisher handles both shapes, tracks capacity in `dbo.lichess_studies`, rolls over across `LICHESS_STUDY_IDS`, or parks remaining items as `study_full`.

**Mistake detection combines centipawns with winning chances.** Using Lichess's logistic winning-chances curve alongside the `200 cp` threshold filters out meaningless swings inside already-decided positions.

**Games and `last_fetched_at` commit atomically.** If inserting a game fails mid-archive, SQL Server rolls back both `dbo.games` and `dbo.archive_sync`, so the next run retries that month rather than skipping it with `304 Not Modified`.

**Linux Azure Functions Managed Identity + Serverless `AutoPause` wakeup.** On Linux App Service / Functions, Managed Identity is served via `IDENTITY_ENDPOINT` + `IDENTITY_HEADER` (not VM IMDS `169.254.169.254`), and a paused Serverless Azure SQL DB returns transient `40613` or `TCP Provider: Timeout error [258]` while resuming after `autoPauseDelay: 60`. `chess_review/db.py` acquires the Entra ID token directly from `IDENTITY_ENDPOINT`, injects it via `SQL_COPT_SS_ACCESS_TOKEN (1256)`, and retries wakeup errors automatically — zero SQL passwords, zero extra identity SDK bloat.

**Subscription preflight dictated `Y1` in `swedencentral` over `FC1` in `norwayeast`.** Checking `az account` and running `az deployment group validate` *before* provisioning revealed that `FreeTrial` (`spendingLimit: On`) blocks Flex Consumption (`FC1`) and assigns `Y1` quota `0` in `norwayeast`, while granting full `Y1` + Azure SQL Free Offer quota in adjacent `swedencentral`. Deploying there preserved the hard `spendingLimit: On` cap (`USD 0` spend) while keeping the upgrade path to `FC1` on Pay-As-You-Go documented in [docs/azure-architecture.md](azure-architecture.md).

**All BI rules live in `report.*` T-SQL views and version-controlled PBIP.** UTC-to-Oslo conversion (`AT TIME ZONE 'Central European Standard Time'`) handles DST cleanly while computing >30-minute session gaps in UTC so clock shifts never distort sessions. Rating measures guard with `HASONEVALUE(time_class)`, opening tables prioritize by `Net Points vs. Elo = (Score − Elo) × Games`, and combo charts share an honest `38%–62%` secondary axis.

**Zero secrets in code or Git.** `.gitignore` excludes `.env`, `notes/`, `tools/`, `*.pbix`, `*.abf`, and Power BI `.pbi/`/`TMDLScripts/` folders; CI tests validate PBIP layout/references, SQL views, and Bicep security/cost guardrails, and GitHub Actions compiles and lints both Bicep templates on every push.

## The first run in Azure

Full architecture diagram, Stockfish-in-Azure hosting comparison, cost breakdown, approval-gated deployment commands, and one-line teardown live in [docs/azure-architecture.md](azure-architecture.md).

### Verified live cloud run (`swedencentral`, `FreeTrial` with `spendingLimit: On`)

| Check | Live verified outcome |
|---|---|
| **Infrastructure as Code** | `infra/main.bicep` + `infra/budget.bicep` compiled, linted (`0` errors/warnings), validated via `what-if`, and deployed cleanly |
| **Zero-secret authentication** | Key Vault reference `LICHESS_TOKEN` = `Resolved` via Managed Identity; Azure SQL `azureADOnlyAuthentication: true` connected via `IDENTITY_ENDPOINT` + `SQL_COPT_SS_ACCESS_TOKEN` (zero SQL passwords) |
| **First end-to-end cloud run (`run_id = 1`)** | `status = completed` (`3m 02s` full initial backfill): `55` archives, `8,696` games inserted, `8,650` rated verified in `report.v_fact_games`, `2` Linux Stockfish 19 analyses, `1` existing Lichess chapter recovered with **zero duplicate POST** + `1` new chapter published, **`0` discrepancies** |
| **Cost guardrails** | Azure SQL Serverless Free Offer with `useFreeLimit: true` + `freeLimitExhaustionBehavior: 'AutoPause'` (never `BillOverUsage`), subscription `spendingLimit: On` (`USD 0`), monthly budget email alert (`50 NOK`), and single-command `az group delete` teardown |
| **Unattended schedule** | `daily_chess_review` (`0 0 4 * * *` UTC, `DAILY_LIMIT=2`) registered and actively collecting 3 consecutive automated runs |

## The practice page

**[Try the live Mistake Trainer on GitHub Pages →](https://kristofferm1996.github.io/chess-review/)**

Built in [`web/`](../web/) using **React 19, strict TypeScript, Vite, and `chess.js`** with the same deep-navy & slate visual system as the Power BI report. Positions are exported through an explicit privacy firewall (`python -m chess_review --export-puzzles web/public/puzzles.json --limit 60`) that validates every FEN, legal move, and multi-move Stockfish continuation with `python-chess` while stripping all usernames, URLs, and PGN headers.

![Interactive React + TypeScript mistake trainer](images/practice-trainer.png)

- **Train on real blunders:** Recognizes three outcomes — Stockfish's best move (`Solved`), your actual game blunder (`crimson callout` with win-chance drop), or another legal move — with click-to-move, drag-and-drop, inline pawn promotion picker (`Q/R/B/N`), and live material balance indicator.
- **Visual learning tools:** Evaluation bar, progressive 2-stage hints (pulsing piece highlight → solution reveal), **3-mode post-move inspection** (`Compare arrows` with teal best vs. crimson blunder, clickable SAN engine variation chips `5.Nh4` `5…h5`…, and `Play blunder` showing the live eval drop), keyboard shortcuts (`←/→`, `H`, `R`, `F`), phase/opening/time-class filters, and `localStorage` accuracy & streak tracking.

Run locally:

```powershell
.\.venv\Scripts\python.exe -m chess_review --export-puzzles web\public\puzzles.json --limit 60
cd web
npm install
npm run dev
```

## Limits in detail

- The Azure deployment passed its first live end-to-end cloud run (`0` discrepancies); the daily `04:00 UTC` timer is currently collecting its 3 consecutive unattended runs.
- Linux Consumption (`Y1`) is supported by Microsoft until September 30, 2028; migrating to Flex Consumption (`FC1`) requires a Pay-As-You-Go subscription.
- Chess.com Published Data API archives can lag 12–24 hours behind live play.
- Chess.com and Lichess HTTP calls are strictly sequential to stay safely within API rate limits.
- Stockfish analysis is CPU-bound; large historical samples (such as the 500-game Page 4 sample) are best run locally with `--workers`, while daily cloud runs stay capped via `DAILY_LIMIT`.
- Bullet (`n = 25` in the 500-game sample) and Daily (`n = 10` overall) have small sample sizes and are explicitly marked as such rather than over-interpreted.

## Files

| Path | Contents |
|---|---|
| [`chess_review/`](../chess_review/) | Core Python package (`chesscom_client`, `parser`, `analyzer`, `lichess_client`, `publisher`, `puzzles`, `db`, `models`, `sync`, `cli`, `config`, `sql_loader`) |
| [`sql/`](../sql/) | Ordered T-SQL migrations (`schema/`), reconciliation/queue views (`views/`), and parameterized queries (`queries/`) |
| [`power-bi/`](../power-bi/) | `report.*` star-schema SQL views (`sql/`), DAX measures (`dax/`), slate theme (`theme.json`), PBIP report (`chess-review.pbip`), and Norwegian build guide (`Oppskrift.md`) |
| [`infra/`](../infra/) | Bicep templates (`main.bicep`, `budget.bicep`) and Managed Identity SQL grant script (`sql_grant_managed_identity.sql`) |
| [`azure_function/`](../azure_function/) | Azure Functions Python v2 timer trigger (`function_app.py`, `host.json`, `requirements.txt`) |
| [`web/`](../web/) | React 19 + strict TypeScript interactive mistake trainer (`src/`, `public/puzzles.json`, Vitest tests) |
| [`docs/`](../docs/) | Data model & star schema ([`data-model.md`](data-model.md)), Azure architecture & cost estimate ([`azure-architecture.md`](azure-architecture.md)), and Power BI + web screenshots (`images/`) |
| [`tests/`](../tests/) | `100` offline unit/PBIP/Bicep/puzzle/doc-sync tests plus opt-in LocalDB (`-m localdb`) and Stockfish (`-m stockfish`) integration suites |
| [`.github/workflows/`](../.github/workflows/) | GitHub Actions CI ([`ci.yml`](../.github/workflows/ci.yml): Python 3.12/3.13, Bicep, React/TypeScript) and static GitHub Pages deploy ([`pages.yml`](../.github/workflows/pages.yml)) |
| [`LICENSE`](../LICENSE) | MIT License |

The code was written with AI coding agents.
