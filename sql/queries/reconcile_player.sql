SELECT
    archive_url,
    archive_year,
    archive_month,
    expected_game_count,
    stored_game_count,
    needs_review_count,
    count_diff
FROM dbo.v_archive_reconciliation
WHERE player_username = ?
ORDER BY archive_year ASC, archive_month ASC;
