SET NOCOUNT ON;

MERGE dbo.lichess_studies WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(16))  AS study_id,
        CAST(? AS NVARCHAR(200)) AS study_name,
        CAST(? AS INT)           AS chapter_count,
        CAST(? AS INT)           AS max_chapters,
        CAST(? AS BIT)           AS is_full,
        CAST(? AS DATETIME2(3))  AS last_checked_at_utc
) AS source
    ON target.study_id = source.study_id
WHEN MATCHED THEN
    UPDATE SET
        study_name = COALESCE(source.study_name, target.study_name),
        chapter_count = source.chapter_count,
        max_chapters = source.max_chapters,
        is_full = source.is_full,
        last_checked_at_utc = source.last_checked_at_utc
WHEN NOT MATCHED THEN
    INSERT (
        study_id,
        study_name,
        chapter_count,
        max_chapters,
        is_full,
        last_checked_at_utc
    )
    VALUES (
        source.study_id,
        source.study_name,
        source.chapter_count,
        source.max_chapters,
        source.is_full,
        source.last_checked_at_utc
    );
