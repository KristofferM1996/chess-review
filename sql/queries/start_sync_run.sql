SET NOCOUNT ON;

DECLARE @player NVARCHAR(100) = CAST(? AS NVARCHAR(100));
DECLARE @started DATETIME2(3) = CAST(? AS DATETIME2(3));
DECLARE @dry_run BIT = CAST(? AS BIT);

-- A run stopped by a timeout or a crash never gets to write its own result.
UPDATE dbo.sync_runs
SET
    status = N'failed',
    finished_at_utc = @started,
    error_message = N'The run stopped without finishing.'
WHERE player_username = @player
  AND status = N'running'
  AND started_at_utc < DATEADD(HOUR, -6, @started);

INSERT INTO dbo.sync_runs (player_username, started_at_utc, dry_run, status)
OUTPUT INSERTED.run_id
VALUES (@player, @started, @dry_run, N'running');
