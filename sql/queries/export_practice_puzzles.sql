SELECT
    g.game_url,
    g.player_color,
    g.time_class,
    o.opening_family,
    a.game_phase,
    a.mistake_ply,
    a.mistake_move_number,
    a.mistake_san,
    a.mistake_uci,
    a.best_move_san,
    a.best_move_uci,
    a.best_line_san,
    a.best_line_uci,
    a.eval_before_text,
    a.eval_after_text,
    a.cp_loss,
    a.win_chance_drop,
    a.clock_remaining_seconds,
    a.mistake_fen,
    g.pgn
FROM dbo.v_current_analyses AS a
INNER JOIN dbo.games AS g
    ON g.game_url = a.game_url
INNER JOIN dbo.v_opening_of_game AS o
    ON o.game_url = g.game_url
WHERE g.player_username = ?
  AND g.rules = N'chess'
  AND g.rated = 1
  AND g.outcome = N'loss'
  AND g.needs_review = 0
  AND a.analysis_status = N'mistake_found'
  AND a.mistake_fen IS NOT NULL
  AND a.best_move_uci IS NOT NULL
  AND a.mistake_uci IS NOT NULL
ORDER BY HASHBYTES('SHA2_256', g.game_url) ASC;
