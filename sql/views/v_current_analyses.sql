CREATE OR ALTER VIEW dbo.v_current_analyses AS
-- Leaves out analyses made before Chess.com changed the moves in the game.
SELECT a.*
FROM dbo.game_analyses AS a
INNER JOIN dbo.games AS g
    ON g.game_url = a.game_url
WHERE g.pgn_changed_at_utc IS NULL
   OR a.analyzed_at_utc >= g.pgn_changed_at_utc;
