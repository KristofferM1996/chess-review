# Set up and test Chess Review

[Back to the project](../README.md)

## Set up

Requirements: Python 3.12+, Microsoft SQL Server Express LocalDB on Windows (or Azure SQL), a local Stockfish binary (for `--analyze`), Power BI Desktop (to open `power-bi/chess-review.pbip`), and a private Lichess study + Personal Access Token with `study:read` and `study:write` (for `--publish`).

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your Chess.com username, SQL connection string, Stockfish path, Lichess study ID(s), and token. Never commit `.env` to Git.

Initialize the database (both `dbo.*` operational tables and `report.*` Power BI views) and sync twice. The second run should add nothing:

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
- `--analyze --outcome all` also analyzes wins and draws, and `--reanalyze` runs games again that have an older analysis
- `--publish --limit N` publishes analyzed mistakes to Lichess and reconciles studies
- `--game-url URL`, `--skip-sync`, `--archive YYYY-MM`, `--ignore-etag` control scope
- `--status`, `--show-review`, `--reconcile` inspect local DB state, flagged records, and differences from Lichess
- `--export-puzzles PATH --limit N` exports anonymized, `python-chess`-verified Stockfish mistake puzzles for `web/`

## Tests

```powershell
# Python: format, lint, types and tests
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m pytest

# Web: types, tests, build, and a run through the page in Chrome
cd web
npm ci
npm run typecheck
npm test
npm run build
npm run test:e2e
```

The Python tests run without internet, Stockfish, Azure or SQL Server, and use made-up players and games. The web tests also check all 60 positions. [GitHub Actions](../.github/workflows/ci.yml) runs everything on every push, also with a real SQL Server and Stockfish, and checks the Azure templates. The exact package versions are in [`constraints.txt`](../constraints.txt).

These tests use a real database and a real Stockfish, and are optional on your own PC. **Use a separate test database, because the tests empty it:**

```powershell
$env:LOCALDB_TEST_CONNECTION_STRING = "Server=(localdb)\MSSQLLocalDB;Database=ChessReview_Test;Trusted_Connection=yes;Encrypt=no"
.\.venv\Scripts\python.exe -m pytest -m localdb

$env:STOCKFISH_PATH = "tools\stockfish\stockfish\stockfish-windows-x86-64-universal.exe"
.\.venv\Scripts\python.exe -m pytest -m stockfish
```
