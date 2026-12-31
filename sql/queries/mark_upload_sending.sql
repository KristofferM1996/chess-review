SET NOCOUNT ON;

MERGE dbo.lichess_uploads WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(300)) AS game_url,
        CAST(? AS NVARCHAR(16))  AS lichess_study_id,
        CAST(? AS NVARCHAR(120)) AS chapter_name,
        CAST(? AS DATETIME2(3))  AS attempt_at_utc
) AS source
    ON target.game_url = source.game_url
WHEN MATCHED THEN
    UPDATE SET
        upload_status = N'sending',
        lichess_study_id = source.lichess_study_id,
        chapter_name = source.chapter_name,
        attempt_count = target.attempt_count + 1,
        first_attempt_at_utc = COALESCE(target.first_attempt_at_utc, source.attempt_at_utc),
        last_attempt_at_utc = source.attempt_at_utc,
        last_error = NULL
WHEN NOT MATCHED THEN
    INSERT (
        game_url,
        upload_status,
        lichess_study_id,
        chapter_name,
        attempt_count,
        first_attempt_at_utc,
        last_attempt_at_utc
    )
    VALUES (
        source.game_url,
        N'sending',
        source.lichess_study_id,
        source.chapter_name,
        1,
        source.attempt_at_utc,
        source.attempt_at_utc
    );
