SELECT
    g.game_url,
    g.player_color,
    g.time_class,
    CASE
        WHEN g.opening_name LIKE N'%London System%' THEN N'London System'
        WHEN g.opening_name LIKE N'Giuoco Piano%' OR g.opening_name LIKE N'Italian Game%' THEN N'Italian Game'
        WHEN g.opening_name LIKE N'Queens Pawn%Zukertort%' THEN N'Queen''s Pawn (Zukertort)'
        WHEN g.opening_name LIKE N'Queens Pawn%' THEN N'Queen''s Pawn (Other)'
        WHEN g.opening_name LIKE N'Kings Pawn%' THEN N'King''s Pawn (Misc)'
        WHEN g.opening_name LIKE N'Indian Game%' THEN N'Indian Game'
        WHEN g.opening_name LIKE N'Englund Gambit%' THEN N'Englund Gambit'
        WHEN g.opening_name LIKE N'Ruy Lopez%' THEN N'Ruy Lopez'
        WHEN g.opening_name LIKE N'Scotch Game%' THEN N'Scotch Game'
        WHEN g.opening_name LIKE N'Slav Defense%' THEN N'Slav Defense'
        WHEN g.opening_name LIKE N'Three Knights%' THEN N'Three Knights Opening'
        WHEN g.opening_name LIKE N'Bishops Opening%' THEN N'Bishop''s Opening'
        WHEN g.opening_name LIKE N'Modern Defense%' THEN N'Modern Defense'
        WHEN g.opening_name LIKE N'Reti Opening%' THEN N'Reti Opening'
        WHEN g.opening_name LIKE N'Vienna Game%' THEN N'Vienna Game'
        WHEN g.opening_name LIKE N'Nimzowitsch Defense%' THEN N'Nimzowitsch Defense'
        WHEN g.opening_name LIKE N'Van t Kruijs%' THEN N'Van ''t Kruijs Opening'
        WHEN g.opening_name LIKE N'French Defense%' THEN N'French Defense'
        WHEN g.opening_name LIKE N'Queens Gambit%' THEN N'Queen''s Gambit'
        WHEN g.opening_name LIKE N'English Opening%' THEN N'English Opening'
        WHEN g.opening_name LIKE N'Scandinavian Defense%' THEN N'Scandinavian Defense'
        WHEN g.opening_name LIKE N'Colle System%' THEN N'Colle System'
        WHEN g.opening_name LIKE N'Kings Gambit%' THEN N'King''s Gambit'
        WHEN g.opening_name LIKE N'Center Game%' THEN N'Center Game'
        WHEN g.opening_name LIKE N'Ponziani Opening%' THEN N'Ponziani Opening'
        WHEN g.opening_name LIKE N'Nimzowitsch Larsen%' THEN N'Nimzowitsch-Larsen Attack'
        WHEN g.opening_name LIKE N'Philidor Defense%' THEN N'Philidor Defense'
        WHEN g.opening_name LIKE N'Sicilian Defense%' THEN N'Sicilian Defense'
        ELSE N'Other / Unclassified'
    END AS opening_family,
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
FROM dbo.game_analyses AS a
INNER JOIN dbo.games AS g
    ON g.game_url = a.game_url
WHERE g.player_username = ?
  AND g.rules = N'chess'
  AND g.rated = 1
  AND g.needs_review = 0
  AND a.analysis_status = N'mistake_found'
  AND a.mistake_fen IS NOT NULL
  AND a.best_move_uci IS NOT NULL
  AND a.mistake_uci IS NOT NULL
ORDER BY HASHBYTES('SHA2_256', g.game_url) ASC;
