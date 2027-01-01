-- Add random losses until the sample has the wanted size. Games already in it stay.
WITH args AS (
    SELECT
        CAST(? AS NVARCHAR(100)) AS player_username,
        CAST(? AS INT) AS sample_size,
        CAST(? AS DATETIME2(3)) AS selected_at_utc
)
INSERT INTO dbo.analysis_sample (game_url, sample_rank, selected_at_utc)
SELECT c.game_url, c.sample_rank, c.selected_at_utc
FROM (
    SELECT
        v.game_url,
        args.sample_size,
        args.selected_at_utc,
        (
            SELECT COUNT(*)
            FROM dbo.analysis_sample AS s
            INNER JOIN dbo.games AS g ON g.game_url = s.game_url
            WHERE g.player_username = args.player_username
        ) + ROW_NUMBER() OVER (ORDER BY v.sample_position, v.url_hash, v.game_url) AS sample_rank
    FROM dbo.v_sample_candidates AS v
    INNER JOIN args ON args.player_username = v.player_username
) AS c
WHERE c.sample_rank <= c.sample_size;
