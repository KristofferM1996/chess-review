CREATE OR ALTER VIEW dbo.v_archive_reconciliation AS
SELECT
    a.player_username,
    a.archive_url,
    a.archive_year,
    a.archive_month,
    a.last_fetched_at,
    a.last_http_status,
    a.last_seen_game_count AS expected_game_count,
    COUNT(g.game_url) AS stored_game_count,
    COALESCE(SUM(CASE WHEN g.needs_review = 1 THEN 1 ELSE 0 END), 0) AS needs_review_count,
    COUNT(g.game_url) - a.last_seen_game_count AS count_diff
FROM dbo.archive_sync AS a
LEFT JOIN dbo.games AS g
    ON g.archive_url = a.archive_url
GROUP BY
    a.player_username,
    a.archive_url,
    a.archive_year,
    a.archive_month,
    a.last_fetched_at,
    a.last_http_status,
    a.last_seen_game_count;
