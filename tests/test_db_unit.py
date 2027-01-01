"""Offline unit tests for SqlServerRepository transactions, helpers, and SQL files."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from chess_review.chesscom_client import parse_archive_url
from chess_review.db import (
    SqlServerRepository,
    _extract_database_name,
    _replace_database_name,
    _validate_database_identifier,
    is_localdb_connection,
    redact_connection_string,
)
from chess_review.parser import parse_game
from chess_review.sql_loader import SQL_ROOT, list_sql_files, load_sql
from tests.fixtures import SAMPLE_LOSS_PGN, SAMPLE_WIN_PGN, make_game_payload


class FakeCursor:
    def __init__(self, *, fail_on_call: int | None = None) -> None:
        self.executed: list[tuple[str, Any]] = []
        self.fail_on_call = fail_on_call
        self.closed = False

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))
        if self.fail_on_call is not None and len(self.executed) == self.fail_on_call:
            raise RuntimeError("Simulated SQL error")

    def fetchone(self) -> tuple[Any, ...]:
        return ("INSERT",)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return []

    def close(self) -> None:
        self.closed = True


class FakeConnection:
    def __init__(self, *, fail_on_call: int | None = None) -> None:
        self.autocommit = True
        self.commits = 0
        self.rollbacks = 0
        self.closed = False
        self.last_cursor = FakeCursor(fail_on_call=fail_on_call)

    def cursor(self) -> FakeCursor:
        return self.last_cursor

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1

    def close(self) -> None:
        self.closed = True


def test_initialize_schema_applies_ordered_migrations_and_views_in_one_transaction() -> None:
    conn = FakeConnection()
    repo = SqlServerRepository(conn)

    repo.initialize_schema()

    schema_count = len(list_sql_files("schema"))
    view_count = len(list_sql_files("views"))
    # Two queries find the applied migrations. Each new schema file runs DDL +
    # record_schema_migration, and every view file runs each time.
    assert len(conn.last_cursor.executed) == 2 + schema_count * 2 + view_count
    assert conn.commits == 1
    assert conn.rollbacks == 0


def test_initialize_schema_skips_migrations_that_are_already_applied() -> None:
    conn = FakeConnection()
    conn.last_cursor.fetchall = lambda: [(name,) for name in list_sql_files("schema")]
    SqlServerRepository(conn).initialize_schema()
    assert len(conn.last_cursor.executed) == 2 + len(list_sql_files("views"))


def test_save_archive_and_games_commits_once_for_archive_and_all_games() -> None:
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")
    games = [
        parse_game(
            make_game_payload(url="https://www.chess.com/game/live/100001", pgn=SAMPLE_WIN_PGN),
            player_username="alice_chess",
            archive=archive,
        ),
        parse_game(
            make_game_payload(
                url="https://www.chess.com/game/live/100002",
                white_user="carol_rook",
                white_result="win",
                black_user="alice_chess",
                black_result="resigned",
                pgn=SAMPLE_LOSS_PGN,
            ),
            player_username="alice_chess",
            archive=archive,
        ),
    ]
    conn = FakeConnection()
    repo = SqlServerRepository(conn)

    inserted, updated = repo.save_archive_and_games(
        archive=archive,
        player_username="alice_chess",
        etag='W/"etag-1"',
        fetched_at=datetime(2026, 3, 1, 10, 0, 0),
        raw_game_count=2,
        games=games,
    )

    assert conn.autocommit is False
    assert len(conn.last_cursor.executed) == 3  # 1 archive_sync + 2 games
    assert conn.commits == 1
    assert conn.rollbacks == 0
    assert (inserted, updated) == (2, 0)


def test_save_archive_and_games_rolls_back_on_second_game_failure() -> None:
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")
    games = [
        parse_game(
            make_game_payload(url="https://www.chess.com/game/live/100001", pgn=SAMPLE_WIN_PGN),
            player_username="alice_chess",
            archive=archive,
        ),
        parse_game(
            make_game_payload(url="https://www.chess.com/game/live/100002", pgn=SAMPLE_WIN_PGN),
            player_username="alice_chess",
            archive=archive,
        ),
    ]
    conn = FakeConnection(fail_on_call=3)
    repo = SqlServerRepository(conn)

    with pytest.raises(RuntimeError, match="Simulated SQL error"):
        repo.save_archive_and_games(
            archive=archive,
            player_username="alice_chess",
            etag='W/"etag-1"',
            fetched_at=datetime(2026, 3, 1, 10, 0, 0),
            raw_game_count=2,
            games=games,
        )

    assert conn.commits == 0
    assert conn.rollbacks == 1
    assert conn.last_cursor.closed is True


def test_connection_string_helpers_and_redaction() -> None:
    conn_str = (
        r"Server=(localdb)\MSSQLLocalDB;Database=ChessReview;Trusted_Connection=yes;Encrypt=no"
    )
    assert is_localdb_connection(conn_str) is True
    assert _extract_database_name(conn_str) == "ChessReview"
    assert (
        _replace_database_name(conn_str, "master")
        == r"Server=(localdb)\MSSQLLocalDB;Database=master;Trusted_Connection=yes;Encrypt=no"
    )
    assert _validate_database_identifier("ChessReview_Test") == "ChessReview_Test"
    with pytest.raises(ValueError, match="Unsupported database name"):
        _validate_database_identifier("ChessReview; DROP TABLE games;")

    secret_conn = "Server=demo.database.windows.net;Database=ChessReview;Password=super-secret"
    redacted = redact_connection_string(secret_conn)
    assert "super-secret" not in redacted
    assert "Password=***" in redacted
    assert "Server=demo.database.windows.net" in redacted

    # A password in braces can contain semicolons and escaped braces.
    braces = "Server=demo;Pwd={abc;Database=x}};tail};Encrypt=yes"
    assert redact_connection_string(braces) == "Server=demo;Pwd=***;Encrypt=yes"


def test_all_required_sql_files_load_cleanly() -> None:
    expected_files = [
        "schema/001_initial_schema.sql",
        "schema/002_analysis_and_lichess.sql",
        "views/v_archive_reconciliation.sql",
        "views/v_games_needing_review.sql",
        "views/v_games_pending_analysis.sql",
        "views/v_games_pending_upload.sql",
        "schema/003_sample_versions_and_monitoring.sql",
        "schema/004_backfill_start_time.sql",
        "views/v_current_analyses.sql",
        "views/v_opening_families.sql",
        "views/v_opening_of_game.sql",
        "views/v_sample_candidates.sql",
        "views/v_sync_run_monitor.sql",
        "queries/extend_analysis_sample.sql",
        "queries/get_applied_migrations.sql",
        "queries/get_games_with_outdated_analysis.sql",
        "queries/get_last_run.sql",
        "queries/get_archive_sync.sql",
        "queries/get_existing_game_urls.sql",
        "queries/get_review_reason_summary.sql",
        "queries/list_games_needing_review.sql",
        "queries/get_status_overview.sql",
        "queries/record_schema_migration.sql",
        "queries/record_sending_error.sql",
        "queries/upsert_archive_sync.sql",
        "queries/touch_archive_not_modified.sql",
        "queries/upsert_game.sql",
        "queries/reconcile_player.sql",
        "queries/count_player_games.sql",
        "queries/start_sync_run.sql",
        "queries/finish_sync_run.sql",
        "queries/get_games_pending_analysis.sql",
        "queries/upsert_game_analysis.sql",
        "queries/upsert_lichess_study.sql",
        "queries/get_lichess_studies.sql",
        "queries/get_games_pending_upload.sql",
        "queries/mark_upload_sending.sql",
        "queries/mark_upload_sent.sql",
        "queries/mark_upload_status.sql",
        "queries/get_sent_uploads.sql",
        "queries/get_sending_uploads.sql",
    ]
    for rel_path in expected_files:
        sql = load_sql(rel_path)
        assert len(sql) > 20
        assert (SQL_ROOT / rel_path).is_file()
