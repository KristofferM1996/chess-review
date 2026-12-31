SET NOCOUNT ON;

MERGE dbo.archive_sync WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(300)) AS archive_url,
        CAST(? AS NVARCHAR(100)) AS player_username,
        CAST(? AS SMALLINT)      AS archive_year,
        CAST(? AS TINYINT)       AS archive_month,
        CAST(? AS NVARCHAR(255)) AS etag,
        CAST(? AS DATETIME2(3))  AS last_fetched_at,
        CAST(? AS SMALLINT)      AS last_http_status,
        CAST(? AS INT)           AS last_seen_game_count
) AS source
    ON target.archive_url = source.archive_url
WHEN MATCHED THEN
    UPDATE SET
        player_username = source.player_username,
        archive_year = source.archive_year,
        archive_month = source.archive_month,
        etag = source.etag,
        last_fetched_at = source.last_fetched_at,
        last_http_status = source.last_http_status,
        last_seen_game_count = source.last_seen_game_count
WHEN NOT MATCHED THEN
    INSERT (
        archive_url,
        player_username,
        archive_year,
        archive_month,
        etag,
        last_fetched_at,
        last_http_status,
        last_seen_game_count
    )
    VALUES (
        source.archive_url,
        source.player_username,
        source.archive_year,
        source.archive_month,
        source.etag,
        source.last_fetched_at,
        source.last_http_status,
        source.last_seen_game_count
    );
