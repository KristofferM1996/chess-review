-- The part of the sample that is not analyzed yet. Before the sample is stored (--dry-run)
-- it also shows the games that would be added to reach the wanted size.
WITH args AS (
    SELECT CAST(? AS NVARCHAR(100)) AS player_username, CAST(? AS INT) AS sample_size
),
stored AS (
    SELECT s.game_url, s.sample_rank
    FROM dbo.analysis_sample AS s
    INNER JOIN dbo.games AS g ON g.game_url = s.game_url
    INNER JOIN args ON args.player_username = g.player_username
),
planned AS (
    SELECT game_url, sample_rank FROM stored
    UNION ALL
    SELECT c.game_url, c.sample_rank
    FROM (
        SELECT
            v.game_url,
            (SELECT COUNT(*) FROM stored)
                + ROW_NUMBER() OVER (ORDER BY v.sample_position, v.url_hash, v.game_url)
                AS sample_rank
        FROM dbo.v_sample_candidates AS v
        INNER JOIN args ON args.player_username = v.player_username
    ) AS c
    WHERE c.sample_rank <= (SELECT sample_size FROM args)
)
SELECT
    p.game_url,
    p.player_username,
    p.player_color,
    p.end_time_utc,
    p.opening_name,
    p.eco_code,
    p.time_class,
    p.ply_count,
    p.pgn
FROM planned
INNER JOIN dbo.v_games_pending_analysis AS p
    ON p.game_url = planned.game_url
ORDER BY planned.sample_rank;
