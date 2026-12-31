WITH eligible AS (
    SELECT
        p.game_url,
        p.player_username,
        p.player_color,
        p.end_time_utc,
        p.opening_name,
        p.eco_code,
        p.time_class,
        p.ply_count,
        p.pgn,
        COUNT(*) OVER (PARTITION BY COALESCE(p.time_class, N'unknown')) AS stratum_count,
        ROW_NUMBER() OVER (
            PARTITION BY COALESCE(p.time_class, N'unknown')
            ORDER BY
                HASHBYTES('SHA2_256', CAST(p.game_url AS NVARCHAR(300))) ASC,
                p.game_url ASC
        ) AS stratum_rn
    FROM dbo.v_games_pending_analysis AS p
    INNER JOIN dbo.games AS g
        ON g.game_url = p.game_url
    WHERE p.player_username = CAST(? AS NVARCHAR(100))
      AND g.rules = N'chess'
      AND g.rated = 1
      AND g.needs_review = 0
)
SELECT TOP (CAST(? AS INT))
    game_url,
    player_username,
    player_color,
    end_time_utc,
    opening_name,
    eco_code,
    time_class,
    ply_count,
    pgn
FROM eligible
ORDER BY
    (CAST(stratum_rn AS FLOAT) - 0.5) / CAST(stratum_count AS FLOAT) ASC,
    HASHBYTES('SHA2_256', CAST(game_url AS NVARCHAR(300))) ASC,
    game_url ASC;
