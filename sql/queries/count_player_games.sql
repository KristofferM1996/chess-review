SELECT
    COUNT(*) AS total_games,
    COALESCE(SUM(CASE WHEN outcome = N'loss' THEN 1 ELSE 0 END), 0) AS loss_games,
    COALESCE(SUM(CASE WHEN needs_review = 1 THEN 1 ELSE 0 END), 0) AS needs_review_games
FROM dbo.games
WHERE player_username = ?;
