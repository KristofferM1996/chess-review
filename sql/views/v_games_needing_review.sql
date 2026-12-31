CREATE OR ALTER VIEW dbo.v_games_needing_review AS
SELECT
    g.player_username,
    g.game_url,
    a.archive_year,
    a.archive_month,
    g.end_time_utc,
    g.rules,
    g.time_class,
    g.outcome,
    g.ply_count,
    g.review_reason,
    g.first_fetched_at
FROM dbo.games AS g
INNER JOIN dbo.archive_sync AS a
    ON a.archive_url = g.archive_url
WHERE g.needs_review = 1;
