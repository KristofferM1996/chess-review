INSERT INTO dbo.sync_runs (
    player_username,
    started_at_utc,
    dry_run,
    status
)
OUTPUT INSERTED.run_id
VALUES (
    CAST(? AS NVARCHAR(100)),
    CAST(? AS DATETIME2(3)),
    CAST(? AS BIT),
    N'running'
);
