SET NOCOUNT ON;

MERGE dbo.schema_migrations WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(200)) AS migration_name,
        CAST(? AS DATETIME2(3))  AS applied_at_utc
) AS source
    ON target.migration_name = source.migration_name
WHEN NOT MATCHED THEN
    INSERT (migration_name, applied_at_utc)
    VALUES (source.migration_name, source.applied_at_utc);
