CREATE OR ALTER VIEW report.v_fact_games AS
WITH base AS (
    SELECT
        g.game_url,
        g.player_username,
        g.start_time_utc,
        g.end_time_utc,
        CASE
            WHEN g.end_time_utc IS NOT NULL THEN
                CAST(
                    CAST(g.end_time_utc AS DATETIME2(0))
                        AT TIME ZONE 'UTC'
                        AT TIME ZONE 'Central European Standard Time'
                    AS DATETIME2(0)
                )
            ELSE NULL
        END AS end_time_oslo,
        g.rules,
        g.rated,
        g.needs_review,
        CAST(
            CASE
                WHEN g.rules = N'chess' AND g.rated = 1 AND g.needs_review = 0 THEN 1
                ELSE 0
            END
            AS BIT
        ) AS is_report_included,
        CAST(
            CASE
                WHEN g.rules = N'chess' AND g.rated = 1 AND g.needs_review = 0 THEN N'Included'
                WHEN g.needs_review = 1 AND (g.rated = 0 OR g.rated IS NULL) THEN N'Unrated and needs review'
                WHEN g.needs_review = 1 THEN N'Needs review'
                WHEN g.rules <> N'chess' OR g.rules IS NULL THEN N'Non-standard rules'
                WHEN g.rated = 0 OR g.rated IS NULL THEN N'Unrated'
                ELSE N'Other exclusion'
            END
            AS NVARCHAR(60)
        ) AS exclusion_reason,
        CAST(
            CASE LOWER(COALESCE(g.time_class, N''))
                WHEN N'rapid'  THEN 1
                WHEN N'blitz'  THEN 2
                WHEN N'bullet' THEN 3
                WHEN N'daily'  THEN 4
                ELSE NULL
            END
            AS TINYINT
        ) AS time_class_key,
        o.opening_key,
        g.eco_code,
        CAST(
            CASE g.player_color
                WHEN N'white' THEN N'White'
                WHEN N'black' THEN N'Black'
                ELSE N'Unclear'
            END
            AS NVARCHAR(10)
        ) AS player_color,
        CAST(
            CASE g.outcome
                WHEN N'win'  THEN N'Win'
                WHEN N'draw' THEN N'Draw'
                WHEN N'loss' THEN N'Loss'
                ELSE N'Unclear'
            END
            AS NVARCHAR(10)
        ) AS outcome,
        CAST(
            CASE g.outcome
                WHEN N'win'  THEN 1.0
                WHEN N'draw' THEN 0.5
                WHEN N'loss' THEN 0.0
                ELSE NULL
            END
            AS DECIMAL(3, 1)
        ) AS score_points,
        CAST(CASE WHEN g.outcome = N'win'  THEN 1 ELSE 0 END AS TINYINT) AS is_win,
        CAST(CASE WHEN g.outcome = N'draw' THEN 1 ELSE 0 END AS TINYINT) AS is_draw,
        CAST(CASE WHEN g.outcome = N'loss' THEN 1 ELSE 0 END AS TINYINT) AS is_loss,
        g.player_rating,
        g.opponent_rating,
        CASE
            WHEN g.player_rating IS NOT NULL AND g.opponent_rating IS NOT NULL
                THEN g.player_rating - g.opponent_rating
            ELSE NULL
        END AS rating_diff,
        CASE
            WHEN g.player_rating IS NOT NULL AND g.opponent_rating IS NOT NULL THEN
                CAST(
                    1.0 / (
                        1.0 + POWER(
                            CAST(10.0 AS FLOAT),
                            CAST(g.opponent_rating - g.player_rating AS FLOAT) / 400.0
                        )
                    )
                    AS FLOAT
                )
            ELSE NULL
        END AS expected_score_elo,
        g.ply_count,
        CAST(CASE WHEN a.game_url IS NOT NULL THEN 1 ELSE 0 END AS BIT) AS is_analyzed,
        a.analysis_status,
        CAST(
            CASE a.game_phase
                WHEN N'opening'    THEN N'Opening'
                WHEN N'middlegame' THEN N'Middlegame'
                WHEN N'endgame'    THEN N'Endgame'
                ELSE NULL
            END
            AS NVARCHAR(20)
        ) AS mistake_phase,
        a.cp_loss AS mistake_cp_loss,
        a.win_chance_drop AS mistake_win_chance_drop,
        a.clock_remaining_seconds AS mistake_clock_remaining_sec,
        a.clock_remaining_seconds / NULLIF(tc.initial_seconds, 0) AS mistake_clock_share
    FROM dbo.games AS g
    INNER JOIN dbo.v_opening_of_game AS o
        ON o.game_url = g.game_url
    CROSS APPLY (
        -- "180+2" gives 180 seconds. Daily games ("1/86400") have no start time on the clock.
        SELECT TRY_CAST(
            LEFT(g.time_control, CHARINDEX(N'+', g.time_control + N'+') - 1) AS INT
        ) AS initial_seconds
    ) AS tc
    -- Only the random sample. Games analyzed because they are new would skew the shares.
    LEFT JOIN (
        SELECT ca.*
        FROM dbo.v_current_analyses AS ca
        INNER JOIN dbo.analysis_sample AS s
            ON s.game_url = ca.game_url
    ) AS a
        ON a.game_url = g.game_url
),
session_games AS (
    SELECT
        b.*,
        -- Daily games run for days, so they are not part of a session.
        CAST(
            CASE
                WHEN b.is_report_included = 1
                 AND b.end_time_utc IS NOT NULL
                 AND COALESCE(b.time_class_key, 0) <> 4 THEN 1
                ELSE 0
            END
            AS BIT
        ) AS is_session_game
    FROM base AS b
),
session_edges AS (
    SELECT
        b.*,
        CASE
            WHEN b.is_session_game = 0 THEN NULL
            ELSE LAG(b.end_time_utc) OVER (
                PARTITION BY b.player_username, b.is_session_game
                ORDER BY b.end_time_utc ASC, b.game_url ASC
            )
        END AS prev_end_time_utc,
        CASE
            WHEN b.is_session_game = 0 THEN NULL
            ELSE LAG(b.outcome) OVER (
                PARTITION BY b.player_username, b.is_session_game
                ORDER BY b.end_time_utc ASC, b.game_url ASC
            )
        END AS raw_prev_outcome
    FROM session_games AS b
),
session_flags AS (
    SELECT
        e.*,
        CASE
            WHEN e.is_session_game = 0 THEN 0
            -- A new session starts after a pause of more than 30 minutes (1,800 s), from the
            -- end of one game to the start of the next. UTC keeps summer time out of it.
            WHEN e.prev_end_time_utc IS NULL
              OR DATEDIFF(
                    SECOND,
                    e.prev_end_time_utc,
                    COALESCE(e.start_time_utc, e.end_time_utc)
                 ) > 1800 THEN 1
            ELSE 0
        END AS is_new_session
    FROM session_edges AS e
),
session_ids AS (
    SELECT
        f.*,
        CASE
            WHEN f.is_session_game = 1 THEN
                SUM(f.is_new_session) OVER (
                    PARTITION BY f.is_session_game
                    ORDER BY f.player_username ASC, f.end_time_utc ASC, f.game_url ASC
                    ROWS UNBOUNDED PRECEDING
                )
            ELSE NULL
        END AS session_id
    FROM session_flags AS f
),
final_facts AS (
    SELECT
        s.*,
        CASE
            WHEN s.session_id IS NOT NULL THEN
                ROW_NUMBER() OVER (
                    PARTITION BY s.session_id
                    ORDER BY s.end_time_utc ASC, s.game_url ASC
                )
            ELSE NULL
        END AS game_in_session,
        CASE
            WHEN s.is_report_included = 1 AND s.time_class_key IS NOT NULL
             AND s.end_time_utc IS NOT NULL AND s.player_rating IS NOT NULL THEN
                ROW_NUMBER() OVER (
                    PARTITION BY
                        s.player_username,
                        s.is_report_included,
                        s.time_class_key,
                        CASE WHEN s.player_rating IS NULL THEN 0 ELSE 1 END
                    ORDER BY s.end_time_utc DESC, s.game_url DESC
                )
            ELSE NULL
        END AS recency_rank_in_time_class
    FROM session_ids AS s
)
SELECT
    ROW_NUMBER() OVER (ORDER BY COALESCE(end_time_utc, CAST('19000101' AS DATETIME2(0))) ASC, game_url ASC) AS game_key,
    CASE
        WHEN end_time_oslo IS NOT NULL THEN
            CAST(
                YEAR(end_time_oslo) * 10000
                + MONTH(end_time_oslo) * 100
                + DAY(end_time_oslo)
                AS INT
            )
        ELSE NULL
    END AS date_key,
    opening_key,
    time_class_key,
    is_report_included,
    exclusion_reason,
    rules,
    rated,
    needs_review,
    end_time_oslo,
    CAST(CASE WHEN end_time_oslo IS NOT NULL THEN DATEPART(HOUR, end_time_oslo) ELSE NULL END AS TINYINT) AS local_hour,
    CAST(
        CASE
            WHEN end_time_oslo IS NULL THEN NULL
            WHEN DATEPART(HOUR, end_time_oslo) BETWEEN 0  AND 5  THEN N'Night (00-05)'
            WHEN DATEPART(HOUR, end_time_oslo) BETWEEN 6  AND 11 THEN N'Morning (06-11)'
            WHEN DATEPART(HOUR, end_time_oslo) BETWEEN 12 AND 17 THEN N'Afternoon (12-17)'
            ELSE N'Evening (18-23)'
        END
        AS NVARCHAR(20)
    ) AS time_of_day_bucket,
    CAST(
        CASE
            WHEN end_time_oslo IS NULL THEN NULL
            WHEN DATEPART(HOUR, end_time_oslo) BETWEEN 0  AND 5  THEN 1
            WHEN DATEPART(HOUR, end_time_oslo) BETWEEN 6  AND 11 THEN 2
            WHEN DATEPART(HOUR, end_time_oslo) BETWEEN 12 AND 17 THEN 3
            ELSE 4
        END
        AS TINYINT
    ) AS time_of_day_sort,
    player_color,
    outcome,
    score_points,
    is_win,
    is_draw,
    is_loss,
    player_rating,
    opponent_rating,
    rating_diff,
    expected_score_elo,
    ply_count,
    CAST(session_id AS INT) AS session_id,
    CAST(game_in_session AS INT) AS game_in_session,
    CAST(
        CASE
            WHEN game_in_session IS NULL THEN NULL
            WHEN game_in_session = 1 THEN N'Game 1'
            WHEN game_in_session = 2 THEN N'Game 2'
            WHEN game_in_session = 3 THEN N'Game 3'
            WHEN game_in_session BETWEEN 4 AND 5 THEN N'Game 4-5'
            WHEN game_in_session BETWEEN 6 AND 10 THEN N'Game 6-10'
            ELSE N'Game 11+'
        END
        AS NVARCHAR(20)
    ) AS session_game_bucket,
    CAST(
        CASE
            WHEN game_in_session IS NULL THEN NULL
            WHEN game_in_session = 1 THEN 1
            WHEN game_in_session = 2 THEN 2
            WHEN game_in_session = 3 THEN 3
            WHEN game_in_session BETWEEN 4 AND 5 THEN 4
            WHEN game_in_session BETWEEN 6 AND 10 THEN 5
            ELSE 6
        END
        AS TINYINT
    ) AS session_game_bucket_sort,
    CAST(
        CASE
            WHEN session_id IS NULL THEN NULL
            WHEN is_new_session = 1 THEN N'First in session'
            WHEN raw_prev_outcome = N'Win'  THEN N'After Win'
            WHEN raw_prev_outcome = N'Draw' THEN N'After Draw'
            WHEN raw_prev_outcome = N'Loss' THEN N'After Loss'
            ELSE N'Other'
        END
        AS NVARCHAR(20)
    ) AS previous_outcome_in_session,
    CAST(
        CASE
            WHEN session_id IS NULL THEN NULL
            WHEN is_new_session = 1 THEN 1
            WHEN raw_prev_outcome = N'Win'  THEN 2
            WHEN raw_prev_outcome = N'Draw' THEN 3
            WHEN raw_prev_outcome = N'Loss' THEN 4
            ELSE 5
        END
        AS TINYINT
    ) AS previous_outcome_sort,
    CAST(CASE WHEN recency_rank_in_time_class = 1 THEN 1 ELSE 0 END AS BIT) AS is_latest_in_time_class,
    is_analyzed,
    analysis_status,
    mistake_phase,
    CAST(
        CASE mistake_phase
            WHEN N'Opening'    THEN 1
            WHEN N'Middlegame' THEN 2
            WHEN N'Endgame'    THEN 3
            ELSE 99
        END
        AS TINYINT
    ) AS mistake_phase_sort,
    mistake_cp_loss,
    mistake_win_chance_drop,
    mistake_clock_remaining_sec,
    CAST(
        CASE
            WHEN mistake_clock_remaining_sec IS NULL THEN N'No clock'
            WHEN mistake_clock_remaining_sec < 30    THEN N'< 30s (Time trouble)'
            WHEN mistake_clock_remaining_sec < 120   THEN N'30s–2m'
            WHEN mistake_clock_remaining_sec < 300   THEN N'2m–5m'
            ELSE N'5m+ (Plenty of time)'
        END
        AS NVARCHAR(30)
    ) AS mistake_clock_bucket,
    CAST(
        CASE
            WHEN mistake_clock_remaining_sec IS NULL THEN 99
            WHEN mistake_clock_remaining_sec < 30    THEN 1
            WHEN mistake_clock_remaining_sec < 120   THEN 2
            WHEN mistake_clock_remaining_sec < 300   THEN 3
            ELSE 4
        END
        AS TINYINT
    ) AS mistake_clock_bucket_sort,
    mistake_clock_share,
    CAST(
        CASE
            WHEN mistake_clock_share IS NULL THEN N'No clock'
            WHEN mistake_clock_share < 0.25  THEN N'Under 25%'
            WHEN mistake_clock_share < 0.50  THEN N'25–50%'
            WHEN mistake_clock_share < 0.75  THEN N'50–75%'
            WHEN mistake_clock_share < 0.90  THEN N'75–90%'
            ELSE N'90% or more'
        END
        AS NVARCHAR(20)
    ) AS mistake_clock_share_bucket,
    CAST(
        CASE
            WHEN mistake_clock_share IS NULL THEN 99
            WHEN mistake_clock_share < 0.25  THEN 1
            WHEN mistake_clock_share < 0.50  THEN 2
            WHEN mistake_clock_share < 0.75  THEN 3
            WHEN mistake_clock_share < 0.90  THEN 4
            ELSE 5
        END
        AS TINYINT
    ) AS mistake_clock_share_bucket_sort
FROM final_facts;
