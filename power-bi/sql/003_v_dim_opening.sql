CREATE OR ALTER VIEW report.v_dim_opening AS
SELECT
    v.opening_key,
    v.opening_family,
    v.is_classified,
    v.family_rule,
    v.sort_order
FROM (
    VALUES
        (CAST(1  AS SMALLINT), N'London System',              CAST(1 AS BIT), N'opening_name contains "London System"',                 CAST(1  AS SMALLINT)),
        (CAST(2  AS SMALLINT), N'Italian Game',               CAST(1 AS BIT), N'opening_name starts with "Giuoco Piano" or "Italian Game"', CAST(2 AS SMALLINT)),
        (CAST(3  AS SMALLINT), N'Queen''s Pawn (Zukertort)',  CAST(1 AS BIT), N'opening_name starts with "Queens Pawn" and contains "Zukertort"', CAST(3 AS SMALLINT)),
        (CAST(4  AS SMALLINT), N'Queen''s Pawn (Other)',      CAST(1 AS BIT), N'opening_name starts with "Queens Pawn" (excluding London/Zukertort)', CAST(4 AS SMALLINT)),
        (CAST(5  AS SMALLINT), N'King''s Pawn (Misc)',        CAST(1 AS BIT), N'opening_name starts with "Kings Pawn"',                 CAST(5  AS SMALLINT)),
        (CAST(6  AS SMALLINT), N'Indian Game',                CAST(1 AS BIT), N'opening_name starts with "Indian Game" (excluding London)', CAST(6 AS SMALLINT)),
        (CAST(7  AS SMALLINT), N'Englund Gambit',             CAST(1 AS BIT), N'opening_name starts with "Englund Gambit"',             CAST(7  AS SMALLINT)),
        (CAST(8  AS SMALLINT), N'Ruy Lopez',                  CAST(1 AS BIT), N'opening_name starts with "Ruy Lopez"',                  CAST(8  AS SMALLINT)),
        (CAST(9  AS SMALLINT), N'Scotch Game',                CAST(1 AS BIT), N'opening_name starts with "Scotch Game"',                CAST(9  AS SMALLINT)),
        (CAST(10 AS SMALLINT), N'Slav Defense',               CAST(1 AS BIT), N'opening_name starts with "Slav Defense"',               CAST(10 AS SMALLINT)),
        (CAST(11 AS SMALLINT), N'Three Knights Opening',      CAST(1 AS BIT), N'opening_name starts with "Three Knights"',              CAST(11 AS SMALLINT)),
        (CAST(12 AS SMALLINT), N'Bishop''s Opening',          CAST(1 AS BIT), N'opening_name starts with "Bishops Opening"',            CAST(12 AS SMALLINT)),
        (CAST(13 AS SMALLINT), N'Modern Defense',             CAST(1 AS BIT), N'opening_name starts with "Modern Defense"',             CAST(13 AS SMALLINT)),
        (CAST(14 AS SMALLINT), N'Reti Opening',               CAST(1 AS BIT), N'opening_name starts with "Reti Opening"',               CAST(14 AS SMALLINT)),
        (CAST(15 AS SMALLINT), N'Vienna Game',                CAST(1 AS BIT), N'opening_name starts with "Vienna Game"',                CAST(15 AS SMALLINT)),
        (CAST(16 AS SMALLINT), N'Nimzowitsch Defense',        CAST(1 AS BIT), N'opening_name starts with "Nimzowitsch Defense"',        CAST(16 AS SMALLINT)),
        (CAST(17 AS SMALLINT), N'Van ''t Kruijs Opening',     CAST(1 AS BIT), N'opening_name starts with "Van t Kruijs"',               CAST(17 AS SMALLINT)),
        (CAST(18 AS SMALLINT), N'French Defense',             CAST(1 AS BIT), N'opening_name starts with "French Defense"',             CAST(18 AS SMALLINT)),
        (CAST(19 AS SMALLINT), N'Queen''s Gambit',            CAST(1 AS BIT), N'opening_name starts with "Queens Gambit"',              CAST(19 AS SMALLINT)),
        (CAST(20 AS SMALLINT), N'English Opening',            CAST(1 AS BIT), N'opening_name starts with "English Opening"',            CAST(20 AS SMALLINT)),
        (CAST(21 AS SMALLINT), N'Scandinavian Defense',       CAST(1 AS BIT), N'opening_name starts with "Scandinavian Defense"',       CAST(21 AS SMALLINT)),
        (CAST(22 AS SMALLINT), N'Colle System',               CAST(1 AS BIT), N'opening_name starts with "Colle System"',               CAST(22 AS SMALLINT)),
        (CAST(23 AS SMALLINT), N'King''s Gambit',             CAST(1 AS BIT), N'opening_name starts with "Kings Gambit"',               CAST(23 AS SMALLINT)),
        (CAST(24 AS SMALLINT), N'Center Game',                CAST(1 AS BIT), N'opening_name starts with "Center Game"',                CAST(24 AS SMALLINT)),
        (CAST(25 AS SMALLINT), N'Ponziani Opening',           CAST(1 AS BIT), N'opening_name starts with "Ponziani Opening"',           CAST(25 AS SMALLINT)),
        (CAST(26 AS SMALLINT), N'Nimzowitsch-Larsen Attack',  CAST(1 AS BIT), N'opening_name starts with "Nimzowitsch Larsen"',         CAST(26 AS SMALLINT)),
        (CAST(27 AS SMALLINT), N'Philidor Defense',           CAST(1 AS BIT), N'opening_name starts with "Philidor Defense"',           CAST(27 AS SMALLINT)),
        (CAST(28 AS SMALLINT), N'Sicilian Defense',           CAST(1 AS BIT), N'opening_name starts with "Sicilian Defense"',           CAST(28 AS SMALLINT)),
        (CAST(99 AS SMALLINT), N'Other / Unclassified',       CAST(0 AS BIT), N'Fallback for rare or undefined opening names',          CAST(99 AS SMALLINT))
) AS v (opening_key, opening_family, is_classified, family_rule, sort_order);
