SET NOCOUNT ON;

MERGE dbo.games WITH (HOLDLOCK) AS target
USING (
    SELECT
        CAST(? AS NVARCHAR(300))  AS game_url,
        CAST(? AS NVARCHAR(64))   AS chesscom_uuid,
        CAST(? AS NVARCHAR(300))  AS archive_url,
        CAST(? AS NVARCHAR(100))  AS player_username,
        CAST(? AS NVARCHAR(10))   AS player_color,
        CAST(? AS INT)            AS player_rating,
        CAST(? AS NVARCHAR(100))  AS opponent_username,
        CAST(? AS INT)            AS opponent_rating,
        CAST(? AS NVARCHAR(40))   AS player_result_code,
        CAST(? AS NVARCHAR(40))   AS opponent_result_code,
        CAST(? AS NVARCHAR(20))   AS outcome,
        CAST(? AS NVARCHAR(40))   AS rules,
        CAST(? AS NVARCHAR(20))   AS time_class,
        CAST(? AS NVARCHAR(40))   AS time_control,
        CAST(? AS BIT)            AS rated,
        CAST(? AS DATETIME2(0))   AS end_time_utc,
        CAST(? AS NVARCHAR(10))   AS eco_code,
        CAST(? AS NVARCHAR(400))  AS opening_url,
        CAST(? AS NVARCHAR(200))  AS opening_name,
        CAST(? AS INT)            AS ply_count,
        CAST(? AS NVARCHAR(MAX))  AS pgn,
        CAST(? AS BIT)            AS needs_review,
        CAST(? AS NVARCHAR(1000)) AS review_reason,
        CAST(? AS DATETIME2(3))   AS fetched_at,
        CAST(? AS DATETIME2(0))   AS start_time_utc
) AS source
    ON target.game_url = source.game_url
WHEN MATCHED THEN
    UPDATE SET
        chesscom_uuid = source.chesscom_uuid,
        archive_url = source.archive_url,
        player_username = source.player_username,
        player_color = source.player_color,
        player_rating = source.player_rating,
        opponent_username = source.opponent_username,
        opponent_rating = source.opponent_rating,
        player_result_code = source.player_result_code,
        opponent_result_code = source.opponent_result_code,
        outcome = source.outcome,
        rules = source.rules,
        time_class = source.time_class,
        time_control = source.time_control,
        rated = source.rated,
        end_time_utc = source.end_time_utc,
        eco_code = source.eco_code,
        opening_url = source.opening_url,
        opening_name = source.opening_name,
        ply_count = source.ply_count,
        pgn = source.pgn,
        needs_review = source.needs_review,
        review_reason = source.review_reason,
        last_seen_at = source.fetched_at,
        start_time_utc = source.start_time_utc,
        -- Binary comparison, because "bxc4" and "Bxc4" are two different moves.
        pgn_changed_at_utc = CASE
            WHEN COALESCE(target.pgn, N'') COLLATE Latin1_General_BIN2
                <> COALESCE(source.pgn, N'') COLLATE Latin1_General_BIN2
              OR COALESCE(target.player_color, N'') <> COALESCE(source.player_color, N'')
                THEN source.fetched_at
            ELSE target.pgn_changed_at_utc
        END
WHEN NOT MATCHED THEN
    INSERT (
        game_url,
        chesscom_uuid,
        archive_url,
        player_username,
        player_color,
        player_rating,
        opponent_username,
        opponent_rating,
        player_result_code,
        opponent_result_code,
        outcome,
        rules,
        time_class,
        time_control,
        rated,
        end_time_utc,
        eco_code,
        opening_url,
        opening_name,
        ply_count,
        pgn,
        needs_review,
        review_reason,
        first_fetched_at,
        last_seen_at,
        start_time_utc
    )
    VALUES (
        source.game_url,
        source.chesscom_uuid,
        source.archive_url,
        source.player_username,
        source.player_color,
        source.player_rating,
        source.opponent_username,
        source.opponent_rating,
        source.player_result_code,
        source.opponent_result_code,
        source.outcome,
        source.rules,
        source.time_class,
        source.time_control,
        source.rated,
        source.end_time_utc,
        source.eco_code,
        source.opening_url,
        source.opening_name,
        source.ply_count,
        source.pgn,
        source.needs_review,
        source.review_reason,
        source.fetched_at,
        source.fetched_at,
        source.start_time_utc
    )
OUTPUT $action;
