CREATE OR ALTER VIEW report.v_dim_opening AS
SELECT
    r.opening_key,
    r.opening_family,
    CAST(1 AS BIT) AS is_classified,
    CAST(
        N'opening_name like ' + STRING_AGG(N'"' + r.name_pattern + N'"', N' or ')
        AS NVARCHAR(200)
    ) AS family_rule,
    r.opening_key AS sort_order
FROM dbo.v_opening_families AS r
GROUP BY r.opening_key, r.opening_family

UNION ALL

SELECT
    CAST(99 AS SMALLINT),
    N'Other / Unclassified',
    CAST(0 AS BIT),
    N'Fallback for rare or undefined opening names',
    CAST(99 AS SMALLINT);
