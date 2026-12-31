SELECT
    archive_url,
    etag,
    last_fetched_at,
    last_http_status,
    last_seen_game_count
FROM dbo.archive_sync
WHERE player_username = ?
ORDER BY archive_year ASC, archive_month ASC;
