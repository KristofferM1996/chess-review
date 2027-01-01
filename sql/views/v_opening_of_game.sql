CREATE OR ALTER VIEW dbo.v_opening_of_game AS
SELECT
    g.game_url,
    COALESCE(r.opening_key, CAST(99 AS SMALLINT)) AS opening_key,
    COALESCE(r.opening_family, N'Other / Unclassified') AS opening_family
FROM dbo.games AS g
-- Names from PGN headers can have "Queen's Gambit" where the URLs have "Queens Gambit".
CROSS APPLY (
    SELECT REPLACE(REPLACE(g.opening_name, N'''', N''), N'-', N' ') AS clean_name
) AS n
OUTER APPLY (
    SELECT TOP (1) o.opening_key, o.opening_family
    FROM dbo.v_opening_families AS o
    WHERE n.clean_name LIKE o.name_pattern
    ORDER BY o.opening_key
) AS r;
