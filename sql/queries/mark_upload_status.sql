SET NOCOUNT ON;

MERGE dbo.lichess_uploads WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(300))  AS game_url,
        CAST(? AS NVARCHAR(30))   AS upload_status,
        CAST(? AS NVARCHAR(16))   AS lichess_study_id,
        CAST(? AS NVARCHAR(120))  AS chapter_name,
        CAST(? AS DATETIME2(3))   AS attempt_at_utc,
        CAST(? AS NVARCHAR(1000)) AS last_error
) AS source
    ON target.game_url = source.game_url
WHEN MATCHED THEN
    UPDATE SET
        upload_status = source.upload_status,
        lichess_study_id = COALESCE(source.lichess_study_id, target.lichess_study_id),
        chapter_name = COALESCE(source.chapter_name, target.chapter_name),
        last_attempt_at_utc = source.attempt_at_utc,
        last_error = source.last_error
WHEN NOT MATCHED THEN
    INSERT (
        game_url,
        upload_status,
        lichess_study_id,
        chapter_name,
        attempt_count,
        first_attempt_at_utc,
        last_attempt_at_utc,
        last_error
    )
    VALUES (
        source.game_url,
        source.upload_status,
        source.lichess_study_id,
        source.chapter_name,
        0,
        source.attempt_at_utc,
        source.attempt_at_utc,
        source.last_error
    );
