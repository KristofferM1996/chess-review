CREATE OR ALTER VIEW dbo.v_sample_candidates AS
-- Rated losses that are not in the sample yet. Taking them in the order of sample_position,
-- url_hash gives a random sample with the same share of each time class as all losses.
-- The hash of the URL makes the order random, but the same every time.
SELECT
    c.game_url,
    c.player_username,
    (CAST(c.stratum_rn AS FLOAT) - 0.5) / c.stratum_count AS sample_position,
    c.url_hash
FROM (
    SELECT
        g.game_url,
        g.player_username,
        h.url_hash,
        COUNT(*) OVER (
            PARTITION BY g.player_username, COALESCE(g.time_class, N'unknown')
        ) AS stratum_count,
        ROW_NUMBER() OVER (
            PARTITION BY g.player_username, COALESCE(g.time_class, N'unknown')
            ORDER BY h.url_hash, g.game_url
        ) AS stratum_rn
    FROM dbo.games AS g
    CROSS APPLY (
        SELECT HASHBYTES('SHA2_256', CAST(g.game_url AS NVARCHAR(300))) AS url_hash
    ) AS h
    WHERE g.outcome = N'loss'
      AND g.rules = N'chess'
      AND g.rated = 1
      AND g.needs_review = 0
      AND NOT EXISTS (SELECT 1 FROM dbo.analysis_sample AS s WHERE s.game_url = g.game_url)
) AS c;
