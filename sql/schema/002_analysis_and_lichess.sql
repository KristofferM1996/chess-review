IF OBJECT_ID(N'dbo.game_analyses', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.game_analyses (
        game_url                NVARCHAR(300)  NOT NULL,
        analysis_status         NVARCHAR(30)   NOT NULL,
        engine_name             NVARCHAR(100)  NOT NULL,
        analysis_depth          SMALLINT       NOT NULL,
        blunder_threshold_cp    INT            NOT NULL,
        mistake_ply             INT            NULL,
        mistake_move_number     INT            NULL,
        mistake_san             NVARCHAR(20)   NULL,
        mistake_uci             NVARCHAR(10)   NULL,
        best_move_san           NVARCHAR(20)   NULL,
        best_move_uci           NVARCHAR(10)   NULL,
        best_line_san           NVARCHAR(200)  NULL,
        best_line_uci           NVARCHAR(120)  NULL,
        eval_before_cp          INT            NULL,
        eval_after_cp           INT            NULL,
        cp_loss                 INT            NULL,
        win_chance_drop         FLOAT          NULL,
        eval_before_text        NVARCHAR(20)   NULL,
        eval_after_text         NVARCHAR(20)   NULL,
        game_phase              NVARCHAR(20)   NULL,
        clock_remaining_seconds FLOAT          NULL,
        mistake_fen             NVARCHAR(120)  NULL,
        comment_text            NVARCHAR(1000) NULL,
        analysis_note           NVARCHAR(500)  NULL,
        analyzed_at_utc         DATETIME2(3)   NOT NULL,
        CONSTRAINT PK_game_analyses PRIMARY KEY (game_url),
        CONSTRAINT FK_game_analyses_games FOREIGN KEY (game_url)
            REFERENCES dbo.games (game_url),
        CONSTRAINT CK_game_analyses_status CHECK (
            analysis_status IN (N'mistake_found', N'no_major_mistake', N'needs_review')
        ),
        CONSTRAINT CK_game_analyses_phase CHECK (
            game_phase IS NULL OR game_phase IN (N'opening', N'middlegame', N'endgame')
        ),
        CONSTRAINT CK_game_analyses_depth CHECK (analysis_depth > 0),
        CONSTRAINT CK_game_analyses_threshold CHECK (blunder_threshold_cp > 0),
        CONSTRAINT CK_game_analyses_mistake_fields CHECK (
            (
                analysis_status = N'mistake_found'
                AND mistake_ply IS NOT NULL
                AND mistake_san IS NOT NULL
                AND best_move_san IS NOT NULL
                AND comment_text IS NOT NULL
            )
            OR analysis_status <> N'mistake_found'
        )
    );
END;

IF COL_LENGTH(N'dbo.game_analyses', N'best_line_san') IS NULL
BEGIN
    ALTER TABLE dbo.game_analyses ADD best_line_san NVARCHAR(200) NULL;
END;

IF COL_LENGTH(N'dbo.game_analyses', N'best_line_uci') IS NULL
BEGIN
    ALTER TABLE dbo.game_analyses ADD best_line_uci NVARCHAR(120) NULL;
END;

IF COL_LENGTH(N'dbo.game_analyses', N'win_chance_drop') IS NULL
BEGIN
    ALTER TABLE dbo.game_analyses ADD win_chance_drop FLOAT NULL;
END;

IF OBJECT_ID(N'dbo.lichess_studies', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.lichess_studies (
        study_id            NVARCHAR(16)  NOT NULL,
        study_name          NVARCHAR(200) NULL,
        chapter_count       INT           NOT NULL CONSTRAINT DF_lichess_studies_count DEFAULT (0),
        max_chapters        INT           NOT NULL CONSTRAINT DF_lichess_studies_max DEFAULT (64),
        is_full             BIT           NOT NULL CONSTRAINT DF_lichess_studies_full DEFAULT (0),
        last_checked_at_utc DATETIME2(3)  NULL,
        CONSTRAINT PK_lichess_studies PRIMARY KEY (study_id),
        CONSTRAINT CK_lichess_studies_count CHECK (chapter_count >= 0),
        CONSTRAINT CK_lichess_studies_max CHECK (max_chapters > 0)
    );
END;

IF OBJECT_ID(N'dbo.lichess_uploads', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.lichess_uploads (
        game_url             NVARCHAR(300)  NOT NULL,
        upload_status        NVARCHAR(30)   NOT NULL,
        lichess_study_id     NVARCHAR(16)   NULL,
        lichess_chapter_id   NVARCHAR(16)   NULL,
        lichess_chapter_url  NVARCHAR(300)  NULL,
        chapter_name         NVARCHAR(120)  NULL,
        attempt_count        INT            NOT NULL CONSTRAINT DF_lichess_uploads_attempts DEFAULT (0),
        first_attempt_at_utc DATETIME2(3)   NULL,
        last_attempt_at_utc  DATETIME2(3)   NULL,
        confirmed_at_utc     DATETIME2(3)   NULL,
        last_error           NVARCHAR(1000) NULL,
        CONSTRAINT PK_lichess_uploads PRIMARY KEY (game_url),
        CONSTRAINT FK_lichess_uploads_games FOREIGN KEY (game_url)
            REFERENCES dbo.games (game_url),
        CONSTRAINT FK_lichess_uploads_study FOREIGN KEY (lichess_study_id)
            REFERENCES dbo.lichess_studies (study_id),
        CONSTRAINT CK_lichess_uploads_status CHECK (
            upload_status IN (N'sending', N'sent', N'study_full', N'needs_review')
        ),
        CONSTRAINT CK_lichess_uploads_attempts CHECK (attempt_count >= 0),
        CONSTRAINT CK_lichess_uploads_sent_fields CHECK (
            (
                upload_status = N'sent'
                AND lichess_study_id IS NOT NULL
                AND lichess_chapter_id IS NOT NULL
            )
            OR upload_status <> N'sent'
        )
    );
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_lichess_uploads_sending'
      AND object_id = OBJECT_ID(N'dbo.lichess_uploads')
)
BEGIN
    CREATE INDEX IX_lichess_uploads_sending
        ON dbo.lichess_uploads (upload_status, last_attempt_at_utc)
        WHERE upload_status = N'sending';
END;

IF NOT EXISTS (
    SELECT 1
    FROM sys.indexes
    WHERE name = N'IX_lichess_uploads_study_status'
      AND object_id = OBJECT_ID(N'dbo.lichess_uploads')
)
BEGIN
    CREATE INDEX IX_lichess_uploads_study_status
        ON dbo.lichess_uploads (lichess_study_id, upload_status);
END;
