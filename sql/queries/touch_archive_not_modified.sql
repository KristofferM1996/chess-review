UPDATE dbo.archive_sync
SET
    etag = COALESCE(CAST(? AS NVARCHAR(255)), etag),
    last_fetched_at = CAST(? AS DATETIME2(3)),
    last_http_status = 304
WHERE archive_url = CAST(? AS NVARCHAR(300));
