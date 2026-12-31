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
FROM dbo.v_games_pending_analysis
WHERE player_username = CAST(? AS NVARCHAR(100))
  AND (CAST(? AS NVARCHAR(300)) IS NULL OR game_url = CAST(? AS NVARCHAR(300)))
ORDER BY end_time_utc DESC, game_url ASC;
