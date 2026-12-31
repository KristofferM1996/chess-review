CREATE OR ALTER VIEW dbo.v_lichess_upload_summary AS
SELECT
    g.player_username,
    COALESCE(SUM(CASE WHEN u.upload_status = N'sent' THEN 1 ELSE 0 END), 0) AS sent_count,
    COALESCE(SUM(CASE WHEN u.upload_status = N'sending' THEN 1 ELSE 0 END), 0) AS sending_count,
    COALESCE(SUM(CASE WHEN u.upload_status = N'study_full' THEN 1 ELSE 0 END), 0) AS study_full_count,
    COALESCE(SUM(CASE WHEN u.upload_status = N'needs_review' THEN 1 ELSE 0 END), 0) AS needs_review_count
FROM dbo.games AS g
INNER JOIN dbo.lichess_uploads AS u
    ON u.game_url = g.game_url
GROUP BY g.player_username;
