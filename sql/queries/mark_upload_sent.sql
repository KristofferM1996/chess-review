SET NOCOUNT ON;

MERGE dbo.lichess_uploads WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(300)) AS game_url,
        CAST(? AS NVARCHAR(16))  AS lichess_study_id,
        CAST(? AS NVARCHAR(16))  AS lichess_chapter_id,
        CAST(? AS NVARCHAR(300)) AS lichess_chapter_url,
        CAST(? AS NVARCHAR(120)) AS chapter_name,
        CAST(? AS DATETIME2(3))  AS confirmed_at_utc
) AS source
    ON target.game_url = source.game_url
WHEN MATCHED THEN
    UPDATE SET
        upload_status = N'sent',
        lichess_study_id = source.lichess_study_id,
        lichess_chapter_id = source.lichess_chapter_id,
        lichess_chapter_url = source.lichess_chapter_url,
        chapter_name = COALESCE(source.chapter_name, target.chapter_name),
        confirmed_at_utc = source.confirmed_at_utc,
        last_error = NULL
WHEN NOT MATCHED THEN
    INSERT (
        game_url,
        upload_status,
        lichess_study_id,
        lichess_chapter_id,
        lichess_chapter_url,
        chapter_name,
        attempt_count,
        first_attempt_at_utc,
        last_attempt_at_utc,
        confirmed_at_utc
    )
    VALUES (
        source.game_url,
        N'sent',
        source.lichess_study_id,
        source.lichess_chapter_id,
        source.lichess_chapter_url,
        source.chapter_name,
        1,
        source.confirmed_at_utc,
        source.confirmed_at_utc,
        source.confirmed_at_utc
    );
