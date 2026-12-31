SELECT TOP (CAST(? AS INT))
    game_url,
    player_username,
    player_color,
    end_time_utc,
    opening_name,
    eco_code,
    time_class,
    pgn,
    mistake_ply,
    mistake_move_number,
    mistake_san,
    mistake_uci,
    best_move_san,
    best_move_uci,
    best_line_san,
    best_line_uci,
    eval_before_cp,
    eval_after_cp,
    cp_loss,
    win_chance_drop,
    eval_before_text,
    eval_after_text,
    game_phase,
    clock_remaining_seconds,
    mistake_fen,
    comment_text,
    upload_status,
    lichess_study_id,
    attempt_count
FROM dbo.v_games_pending_upload
WHERE player_username = CAST(? AS NVARCHAR(100))
  AND (CAST(? AS NVARCHAR(300)) IS NULL OR game_url = CAST(? AS NVARCHAR(300)))
ORDER BY
    CASE WHEN upload_status = N'sending' THEN 0 ELSE 1 END ASC,
    end_time_utc DESC,
    game_url ASC;
