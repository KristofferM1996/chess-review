SELECT
    study_id,
    study_name,
    chapter_count,
    max_chapters,
    is_full,
    last_checked_at_utc
FROM dbo.lichess_studies
ORDER BY study_id ASC;
