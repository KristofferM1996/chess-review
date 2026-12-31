CREATE OR ALTER VIEW report.v_dim_time_class AS
SELECT
    v.time_class_key,
    v.time_class,
    v.time_class_raw,
    v.sort_order
FROM (
    VALUES
        (CAST(1 AS TINYINT), N'Rapid',  N'rapid',  CAST(1 AS TINYINT)),
        (CAST(2 AS TINYINT), N'Blitz',  N'blitz',  CAST(2 AS TINYINT)),
        (CAST(3 AS TINYINT), N'Bullet', N'bullet', CAST(3 AS TINYINT)),
        (CAST(4 AS TINYINT), N'Daily',  N'daily',  CAST(4 AS TINYINT))
) AS v (time_class_key, time_class, time_class_raw, sort_order);
