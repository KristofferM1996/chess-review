SET NOCOUNT ON;

UPDATE dbo.lichess_uploads
SET
    last_attempt_at_utc = CAST(? AS DATETIME2(3)),
    last_error = CAST(? AS NVARCHAR(1000))
WHERE game_url = CAST(? AS NVARCHAR(300))
  AND upload_status = N'sending';
