CREATE OR ALTER VIEW dbo.v_games_pending_analysis AS
SELECT
    g.game_url,
    g.player_username,
    g.player_color,
    g.outcome,
    g.end_time_utc,
    g.opening_name,
    g.eco_code,
    g.time_class,
    g.ply_count,
    g.pgn
FROM dbo.games AS g
LEFT JOIN dbo.v_current_analyses AS a
    ON a.game_url = g.game_url
WHERE g.outcome IN (N'loss', N'draw', N'win')
  AND g.needs_review = 0
  AND g.rules = N'chess'
  AND a.game_url IS NULL;
