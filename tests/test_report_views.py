"""Offline and LocalDB tests validating the Power BI `report` star-schema views."""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path

import pytest

from chess_review.chesscom_client import parse_archive_url
from chess_review.db import SqlServerRepository
from chess_review.models import GameAnalysisResult, ParsedGame
from chess_review.parser import parse_game
from chess_review.sql_loader import (
    REPORT_SQL_ROOT,
    SQL_ROOT,
    list_report_sql_files,
    load_report_sql,
    load_sql,
)
from tests.fixtures import SAMPLE_DRAW_PGN, SAMPLE_LOSS_PGN, SAMPLE_WIN_PGN, make_game_payload

FORBIDDEN_VIEW_COLUMNS = frozenset({"opponent_username", "player_username", "game_url", "pgn"})


def test_report_sql_files_exist_and_follow_privacy_and_key_consistency() -> None:
    files = list_report_sql_files()
    names = [p.name for p in files]
    assert names == [
        "001_create_report_schema.sql",
        "002_v_dim_time_class.sql",
        "003_v_dim_opening.sql",
        "004_v_dim_date.sql",
        "005_v_fact_games.sql",
        "006_v_data_quality.sql",
    ]

    # The report and the practice page must take opening families from the same view.
    families = re.findall(
        r"\(\s*(\d+), N'((?:[^']|'')+)',\s*N'([^']+)'\)", load_sql("views/v_opening_families.sql")
    )
    assert len({key for key, _, _ in families}) == len({name for _, name, _ in families}) == 28
    sql_with_rules = [
        path.name
        for path in [*SQL_ROOT.rglob("*.sql"), *files]
        if "Giuoco Piano" in path.read_text(encoding="utf-8")
    ]
    assert sql_with_rules == ["v_opening_families.sql"]

    fact_sql = load_report_sql(REPORT_SQL_ROOT / "005_v_fact_games.sql")

    # Ensure final SELECT of v_fact_games does not project forbidden columns.
    final_select = fact_sql.rsplit("SELECT", 1)[1]
    for forbidden in ("opponent_username", "player_username", "pgn"):
        assert forbidden not in final_select


def test_power_bi_theme_dax_and_recipe_are_valid_and_contain_no_local_paths() -> None:
    pbi_root = Path(__file__).resolve().parent.parent / "power-bi"

    theme_path = pbi_root / "theme.json"
    theme = json.loads(theme_path.read_text(encoding="utf-8"))
    assert theme["name"]
    assert len(theme["dataColors"]) >= 4

    dax_text = (pbi_root / "dax" / "measures.dax").read_text(encoding="utf-8")
    for required_measure in (
        "Games =",
        "Score % =",
        "White Score % =",
        "Black Score % =",
        "White - Black Gap (pp) =",
        "Expected Score (Elo) % =",
        "Score vs Expected (pp) =",
        "Latest Rating =",
        "Peak Rating =",
    ):
        assert required_measure in dax_text
    assert "HASONEVALUE" in dax_text

    # The copies for reading and for TMDL view must be the same as the model.
    def measures(text: str) -> list[tuple[str, str]]:
        found = re.findall(
            r"^\t+measure '?([^=\n]+?)'? =(.*?)^\t+(?:formatString|displayFolder):",
            text,
            re.M | re.S,
        )
        return sorted((name, " ".join(body.split())) for name, body in found)

    model_dir = pbi_root / "chess-review.SemanticModel" / "definition"
    in_model = measures((model_dir / "tables" / "_Measures.tmdl").read_text(encoding="utf-8"))
    assert len(in_model) > 50
    assert in_model == measures((pbi_root / "dax" / "measures.tmdl").read_text(encoding="utf-8"))
    dax_words = " ".join(dax_text.split())
    for name, body in in_model:
        assert f"{name} = {body}" in dax_words, name

    # Nothing may depend on the dates or the server of one person.
    assert "DATE ( 20" not in dax_text
    for table in (model_dir / "tables").glob("report*.tmdl"):
        assert "Sql.Database(SqlServer, DatabaseName)" in table.read_text(encoding="utf-8")

    recipe_text = (pbi_root / "BUILD.md").read_text(encoding="utf-8")
    assert "C:\\Users\\" not in recipe_text
    assert "SqlServer" in recipe_text
    assert "DatabaseName" in recipe_text
    assert "PBIP" in recipe_text


def test_pbip_project_layout_references_relationships_and_privacy() -> None:
    """Validate the committed PBIP/PBIR report against its TMDL semantic model."""
    pbi_root = Path(__file__).resolve().parent.parent / "power-bi"
    pbip_path = pbi_root / "chess-review.pbip"
    pbip = json.loads(pbip_path.read_text(encoding="utf-8"))
    report_dir = pbi_root / pbip["artifacts"][0]["report"]["path"]
    pbir = json.loads((report_dir / "definition.pbir").read_text(encoding="utf-8"))
    model_dir = (report_dir / pbir["datasetReference"]["byPath"]["path"]).resolve()

    assert report_dir.is_dir()
    assert model_dir.is_dir()

    # Parse every table, column, and measure declared in TMDL.
    tables: dict[str, dict[str, set[str]]] = {}
    for tmdl in (model_dir / "definition" / "tables").glob("*.tmdl"):
        text = tmdl.read_text(encoding="utf-8")
        table_match = re.match(r"table\s+'?([^'\r\n]+)'?", text)
        if not table_match:
            continue
        table_name = table_match.group(1)
        columns = set(re.findall(r"^\tcolumn\s+'?([^'\r\n]+)'?", text, re.M))
        measures = set(re.findall(r"^\tmeasure\s+'?([^'=\r\n]+?)'?\s*=", text, re.M))
        tables[table_name] = {"columns": columns, "measures": measures}

    # All star-schema relationships must be active.
    relationships = (model_dir / "definition" / "relationships.tmdl").read_text(encoding="utf-8")
    assert "isActive: false" not in relationships
    for required_rel in (
        "'report v_dim_date'.date_key",
        "'report v_dim_opening'.opening_key",
        "'report v_dim_time_class'.time_class_key",
    ):
        assert required_rel in relationships

    # Verify pages, non-overlapping visual bounds, and semantic model references.
    pages_meta = json.loads(
        (report_dir / "definition" / "pages" / "pages.json").read_text(encoding="utf-8")
    )
    assert len(pages_meta["pageOrder"]) >= 3

    for page_id in pages_meta["pageOrder"]:
        page_dir = report_dir / "definition" / "pages" / page_id
        page_json = json.loads((page_dir / "page.json").read_text(encoding="utf-8"))
        width, height = page_json["width"], page_json["height"]
        rects: list[tuple[str, float, float, float, float]] = []

        for visual_file in sorted((page_dir / "visuals").glob("*/visual.json")):
            visual = json.loads(visual_file.read_text(encoding="utf-8"))
            pos = visual["position"]
            x, y, w, h = pos["x"], pos["y"], pos["width"], pos["height"]
            assert x >= 0
            assert y >= 0
            assert x + w <= width
            assert y + h <= height
            for other_name, ox, oy, ow, oh in rects:
                assert x + w <= ox or ox + ow <= x or y + h <= oy or oy + oh <= y, (
                    f"Overlap on {page_id}: {visual['name']} vs {other_name}"
                )
            rects.append((visual["name"], x, y, w, h))

            aliases = {
                source["Name"]: source["Entity"]
                for item in visual.get("filterConfig", {}).get("filters", [])
                for source in item.get("filter", {}).get("From", [])
            }

            def assert_valid_refs(node: object, aliases: dict[str, str] = aliases) -> None:
                if isinstance(node, dict):
                    col = node.get("Column")
                    if isinstance(col, dict):
                        source = col["Expression"]["SourceRef"]
                        # Filters name the table once and then use an alias.
                        ent = source.get("Entity") or aliases[source["Source"]]
                        prop = col["Property"]
                        assert ent in tables, f"Unknown entity {ent}"
                        assert prop in tables[ent]["columns"], f"{ent}.{prop}"
                    meas = node.get("Measure")
                    if isinstance(meas, dict):
                        ent = meas["Expression"]["SourceRef"]["Entity"]
                        prop = meas["Property"]
                        assert ent in tables, f"Unknown entity {ent}"
                        assert prop in tables[ent]["measures"], f"{ent}.{prop}"
                    for value in node.values():
                        assert_valid_refs(value)
                elif isinstance(node, list):
                    for item in node:
                        assert_valid_refs(item)

            assert_valid_refs(visual)

    # Ensure tracked PBIP text definitions contain no local paths or personal markers.
    for path in pbi_root.rglob("*"):
        if not path.is_file():
            continue
        if ".pbi" in path.parts or "TMDLScripts" in path.parts:
            continue
        if path.suffix.lower() in {".abf", ".pbix"}:
            continue
        content_lower = path.read_text(encoding="utf-8", errors="ignore").lower()
        assert "c:\\users\\" not in content_lower, f"Local path leak in {path}"
        assert "lip_" not in content_lower, f"Token-like string in {path}"


@pytest.mark.localdb
def test_localdb_report_views_match_dbo_games_dst_sessions_and_openings() -> None:
    """Verify report.* star-schema views against dbo.games using fictional data only."""
    conn_str = os.environ.get("LOCALDB_TEST_CONNECTION_STRING", "").strip()
    if not conn_str:
        pytest.skip("Set LOCALDB_TEST_CONNECTION_STRING to run LocalDB integration tests.")

    archive_jan = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")
    archive_jul = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/07")

    # Fictional games covering winter CET (+1), summer CEST (+2) crossing midnight,
    # sessions (>30 min gap), ratings/Elo, exclusions, and opening families.
    jan_games: list[ParsedGame] = [
        # 1. Winter game 1 (2026-01-15 10:00 UTC = 11:00 Oslo, White win, London System)
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/710001",
                white_user="alice_chess",
                white_rating=1400,
                white_result="win",
                black_user="bob_knight",
                black_rating=1400,
                black_result="resigned",
                pgn=SAMPLE_WIN_PGN,
                time_class="rapid",
                rated=True,
                end_time=int(datetime(2026, 1, 15, 10, 0, 0).timestamp())
                if False
                else 1768471200,  # 2026-01-15 10:00:00 UTC
                eco="https://www.chess.com/openings/London-System-3...Bf5",
            ),
            player_username="alice_chess",
            archive=archive_jan,
        ),
        # 2. Winter game 2 (+15 min -> SAME session #1, game_in_session=2, After Win, Black loss)
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/710002",
                white_user="carol_rook",
                white_rating=1500,
                white_result="win",
                black_user="alice_chess",
                black_rating=1390,
                black_result="checkmated",
                pgn=SAMPLE_LOSS_PGN,
                time_class="rapid",
                rated=True,
                end_time=1768472100,  # 2026-01-15 10:15:00 UTC
                eco="https://www.chess.com/openings/Giuoco-Piano-Game-4.Nc3-d6",
            ),
            player_username="alice_chess",
            archive=archive_jan,
        ),
        # 3. Winter game 3: ends 31 min after game 2, but started after a pause of 25 min,
        #    so it is still session #1.
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/710003",
                white_user="alice_chess",
                white_rating=1320,
                white_result="agreed",
                black_user="dave_bishop",
                black_rating=1320,
                black_result="agreed",
                pgn='[UTCDate "2026.01.15"]\n[UTCTime "10:40:00"]\n' + SAMPLE_DRAW_PGN,
                time_class="blitz",
                rated=True,
                end_time=1768473960,  # 2026-01-15 10:46:00 UTC (31 min after game 2)
                eco="https://www.chess.com/openings/Mieses-Opening",  # Other / Unclassified
            ),
            player_username="alice_chess",
            archive=archive_jan,
        ),
        # 4. Excluded: unrated game
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/710004",
                pgn=SAMPLE_WIN_PGN,
                time_class="rapid",
                rated=False,
                end_time=1768475000,
                eco="https://www.chess.com/openings/Italian-Game",
            ),
            player_username="alice_chess",
            archive=archive_jan,
        ),
        # 5. Excluded: needs_review (aborted)
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/710005",
                white_result="aborted",
                black_result="aborted",
                pgn='[Event "Live"]\n[Result "*"]\n\n*',
                time_class="rapid",
                rated=True,
                end_time=1768476000,
            ),
            player_username="alice_chess",
            archive=archive_jan,
        ),
    ]

    # 6. Summer DST game: 2026-07-01 22:30:00 UTC -> 2026-07-02 00:30:00 Oslo (CEST +2!)
    jul_games: list[ParsedGame] = [
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/710006",
                white_user="alice_chess",
                white_rating=1450,
                white_result="win",
                black_user="bob_knight",
                black_rating=1400,
                black_result="resigned",
                pgn=SAMPLE_WIN_PGN,
                time_class="rapid",
                rated=True,
                end_time=1782945000,  # 2026-07-01 22:30:00 UTC
                eco="https://www.chess.com/openings/Queens-Pawn-Opening-Zukertort-Variation",
            ),
            player_username="alice_chess",
            archive=archive_jul,
        ),
    ]

    fixed_now = datetime(2026, 7, 2, 12, 0, 0)
    with SqlServerRepository.connect(conn_str, create_localdb_if_missing=True) as repo:
        repo.initialize_schema()
        repo.initialize_report_views()

        cur = repo._conn.cursor()
        try:
            cur.execute("DELETE FROM dbo.analysis_sample;")
            cur.execute("DELETE FROM dbo.lichess_uploads;")
            cur.execute("DELETE FROM dbo.lichess_studies;")
            cur.execute("DELETE FROM dbo.game_analyses;")
            cur.execute("DELETE FROM dbo.games;")
            cur.execute("DELETE FROM dbo.archive_sync;")
            cur.execute("DELETE FROM dbo.sync_runs;")
            repo._conn.commit()
        finally:
            cur.close()

        repo.save_archive_and_games(archive_jan, "alice_chess", 'W/"j"', fixed_now, 5, jan_games)
        repo.save_archive_and_games(archive_jul, "alice_chess", 'W/"u"', fixed_now, 1, jul_games)
        repo.save_game_analysis(
            GameAnalysisResult(
                game_url="https://www.chess.com/game/live/710002",
                analysis_status="mistake_found",
                engine_name="FakeStockfish",
                analysis_depth=14,
                blunder_threshold_cp=200,
                mistake_ply=4,
                mistake_move_number=2,
                mistake_san="d6",
                mistake_uci="d7d6",
                best_move_san="Nc6",
                best_move_uci="b8c6",
                best_line_san="2...Nc6",
                best_line_uci="b8c6",
                eval_before_cp=0,
                eval_after_cp=-250,
                cp_loss=250,
                win_chance_drop=22.0,
                eval_before_text="+0.00",
                eval_after_text="-2.50",
                game_phase="middlegame",
                clock_remaining_seconds=510.0,
                mistake_fen="start",
                comment_text="First major mistake.",
                analysis_note=None,
                analyzed_at_utc=fixed_now,
            )
        )
        # The report only shows analyses of games in the random sample.
        rows = repo.fetch_all("SELECT COUNT(*) FROM report.v_fact_games WHERE is_analyzed = 1;")
        assert rows == [(0,)]
        repo.extend_analysis_sample("alice_chess", 10, fixed_now)
        rows = repo.fetch_all(
            "SELECT mistake_clock_share, mistake_clock_share_bucket "
            "FROM report.v_fact_games WHERE is_analyzed = 1;"
        )
        assert rows == [(0.85, "75–90%")]

        cur = repo._conn.cursor()
        try:
            # 1. Privacy check: no forbidden columns exposed in report.v_fact_games.
            cur.execute("SELECT TOP 0 * FROM report.v_fact_games;")
            col_names = {col[0].lower() for col in cur.description}
            assert col_names.isdisjoint(FORBIDDEN_VIEW_COLUMNS)

            # 2. Row-count parity against dbo.games.
            cur.execute("SELECT COUNT(*) FROM dbo.games;")
            raw_total = cur.fetchone()[0]
            cur.execute(
                "SELECT COUNT(*), SUM(CASE WHEN is_report_included = 1 THEN 1 ELSE 0 END) "
                "FROM report.v_fact_games;"
            )
            fact_total, fact_included = cur.fetchone()
            assert fact_total == raw_total == 6
            assert fact_included == 4

            # 3. Referential integrity: zero orphan FKs to dim views.
            cur.execute(
                "SELECT COUNT(*) FROM report.v_fact_games f "
                "LEFT JOIN report.v_dim_date d ON d.date_key = f.date_key "
                "WHERE f.date_key IS NOT NULL AND d.date_key IS NULL;"
            )
            assert cur.fetchone()[0] == 0

            cur.execute(
                "SELECT COUNT(*) FROM report.v_fact_games f "
                "LEFT JOIN report.v_dim_opening o ON o.opening_key = f.opening_key "
                "WHERE o.opening_key IS NULL;"
            )
            assert cur.fetchone()[0] == 0

            cur.execute(
                "SELECT COUNT(*) FROM report.v_fact_games f "
                "LEFT JOIN report.v_dim_time_class t ON t.time_class_key = f.time_class_key "
                "WHERE f.time_class_key IS NOT NULL AND t.time_class_key IS NULL;"
            )
            assert cur.fetchone()[0] == 0

            # 4. DST check: 2026-07-01 22:30 UTC -> 2026-07-02 00:30 Oslo (hour 0).
            cur.execute(
                "SELECT date_key, local_hour, time_of_day_bucket, is_latest_in_time_class "
                "FROM report.v_fact_games "
                "WHERE is_report_included = 1 AND player_rating = 1450;"
            )
            dst_row = tuple(cur.fetchone())
            assert dst_row == (20260702, 0, "Night (00-05)", True)

            # 5. Continuous date dimension & weekday accuracy (2026-01-15 -> 2026-07-02 = 169 days).
            cur.execute(
                "SELECT COUNT(*), MIN(calendar_date), MAX(calendar_date) FROM report.v_dim_date;"
            )
            day_cnt, min_d, max_d = cur.fetchone()
            assert min_d == date(2026, 1, 15)
            assert max_d == date(2026, 7, 2)
            assert day_cnt == (max_d - min_d).days + 1

            cur.execute(
                "SELECT weekday_number, weekday_name, is_weekend "
                "FROM report.v_dim_date WHERE date_key = 20260115;"
            )
            # 2026-01-15 is a Thursday (ISO weekday 4)
            assert tuple(cur.fetchone()) == (4, "Thursday", False)

            # 6. Session numbering & previous outcome check.
            cur.execute(
                "SELECT session_id, game_in_session, previous_outcome_in_session, outcome, "
                "o.opening_family, o.is_classified, is_analyzed, mistake_phase "
                "FROM report.v_fact_games f "
                "INNER JOIN report.v_dim_opening o ON o.opening_key = f.opening_key "
                "WHERE f.is_report_included = 1 "
                "ORDER BY f.end_time_oslo ASC;"
            )
            included_rows = [tuple(r) for r in cur.fetchall()]
            assert included_rows == [
                (1, 1, "First in session", "Win", "London System", True, False, None),
                (1, 2, "After Win", "Loss", "Italian Game", True, True, "Middlegame"),
                (1, 3, "After Loss", "Draw", "Other / Unclassified", False, False, None),
                (2, 1, "First in session", "Win", "Queen's Pawn (Zukertort)", True, False, None),
            ]

            # 7. Data quality summary view reconciles inclusions and opening coverage.
            cur.execute(
                "SELECT metric_group, metric_label, game_count "
                "FROM report.v_data_quality ORDER BY metric_group, metric_label;"
            )
            dq = dict(((r[0], r[1]), r[2]) for r in cur.fetchall())
            assert dq[("Inclusion breakdown", "Included")] == 4
            assert dq[("Inclusion breakdown", "Unrated")] == 1
            assert dq[("Inclusion breakdown", "Needs review")] == 1
            assert (
                dq[("Opening classification (report games)", "Classified into named family")] == 3
            )
            assert dq[("Opening classification (report games)", "Other / Unclassified")] == 1
        finally:
            cur.close()


def test_docs_er_diagrams_and_markdown_links_stay_in_sync() -> None:
    """Keep docs/data-model.md ER columns and relative Markdown links aligned with real files."""
    repo_root = Path(__file__).resolve().parent.parent
    all_sql = "\n".join(
        p.read_text(encoding="utf-8")
        for base in (repo_root / "sql", repo_root / "power-bi" / "sql")
        for p in base.rglob("*.sql")
    )
    data_model_doc = (repo_root / "docs" / "data-model.md").read_text(encoding="utf-8")
    er_columns = re.findall(
        r"^\s+(?:bigint|int|nvarchar|date|datetime2|bit|float)\s+([a-z0-9_]+)",
        data_model_doc,
        re.MULTILINE,
    )
    assert er_columns, "Expected ER diagram columns in docs/data-model.md"
    missing_cols = sorted(
        {col for col in er_columns if not re.search(rf"\b{re.escape(col)}\b", all_sql)}
    )
    assert missing_cols == [], f"ER diagram columns missing from SQL DDL/views: {missing_cols}"

    md_paths = [
        repo_root / "README.md",
        repo_root / "web" / "README.md",
        *sorted((repo_root / "docs").glob("*.md")),
        *sorted((repo_root / "power-bi").glob("*.md")),
    ]
    assert len(md_paths) >= 8
    for md_path in md_paths:
        text = md_path.read_text(encoding="utf-8")
        assert r"\$" not in text, f"Found escaped dollar sign in {md_path.name}"
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", text):
            target = match.group(1)
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            resolved = (md_path.parent / target.split("#")[0]).resolve()
            assert resolved.exists(), f"Broken relative link in {md_path.name}: {target}"
