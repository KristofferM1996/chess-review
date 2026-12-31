SELECT
    game_url,
    archive_year,
    archive_month,
    outcome,
    rules,
    time_class,
    ply_count,
    review_reason
FROM dbo.v_games_needing_review
WHERE player_username = ?
ORDER BY archive_year DESC, archive_month DESC, end_time_utc DESC, game_url ASC;
