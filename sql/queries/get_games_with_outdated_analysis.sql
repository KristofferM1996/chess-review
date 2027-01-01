-- Games analyzed with another engine, depth, limit or version than the current settings.
SELECT TOP (CAST(? AS INT))
    g.game_url,
    g.player_username,
    g.player_color,
    g.end_time_utc,
    g.opening_name,
    g.eco_code,
    g.time_class,
    g.ply_count,
    g.pgn
FROM dbo.games AS g
INNER JOIN dbo.game_analyses AS a
    ON a.game_url = g.game_url
WHERE g.player_username = CAST(? AS NVARCHAR(100))
  AND g.needs_review = 0
  AND g.rules = N'chess'
  AND g.game_url = COALESCE(CAST(? AS NVARCHAR(300)), g.game_url)
  AND g.outcome = COALESCE(CAST(? AS NVARCHAR(20)), g.outcome)
  AND (
        a.engine_name <> CAST(? AS NVARCHAR(100))
        OR a.analysis_depth <> CAST(? AS SMALLINT)
        OR a.blunder_threshold_cp <> CAST(? AS INT)
        OR a.analysis_version <> CAST(? AS SMALLINT)
      )
ORDER BY g.end_time_utc DESC, g.game_url ASC;
