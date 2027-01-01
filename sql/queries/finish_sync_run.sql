UPDATE r
SET
    finished_at_utc = CAST(? AS DATETIME2(3)),
    status = CAST(? AS NVARCHAR(20)),
    archives_checked = CAST(? AS INT),
    archives_not_modified = CAST(? AS INT),
    games_fetched = CAST(? AS INT),
    games_inserted = CAST(? AS INT),
    games_updated = CAST(? AS INT),
    games_analyzed = CAST(? AS INT),
    games_sent = CAST(? AS INT),
    games_needs_review = CAST(? AS INT),
    discrepancy_count = CAST(? AS INT),
    error_message = CAST(? AS NVARCHAR(1000)),
    analyses_failed = (
        SELECT COUNT(*)
        FROM dbo.game_analyses AS a
        INNER JOIN dbo.games AS g ON g.game_url = a.game_url
        WHERE g.player_username = r.player_username
          AND a.analysis_status = N'needs_review'
          AND a.analyzed_at_utc >= r.started_at_utc
    ),
    pending_analysis = (
        SELECT COUNT(*)
        FROM dbo.v_games_pending_analysis AS p
        WHERE p.player_username = r.player_username AND p.outcome = N'loss'
    ),
    pending_upload = (
        SELECT COUNT(*)
        FROM dbo.v_games_pending_upload AS p
        WHERE p.player_username = r.player_username
    )
FROM dbo.sync_runs AS r
WHERE r.run_id = CAST(? AS INT);
