SELECT
    COUNT(*) AS total_games,
    COALESCE(SUM(CASE WHEN g.outcome = N'loss' THEN 1 ELSE 0 END), 0) AS total_losses,
    COALESCE(SUM(CASE WHEN g.needs_review = 1 THEN 1 ELSE 0 END), 0) AS games_needs_review,
    COALESCE(SUM(CASE WHEN a.game_url IS NOT NULL THEN 1 ELSE 0 END), 0) AS analyzed_games,
    COALESCE(SUM(CASE WHEN a.analysis_status = N'mistake_found' THEN 1 ELSE 0 END), 0) AS mistakes_found,
    COALESCE(SUM(CASE WHEN a.analysis_status = N'no_major_mistake' THEN 1 ELSE 0 END), 0) AS no_major_mistake,
    (SELECT COUNT(*) FROM dbo.v_games_pending_analysis AS p WHERE p.player_username = CAST(? AS NVARCHAR(100)) AND p.outcome = N'loss') AS pending_analysis,
    COALESCE(SUM(CASE WHEN u.upload_status = N'sent' THEN 1 ELSE 0 END), 0) AS uploads_sent,
    COALESCE(SUM(CASE WHEN u.upload_status = N'sending' THEN 1 ELSE 0 END), 0) AS uploads_sending,
    COALESCE(SUM(CASE WHEN u.upload_status = N'study_full' THEN 1 ELSE 0 END), 0) AS uploads_study_full,
    COALESCE(SUM(CASE WHEN u.upload_status = N'needs_review' THEN 1 ELSE 0 END), 0) AS uploads_needs_review,
    (SELECT COUNT(*) FROM dbo.v_games_pending_upload AS p WHERE p.player_username = CAST(? AS NVARCHAR(100))) AS pending_upload,
    COALESCE(SUM(CASE WHEN a.analysis_status = N'needs_review' THEN 1 ELSE 0 END), 0) AS analyses_needs_review
FROM dbo.games AS g
LEFT JOIN dbo.v_current_analyses AS a
    ON a.game_url = g.game_url
LEFT JOIN dbo.lichess_uploads AS u
    ON u.game_url = g.game_url
WHERE g.player_username = CAST(? AS NVARCHAR(100));
