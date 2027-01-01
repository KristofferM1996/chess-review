# The data model

[Back to the project](../README.md)

The database has two parts. `dbo.*` holds the games and the sync status. `report.*` holds the views Power BI reads. The rules for privacy, time zones, sessions and openings are written in SQL, in `sql/` and `power-bi/sql/`.

## The tables (`dbo.*`)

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
        nvarchar engine_name
        int analysis_depth
        int analysis_version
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

## The star schema for Power BI (`report.*`)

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

## What Power BI can see

Power BI only reads the `report.*` views, never `dbo.games`.

| Information | Stored in `dbo.games` | Visible in `report.*` and Power BI |
|---|---|---|
| Player & opponent usernames | Yes, to check the games | No |
| Chess.com game URLs & archive URLs | Yes, to avoid duplicates | No |
| Raw PGN move text & review notes | Yes, for Stockfish and Lichess | No |
| Ratings, Elo expectation, ECO family, Oslo timestamps, session buckets, Stockfish phase & clock | Yes | Yes |

## Rules for the numbers

| Rule | How | Why |
|---|---|---|
| **Which games count** | `is_report_included = 1` means standard chess, rated, and not set aside for review. That is 8,650 of 8,696 games. The other 46 are shown in `v_data_quality` | Aborted and unclear games would change the results |
| **Ratings are never mixed** | The rating measures use `HASONEVALUE(time_class)` | Rapid, blitz, bullet and daily have separate ratings |
| **Opponent strength counts** | `expected_score_elo = 1 / (1 + 10^(-(player_rating - opponent_rating)/400))`, and openings are compared with my average for the same colour: `Points = (difference - average difference for the colour) * Games` | An opening I play often matters more than one I rarely play. Chess.com gives the ratings **after** each game, so the gaps are slightly too small |
| **Uncertainty is shown** | Each difference has a 95% margin, calculated from how much the results vary. A bar is coloured only when the margin does not include zero | A difference can look large by chance when there are few games |
| **Summer time** | Hours are shown in Oslo time. A session ends after more than 30 minutes from the end of one game to the start of the next, calculated in UTC. Daily games are left out, since they last for days | Changing the clock does not split or join sessions |
| **Same scale** | All four charts on "When I play" use 38% to 62% | A difference of one point should not look large |
| **A fair sample** | 500 of 4,227 rated losses, drawn in proportion to each time control with `SHA2_256`, and saved in `dbo.analysis_sample`. Losses that are analysed later do not change the sample. The margin of error is ±4.1 points | The newest games would not represent all of them. Bullet has only 25 games, and is marked as small |
| **What a mistake is** | The first move that loses at least 200 centipawns **and** 15 points of winning chance, where `win_chance(cp) = 50 + 50 * (2 / (1 + exp(-0.00368208 * cp)) - 1)` | Moves in games that were already won or lost do not count |
