CREATE OR ALTER VIEW dbo.v_opening_families AS
-- The only place where opening names are mapped to families. The lowest key wins, so
-- "Queens Pawn ... London System" becomes London System and not Queen's Pawn.
SELECT
    CAST(r.opening_key AS SMALLINT) AS opening_key,
    r.opening_family,
    r.name_pattern
FROM (
    VALUES
        ( 1, N'London System',             N'%London System%'),
        ( 2, N'Italian Game',              N'Giuoco Piano%'),
        ( 2, N'Italian Game',              N'Italian Game%'),
        ( 3, N'Queen''s Pawn (Zukertort)', N'Queens Pawn%Zukertort%'),
        ( 4, N'Queen''s Pawn (Other)',     N'Queens Pawn%'),
        ( 5, N'King''s Pawn (Misc)',       N'Kings Pawn%'),
        ( 6, N'Indian Game',               N'Indian Game%'),
        ( 7, N'Englund Gambit',            N'Englund Gambit%'),
        ( 8, N'Ruy Lopez',                 N'Ruy Lopez%'),
        ( 9, N'Scotch Game',               N'Scotch Game%'),
        (10, N'Slav Defense',              N'Slav Defense%'),
        (11, N'Three Knights Opening',     N'Three Knights%'),
        (12, N'Bishop''s Opening',         N'Bishops Opening%'),
        (13, N'Modern Defense',            N'Modern Defense%'),
        (14, N'Reti Opening',              N'Reti Opening%'),
        (15, N'Vienna Game',               N'Vienna Game%'),
        (16, N'Nimzowitsch Defense',       N'Nimzowitsch Defense%'),
        (17, N'Van ''t Kruijs Opening',    N'Van t Kruijs%'),
        (18, N'French Defense',            N'French Defense%'),
        (19, N'Queen''s Gambit',           N'Queens Gambit%'),
        (20, N'English Opening',           N'English Opening%'),
        (21, N'Scandinavian Defense',      N'Scandinavian Defense%'),
        (22, N'Colle System',              N'Colle System%'),
        (23, N'King''s Gambit',            N'Kings Gambit%'),
        (24, N'Center Game',               N'Center Game%'),
        (25, N'Ponziani Opening',          N'Ponziani Opening%'),
        (26, N'Nimzowitsch-Larsen Attack', N'Nimzowitsch Larsen%'),
        (27, N'Philidor Defense',          N'Philidor Defense%'),
        (28, N'Sicilian Defense',          N'Sicilian Defense%')
) AS r (opening_key, opening_family, name_pattern);
