CREATE OR ALTER VIEW report.v_data_quality AS
SELECT
    N'Inclusion breakdown' AS metric_group,
    f.exclusion_reason AS metric_label,
    COUNT(*) AS game_count,
    CAST(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0) AS DECIMAL(5, 2)) AS share_pct
FROM report.v_fact_games AS f
GROUP BY f.exclusion_reason

UNION ALL

SELECT
    N'Opening classification (report games)' AS metric_group,
    CASE WHEN o.is_classified = 1 THEN N'Classified into named family' ELSE N'Other / Unclassified' END AS metric_label,
    COUNT(*) AS game_count,
    CAST(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0) AS DECIMAL(5, 2)) AS share_pct
FROM report.v_fact_games AS f
INNER JOIN report.v_dim_opening AS o
    ON o.opening_key = f.opening_key
WHERE f.is_report_included = 1
GROUP BY CASE WHEN o.is_classified = 1 THEN N'Classified into named family' ELSE N'Other / Unclassified' END;
