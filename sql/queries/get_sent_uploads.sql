SELECT
    u.game_url,
    u.lichess_study_id,
    u.lichess_chapter_id,
    u.lichess_chapter_url,
    u.chapter_name,
    u.confirmed_at_utc
FROM dbo.lichess_uploads AS u
INNER JOIN dbo.games AS g
    ON g.game_url = u.game_url
WHERE g.player_username = CAST(? AS NVARCHAR(100))
  AND u.upload_status = N'sent'
ORDER BY u.confirmed_at_utc ASC, u.game_url ASC;
