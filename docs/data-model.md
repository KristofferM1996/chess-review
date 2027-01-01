# Data Model, Star Schema & Analytical Contract

This project separates **operational storage (`dbo.*`)** from **analytics & Power BI reporting (`report.*`)** inside the same SQL Server / Azure SQL database. Every modeling, privacy, timezone, session, and classification rule lives in version-controlled T-SQL files (`sql/` and `power-bi/sql/`) rather than ad-hoc Power BI transforms.

---

## 1. Operational Schema (`dbo.*`)

```mermaid
erDiagram
    archive_sync {
        nvarchar archive_url PK
        nvarchar player_username
        int archive_year
        int archive_month
        nvarchar etag
        datetime2 last_fetched_at
        int last_http_status
        int last_seen_game_count
    }

    games {
        nvarchar game_url PK
        nvarchar archive_url FK
        nvarchar player_username
        nvarchar player_color
        nvarchar outcome
        int player_rating
        int opponent_rating
        nvarchar time_class
        bit rated
        bit needs_review
        datetime2 end_time_utc
    }

    game_analyses {
        nvarchar game_url PK,FK
        nvarchar analysis_status
        int mistake_ply
        int cp_loss
        float win_chance_drop
        nvarchar game_phase
        float clock_remaining_seconds
        nvarchar mistake_fen
    }

    lichess_studies {
        nvarchar study_id PK
        int chapter_count
        int max_chapters
        bit is_full
        datetime2 last_checked_at_utc
    }

    lichess_uploads {
        nvarchar game_url PK,FK
        nvarchar lichess_study_id FK
        nvarchar upload_status
        nvarchar lichess_chapter_id
        int attempt_count
        datetime2 confirmed_at_utc
    }

    sync_runs {
        int run_id PK
        datetime2 started_at_utc
        datetime2 finished_at_utc
        nvarchar status
        int games_fetched
        int games_inserted
        int games_analyzed
        int games_sent
        int discrepancy_count
    }

    archive_sync ||--o{ games : "atomic tx per archive"
    games ||--o| game_analyses : "Stockfish 19"
    games ||--o| lichess_uploads : "2-phase outbox"
    lichess_studies ||--o{ lichess_uploads : "max 64 chapters"
```

### Operational Guarantees
- **Atomicity:** `dbo.archive_sync` (`etag`, `last_fetched_at`, `last_seen_game_count`) and all `dbo.games` rows (keyed naturally by `game_url`) commit in a single SQL transaction. A failure rolls back both so the next run retries instead of skipping with `304 Not Modified`.
- **Two-phase outbox (`dbo.lichess_uploads`):** Writes `upload_status = 'sending'` *before* `POST /api/study/{id}/import-pgn` and `sent` after confirmation. If a response is dropped, `publisher.py` reads the study back (`GET /api/study/{id}.pgn`) and matches the embedded Chess.com URL before ever sending a second `POST`.
- **Reconciliation (`dbo.v_archive_reconciliation` & `dbo.sync_runs`):** Every run compares stored counts against expected archive counts and live Lichess study chapters, logging `discrepancy_count` and raising an error if non-zero.

---

## 2. Power BI Star Schema (`report.*`)

```mermaid
erDiagram
    v_dim_date {
        int date_key PK
        date calendar_date
        int calendar_year
        int year_month_sort
        nvarchar weekday_name
        int weekday_number
    }

    v_dim_opening {
        int opening_key PK
        nvarchar opening_family
        bit is_classified
        int sort_order
    }

    v_dim_time_class {
        int time_class_key PK
        nvarchar time_class
        int sort_order
    }

    v_fact_games {
        bigint game_key PK
        int date_key FK
        int opening_key FK
        int time_class_key FK
        bit is_report_included
        nvarchar player_color
        float score_points
        int player_rating
        float expected_score_elo
        int local_hour
        nvarchar time_of_day_bucket
        nvarchar session_game_bucket
        nvarchar previous_outcome_in_session
        bit is_analyzed
        nvarchar mistake_phase
        nvarchar mistake_clock_bucket
        float mistake_win_chance_drop
    }

    v_data_quality {
        nvarchar metric_group
        nvarchar metric_label
        int game_count
        float share_pct
    }

    v_dim_date ||--o{ v_fact_games : "date_key (1:*)"
    v_dim_opening ||--o{ v_fact_games : "opening_key (1:*)"
    v_dim_time_class ||--o{ v_fact_games : "time_class_key (1:*)"
```

---

## 3. Privacy Firewall (`dbo.*` → `report.*`)

Power BI connects **only** to `report.*` views — never directly to `dbo.games`.

| Field category | Stored in `dbo.games` | Exposed in `report.*` / Power BI |
|---|---|---|
| Player & opponent usernames | Yes (for parsing & validation) | **Stripped** |
| Chess.com game URLs & archive URLs | Yes (idempotency & reconciliation key) | **Stripped** |
| Raw PGN move text & review notes | Yes (Stockfish & Lichess export) | **Stripped** |
| Ratings, Elo expectation, ECO family, Oslo timestamps, session buckets, Stockfish phase & clock | Yes | **Exposed** |

---

## 4. Analytical Definitions & Guardrails

| Rule | Implementation | Why it matters |
|---|---|---|
| **Inclusion scope** | `is_report_included = 1` requires `rules = 'chess'`, `rated = 1`, `needs_review = 0` (`8,650` of `8,696`; `46` excluded rows surfaced transparently in `v_data_quality`). | Prevents aborted, unrated, or ambiguous games from distorting performance metrics while remaining 100% auditable. |
| **Non-blended ratings** | `Latest Rating`, `Peak Rating`, and `Avg Rating` guard with `HASONEVALUE(time_class)`. | Rapid, Blitz, Bullet, and Daily have completely separate Elo pools — averaging them together is meaningless. |
| **Elo expectation & Net Points** | `expected_score_elo = 1 / (1 + 10^(-(player_rating - opponent_rating)/400))`; `Net Points = (Actual - Elo) * Games`. | Controls for opponent strength and prevents tiny 50-game samples from ranking above 800-game leaks. Chess.com gives the ratings **after** each game, so the gaps are about 5% too small for the largest openings. The order of them stays the same. |
| **DST-safe Oslo sessions** | Timestamps convert to `Central European Standard Time` (`CET/CEST`) for hour-of-day charts, while `> 30 min` session breaks are calculated in **UTC**. | Spring/autumn clock transitions never split or merge play sessions artificially. |
| **Honest combo-chart scale** | All 4 `When I play` combo charts pin secondary `Score %` axes to a shared `38%–62%` band. | Prevents a 1 pp difference from looking like a dramatic cliff. |
| **Stratified Stockfish sample** | `sql/queries/get_games_pending_analysis_stratified.sql` hashes `game_url` with `SHA2_256` per time class to draw a reproducible `n = 500` proportional sample of `4,226` rated losses (`±4.1 pp` at 95% CI). | Eliminates recency bias and allows unbiased comparison across Rapid, Blitz, and Bullet (with `Bullet n = 25` explicitly marked small). |
| **Lichess winning-chances filter** | `win_chance(cp) = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)`; flags first move with `>= 200 cp` loss **and** `>= 15 pp` win-chance drop. | Ignores irrelevant centipawn noise inside already-won (`+9 → +6.5`) or already-lost (`-6 → -9`) positions. |
