SELECT
    review_reason,
    COUNT(*) AS game_count
FROM dbo.v_games_needing_review
WHERE player_username = ?
GROUP BY review_reason
ORDER BY COUNT(*) DESC, review_reason ASC;
