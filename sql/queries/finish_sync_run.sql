UPDATE dbo.sync_runs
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
    error_message = CAST(? AS NVARCHAR(1000))
WHERE run_id = CAST(? AS INT);
