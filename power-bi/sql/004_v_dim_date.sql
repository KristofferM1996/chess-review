CREATE OR ALTER VIEW report.v_dim_date AS
WITH bounds AS (
    SELECT
        MIN(
            CAST(
                CAST(end_time_utc AS DATETIME2(0))
                    AT TIME ZONE 'UTC'
                    AT TIME ZONE 'Central European Standard Time'
                AS DATE
            )
        ) AS min_date,
        MAX(
            CAST(
                CAST(end_time_utc AS DATETIME2(0))
                    AT TIME ZONE 'UTC'
                    AT TIME ZONE 'Central European Standard Time'
                AS DATE
            )
        ) AS max_date
    FROM dbo.games
    WHERE end_time_utc IS NOT NULL
),
digits AS (
    SELECT d
    FROM (VALUES (0), (1), (2), (3), (4), (5), (6), (7), (8), (9)) AS t (d)
),
numbers AS (
    SELECT
        d1.d
        + 10 * d2.d
        + 100 * d3.d
        + 1000 * d4.d AS n
    FROM digits AS d1
    CROSS JOIN digits AS d2
    CROSS JOIN digits AS d3
    CROSS JOIN digits AS d4
),
calendar_days AS (
    SELECT
        DATEADD(DAY, numbers.n, bounds.min_date) AS calendar_date
    FROM bounds
    INNER JOIN numbers
        ON bounds.min_date IS NOT NULL
       AND numbers.n <= DATEDIFF(DAY, bounds.min_date, bounds.max_date)
)
SELECT
    CAST(
        YEAR(calendar_date) * 10000
        + MONTH(calendar_date) * 100
        + DAY(calendar_date)
        AS INT
    ) AS date_key,
    calendar_date,
    CAST(YEAR(calendar_date) AS SMALLINT) AS calendar_year,
    CAST(N'Q' + CAST(DATEPART(QUARTER, calendar_date) AS NVARCHAR(1)) AS NVARCHAR(2)) AS calendar_quarter,
    CAST(MONTH(calendar_date) AS TINYINT) AS month_number,
    CAST(
        CASE MONTH(calendar_date)
            WHEN 1  THEN N'January'
            WHEN 2  THEN N'February'
            WHEN 3  THEN N'March'
            WHEN 4  THEN N'April'
            WHEN 5  THEN N'May'
            WHEN 6  THEN N'June'
            WHEN 7  THEN N'July'
            WHEN 8  THEN N'August'
            WHEN 9  THEN N'September'
            WHEN 10 THEN N'October'
            WHEN 11 THEN N'November'
            WHEN 12 THEN N'December'
        END
        AS NVARCHAR(15)
    ) AS month_name,
    CAST(
        CAST(YEAR(calendar_date) AS NCHAR(4))
        + N'-'
        + RIGHT(N'0' + CAST(MONTH(calendar_date) AS NVARCHAR(2)), 2)
        AS NCHAR(7)
    ) AS year_month,
    CAST(YEAR(calendar_date) * 100 + MONTH(calendar_date) AS INT) AS year_month_sort,
    CAST(DATEPART(ISO_WEEK, calendar_date) AS TINYINT) AS iso_week,
    -- 1900-01-01 was a Monday; formula is independent of SQL Server @@DATEFIRST.
    CAST(((DATEDIFF(DAY, CAST('19000101' AS DATE), calendar_date) % 7) + 7) % 7 + 1 AS TINYINT) AS weekday_number,
    CAST(
        CASE (((DATEDIFF(DAY, CAST('19000101' AS DATE), calendar_date) % 7) + 7) % 7 + 1)
            WHEN 1 THEN N'Monday'
            WHEN 2 THEN N'Tuesday'
            WHEN 3 THEN N'Wednesday'
            WHEN 4 THEN N'Thursday'
            WHEN 5 THEN N'Friday'
            WHEN 6 THEN N'Saturday'
            WHEN 7 THEN N'Sunday'
        END
        AS NVARCHAR(10)
    ) AS weekday_name,
    CAST(
        CASE
            WHEN (((DATEDIFF(DAY, CAST('19000101' AS DATE), calendar_date) % 7) + 7) % 7 + 1) IN (6, 7)
                THEN 1
            ELSE 0
        END
        AS BIT
    ) AS is_weekend
FROM calendar_days;
