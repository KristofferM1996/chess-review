SELECT TOP (1)
    started_at_utc,
    status,
    duration_seconds,
    max_gb_seconds,
    analyses_failed,
    pending_analysis,
    pending_upload,
    error_message
FROM dbo.v_sync_run_monitor
WHERE player_username = CAST(? AS NVARCHAR(100))
ORDER BY run_id DESC;
