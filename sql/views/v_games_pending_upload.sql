CREATE OR ALTER VIEW dbo.v_games_pending_upload AS
SELECT
    g.game_url,
    g.player_username,
    g.player_color,
    g.end_time_utc,
    g.opening_name,
    g.eco_code,
    g.time_class,
    g.pgn,
    a.mistake_ply,
    a.mistake_move_number,
    a.mistake_san,
    a.mistake_uci,
    a.best_move_san,
    a.best_move_uci,
    a.best_line_san,
    a.best_line_uci,
    a.eval_before_cp,
    a.eval_after_cp,
    a.cp_loss,
    a.win_chance_drop,
    a.eval_before_text,
    a.eval_after_text,
    a.game_phase,
    a.clock_remaining_seconds,
    a.mistake_fen,
    a.comment_text,
    u.upload_status,
    u.lichess_study_id,
    COALESCE(u.attempt_count, 0) AS attempt_count
FROM dbo.games AS g
INNER JOIN dbo.v_current_analyses AS a
    ON a.game_url = g.game_url
LEFT JOIN dbo.lichess_uploads AS u
    ON u.game_url = g.game_url
WHERE g.outcome = N'loss'
  AND g.needs_review = 0
  AND a.analysis_status = N'mistake_found'
  AND (u.game_url IS NULL OR u.upload_status IN (N'sending', N'study_full'));
