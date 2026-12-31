IF OBJECT_ID(N'dbo.schema_migrations', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.schema_migrations (
        migration_name NVARCHAR(200) NOT NULL,
        applied_at_utc DATETIME2(3)  NOT NULL,
        CONSTRAINT PK_schema_migrations PRIMARY KEY (migration_name)
    );
END;

IF OBJECT_ID(N'dbo.archive_sync', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.archive_sync (
        archive_url          NVARCHAR(300) NOT NULL,
        player_username      NVARCHAR(100) NOT NULL,
        archive_year         SMALLINT      NOT NULL,
        archive_month        TINYINT       NOT NULL,
        etag                 NVARCHAR(255) NULL,
        last_fetched_at      DATETIME2(3)  NOT NULL,
        last_http_status     SMALLINT      NOT NULL,
        last_seen_game_count INT           NOT NULL,
        CONSTRAINT PK_archive_sync PRIMARY KEY (archive_url),
        CONSTRAINT UQ_archive_sync_player_month UNIQUE (player_username, archive_year, archive_month),
        CONSTRAINT CK_archive_sync_month CHECK (archive_month BETWEEN 1 AND 12),
        CONSTRAINT CK_archive_sync_count CHECK (last_seen_game_count >= 0)
    );
END;

IF OBJECT_ID(N'dbo.games', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.games (
        game_url             NVARCHAR(300)  NOT NULL,
        chesscom_uuid        NVARCHAR(64)   NULL,
        archive_url          NVARCHAR(300)  NOT NULL,
        player_username      NVARCHAR(100)  NOT NULL,
        player_color         NVARCHAR(10)   NULL,
        player_rating        INT            NULL,
        opponent_username    NVARCHAR(100)  NULL,
        opponent_rating      INT            NULL,
        player_result_code   NVARCHAR(40)   NULL,
        opponent_result_code NVARCHAR(40)   NULL,
        outcome              NVARCHAR(20)   NOT NULL,
        rules                NVARCHAR(40)   NULL,
        time_class           NVARCHAR(20)   NULL,
        time_control         NVARCHAR(40)   NULL,
        rated                BIT            NULL,
        end_time_utc         DATETIME2(0)   NULL,
        eco_code             NVARCHAR(10)   NULL,
        opening_url          NVARCHAR(400)  NULL,
        opening_name         NVARCHAR(200)  NULL,
        ply_count            INT            NULL,
        pgn                  NVARCHAR(MAX)  NULL,
        needs_review         BIT            NOT NULL CONSTRAINT DF_games_needs_review DEFAULT (0),
        review_reason        NVARCHAR(1000) NULL,
        first_fetched_at     DATETIME2(3)   NOT NULL,
        last_seen_at         DATETIME2(3)   NOT NULL,
        CONSTRAINT PK_games PRIMARY KEY (game_url),
        CONSTRAINT FK_games_archive_sync FOREIGN KEY (archive_url)
            REFERENCES dbo.archive_sync (archive_url),
        CONSTRAINT CK_games_outcome CHECK (outcome IN (N'win', N'loss', N'draw', N'unclear')),
        CONSTRAINT CK_games_player_color CHECK (player_color IS NULL OR player_color IN (N'white', N'black')),
        CONSTRAINT CK_games_review_reason CHECK (
            (needs_review = 0 AND review_reason IS NULL)
            OR (needs_review = 1 AND review_reason IS NOT NULL)
        )
    );
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_games_player_end_time'
      AND object_id = OBJECT_ID(N'dbo.games')
)
BEGIN
    CREATE INDEX IX_games_player_end_time
        ON dbo.games (player_username, end_time_utc DESC);
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_games_archive_url'
      AND object_id = OBJECT_ID(N'dbo.games')
)
BEGIN
    CREATE INDEX IX_games_archive_url
        ON dbo.games (archive_url);
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_games_needs_review'
      AND object_id = OBJECT_ID(N'dbo.games')
)
BEGIN
    CREATE INDEX IX_games_needs_review
        ON dbo.games (player_username, end_time_utc DESC)
        WHERE needs_review = 1;
END;

IF OBJECT_ID(N'dbo.sync_runs', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.sync_runs (
        run_id                INT IDENTITY(1, 1) NOT NULL,
        player_username       NVARCHAR(100)      NOT NULL,
        started_at_utc        DATETIME2(3)       NOT NULL,
        finished_at_utc       DATETIME2(3)       NULL,
        dry_run               BIT                NOT NULL CONSTRAINT DF_sync_runs_dry_run DEFAULT (0),
        status                NVARCHAR(20)       NOT NULL,
        archives_checked      INT                NOT NULL CONSTRAINT DF_sync_runs_archives_checked DEFAULT (0),
        archives_not_modified INT                NOT NULL CONSTRAINT DF_sync_runs_archives_not_mod DEFAULT (0),
        games_fetched         INT                NOT NULL CONSTRAINT DF_sync_runs_games_fetched DEFAULT (0),
        games_inserted        INT                NOT NULL CONSTRAINT DF_sync_runs_games_inserted DEFAULT (0),
        games_updated         INT                NOT NULL CONSTRAINT DF_sync_runs_games_updated DEFAULT (0),
        games_analyzed        INT                NOT NULL CONSTRAINT DF_sync_runs_games_analyzed DEFAULT (0),
        games_sent            INT                NOT NULL CONSTRAINT DF_sync_runs_games_sent DEFAULT (0),
        games_needs_review    INT                NOT NULL CONSTRAINT DF_sync_runs_games_needs_review DEFAULT (0),
        discrepancy_count     INT                NOT NULL CONSTRAINT DF_sync_runs_discrepancy_count DEFAULT (0),
        error_message         NVARCHAR(1000)     NULL,
        CONSTRAINT PK_sync_runs PRIMARY KEY (run_id),
        CONSTRAINT CK_sync_runs_status CHECK (status IN (N'running', N'completed', N'failed'))
    );
END;
