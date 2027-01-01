CREATE OR ALTER VIEW dbo.v_sync_run_monitor AS
SELECT
    r.run_id,
    r.player_username,
    r.started_at_utc,
    r.status,
    DATEDIFF(SECOND, r.started_at_utc, r.finished_at_utc) AS duration_seconds,
    -- Azure bills memory times seconds, and a Consumption app can use at most 1.5 GB.
    -- This is the most a run can have used of the 400,000 free GB-seconds a month.
    1.5 * DATEDIFF(SECOND, r.started_at_utc, r.finished_at_utc) AS max_gb_seconds,
    r.games_inserted,
    r.games_analyzed,
    r.analyses_failed,
    r.games_sent,
    r.pending_analysis,
    r.pending_upload,
    r.discrepancy_count,
    r.error_message
FROM dbo.sync_runs AS r;
