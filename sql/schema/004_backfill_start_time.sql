-- Games stored before migration 003 have the start time in the PGN headers.
UPDATE g
SET start_time_utc = TRY_CONVERT(
        DATETIME2(0),
        REPLACE(SUBSTRING(g.pgn, p.date_pos + 10, 10), N'.', N'-')
            + N'T' + SUBSTRING(g.pgn, p.time_pos + 10, 8),
        126
    )
FROM dbo.games AS g
CROSS APPLY (
    SELECT
        CHARINDEX(N'[UTCDate "', g.pgn) AS date_pos,
        CHARINDEX(N'[UTCTime "', g.pgn) AS time_pos
) AS p
WHERE g.start_time_utc IS NULL
  AND p.date_pos > 0
  AND p.time_pos > 0;
