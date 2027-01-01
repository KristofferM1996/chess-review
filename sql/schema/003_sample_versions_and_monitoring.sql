-- Start time is needed to measure the pause between two games.
IF COL_LENGTH(N'dbo.games', N'start_time_utc') IS NULL
    ALTER TABLE dbo.games ADD start_time_utc DATETIME2(0) NULL;

-- Set when Chess.com returns other moves than we had, so the old analysis is no longer valid.
IF COL_LENGTH(N'dbo.games', N'pgn_changed_at_utc') IS NULL
    ALTER TABLE dbo.games ADD pgn_changed_at_utc DATETIME2(3) NULL;

-- Version of the mistake definition in chess_review/analyzer.py (ANALYSIS_VERSION).
IF COL_LENGTH(N'dbo.game_analyses', N'analysis_version') IS NULL
    ALTER TABLE dbo.game_analyses
        ADD analysis_version SMALLINT NOT NULL CONSTRAINT DF_game_analyses_version DEFAULT (1);

IF COL_LENGTH(N'dbo.sync_runs', N'analyses_failed') IS NULL
    ALTER TABLE dbo.sync_runs ADD analyses_failed INT NULL;

IF COL_LENGTH(N'dbo.sync_runs', N'pending_analysis') IS NULL
    ALTER TABLE dbo.sync_runs ADD pending_analysis INT NULL;

IF COL_LENGTH(N'dbo.sync_runs', N'pending_upload') IS NULL
    ALTER TABLE dbo.sync_runs ADD pending_upload INT NULL;

-- The random sample the report is based on. Newest-first analyses are not part of it.
IF OBJECT_ID(N'dbo.analysis_sample', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.analysis_sample (
        game_url        NVARCHAR(300) NOT NULL,
        sample_rank     INT           NOT NULL,
        selected_at_utc DATETIME2(3)  NOT NULL,
        CONSTRAINT PK_analysis_sample PRIMARY KEY (game_url),
        CONSTRAINT FK_analysis_sample_games FOREIGN KEY (game_url)
            REFERENCES dbo.games (game_url),
        CONSTRAINT CK_analysis_sample_rank CHECK (sample_rank > 0)
    );
END;

DROP VIEW IF EXISTS dbo.v_lichess_upload_summary;
