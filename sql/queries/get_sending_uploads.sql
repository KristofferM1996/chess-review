SELECT
    u.game_url,
    u.lichess_study_id,
    u.attempt_count,
    u.last_attempt_at_utc,
    u.last_error
FROM dbo.lichess_uploads AS u
INNER JOIN dbo.games AS g
    ON g.game_url = u.game_url
WHERE g.player_username = CAST(? AS NVARCHAR(100))
  AND u.upload_status = N'sending'
ORDER BY u.last_attempt_at_utc ASC, u.game_url ASC;
