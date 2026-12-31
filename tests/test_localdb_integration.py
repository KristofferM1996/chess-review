"""Integration tests against a real local SQL Server LocalDB test database.

Skipped automatically unless LOCALDB_TEST_CONNECTION_STRING is set, so `pytest`
runs completely offline in CI and on machines without LocalDB.
"""

from __future__ import annotations

import os
from datetime import datetime

import httpx
import mssql_python
import pytest

from chess_review.analyzer import PositionEval, run_analysis
from chess_review.chesscom_client import ChessComClient, parse_archive_url
from chess_review.db import SqlServerRepository
from chess_review.lichess_client import LichessClient
from chess_review.models import ParsedGame
from chess_review.parser import parse_game
from chess_review.publisher import run_publish
from chess_review.sync import run_sync
from tests.fixtures import SAMPLE_LOSS_PGN, SAMPLE_WIN_PGN, make_game_payload
from tests.test_analyzer import ScriptedEvaluator
from tests.test_publisher import StatefulFakeLichessServer

pytestmark = pytest.mark.localdb


def _test_connection_string() -> str:
    conn_str = os.environ.get("LOCALDB_TEST_CONNECTION_STRING", "").strip()
    if not conn_str:
        pytest.skip("Set LOCALDB_TEST_CONNECTION_STRING to run LocalDB integration tests.")
    return conn_str


def _reset_tables(repo: SqlServerRepository) -> None:
    cursor = repo._conn.cursor()
    try:
        cursor.execute("DELETE FROM dbo.lichess_uploads;")
        cursor.execute("DELETE FROM dbo.lichess_studies;")
        cursor.execute("DELETE FROM dbo.game_analyses;")
        cursor.execute("DELETE FROM dbo.games;")
        cursor.execute("DELETE FROM dbo.archive_sync;")
        cursor.execute("DELETE FROM dbo.sync_runs;")
        repo._conn.commit()
    finally:
        cursor.close()


def test_localdb_schema_idempotent_two_runs_review_views_and_long_pgn() -> None:
    conn_str = _test_connection_string()
    long_comment = " ".join(["comment"] * 800)  # > 5000 chars to verify NVARCHAR(MAX)
    long_pgn = SAMPLE_WIN_PGN.replace("1. e4", f"1. e4 {{{long_comment}}}")

    games_payload = [
        make_game_payload(url="https://www.chess.com/game/live/900001", pgn=long_pgn),
        make_game_payload(
            url="https://www.chess.com/game/live/900002",
            white_user="carol_rook",
            white_result="win",
            black_user="alice_chess",
            black_result="checkmated",
            pgn=SAMPLE_LOSS_PGN,
        ),
        make_game_payload(
            url="https://www.chess.com/game/live/900003",
            white_user="alice_chess",
            white_result="aborted",
            black_user="bob_knight",
            black_result="aborted",
            pgn='[Event "Live"]\n[Result "*"]\n\n*',
        ),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/games/archives"):
            return httpx.Response(
                200,
                json={"archives": ["https://api.chess.com/pub/player/alice_chess/games/2026/01"]},
            )
        if request.headers.get("if-none-match") == 'W/"test-etag"':
            return httpx.Response(304, headers={"ETag": 'W/"test-etag"'})
        return httpx.Response(200, json={"games": games_payload}, headers={"ETag": 'W/"test-etag"'})

    with SqlServerRepository.connect(conn_str, create_localdb_if_missing=True) as repo:
        repo.initialize_schema()
        repo.initialize_schema()
        _reset_tables(repo)

        fixed_time = datetime(2026, 3, 1, 12, 0, 0)
        with ChessComClient(transport=httpx.MockTransport(handler), sleep_fn=lambda _: None) as cli:
            first = run_sync(cli, repo, "alice_chess", clock=lambda: fixed_time)
            second = run_sync(cli, repo, "alice_chess", clock=lambda: fixed_time)
            third = run_sync(cli, repo, "alice_chess", ignore_etag=True, clock=lambda: fixed_time)
            dry = run_sync(
                cli,
                repo,
                "alice_chess",
                dry_run=True,
                ignore_etag=True,
                clock=lambda: fixed_time,
            )

        assert first.games_inserted == 3
        assert first.total_games_in_db == 3
        assert first.total_needs_review_in_db == 1
        assert first.discrepancy_count == 0
        assert len(first.review_reasons_in_db) == 1

        assert second.archives_not_modified == 1
        assert second.total_games_in_db == 3
        assert second.discrepancy_count == 0

        assert third.games_inserted == 0
        assert third.games_updated == 3
        assert third.total_games_in_db == 3
        assert third.discrepancy_count == 0

        assert dry.dry_run_existing_count == 3
        assert len(dry.dry_run_new_games) == 0

        flagged = repo.list_games_needing_review("alice_chess")
        assert len(flagged) == 1
        assert flagged[0].game_url == "https://www.chess.com/game/live/900003"


def test_localdb_transaction_rollback_keeps_archive_and_games_atomic() -> None:
    conn_str = _test_connection_string()
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")
    valid_game = parse_game(
        make_game_payload(url="https://www.chess.com/game/live/900010", pgn=SAMPLE_WIN_PGN),
        player_username="alice_chess",
        archive=archive,
    )
    invalid_game = ParsedGame(
        **{
            **valid_game.__dict__,
            "game_url": "https://www.chess.com/game/live/900011",
            "needs_review": True,
            "review_reason": None,
        }
    )

    with SqlServerRepository.connect(conn_str, create_localdb_if_missing=True) as repo:
        repo.initialize_schema()
        _reset_tables(repo)

        with pytest.raises(mssql_python.Error):
            repo.save_archive_and_games(
                archive=archive,
                player_username="alice_chess",
                etag='W/"rollback-test"',
                fetched_at=datetime(2026, 3, 1, 12, 0, 0),
                raw_game_count=2,
                games=[valid_game, invalid_game],
            )

        assert repo.get_archive_sync_map("alice_chess") == {}
        assert repo.count_player_games("alice_chess").total_games == 0


def test_localdb_milestone2_analyze_and_lost_response_publish_flow() -> None:
    conn_str = _test_connection_string()
    loss_payload = make_game_payload(
        url="https://www.chess.com/game/live/900020",
        white_user="carol_rook",
        white_result="win",
        black_user="alice_chess",
        black_result="checkmated",
        pgn=SAMPLE_LOSS_PGN,
    )

    def chesscom_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/games/archives"):
            return httpx.Response(
                200,
                json={"archives": ["https://api.chess.com/pub/player/alice_chess/games/2026/01"]},
            )
        return httpx.Response(200, json={"games": [loss_payload]})

    evaluator = ScriptedEvaluator(
        {
            1: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="c7c5"),
            2: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="g1f3"),
            3: PositionEval(score_white_cp=15, mate_white=None, best_move_uci="b8c6"),
            # Black's 2...d6 drops from -15 to -275 (260 cp loss for Black)
            4: PositionEval(score_white_cp=275, mate_white=None, best_move_uci="d2d4"),
        }
    )
    server = StatefulFakeLichessServer(
        {"Study001": []},
        drop_response_after_create_on_post=1,
    )
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with SqlServerRepository.connect(conn_str, create_localdb_if_missing=True) as repo:
        repo.initialize_schema()
        _reset_tables(repo)

        with ChessComClient(
            transport=httpx.MockTransport(chesscom_handler), sleep_fn=lambda _: None
        ) as cc:
            run_sync(cc, repo, "alice_chess", clock=lambda: fixed_time)

        analysis_summary = run_analysis(
            repo=repo,
            evaluator=evaluator,
            player_username="alice_chess",
            depth=14,
            blunder_threshold_cp=200,
            limit=1,
            clock=lambda: fixed_time,
        )
        assert analysis_summary.games_analyzed == 1
        assert analysis_summary.mistakes_found == 1

        # Second analysis run must find 0 pending games (idempotent).
        second_analysis = run_analysis(
            repo=repo,
            evaluator=evaluator,
            player_username="alice_chess",
            limit=1,
            clock=lambda: fixed_time,
        )
        assert second_analysis.games_analyzed == 0

        # Publish with dropped POST response -> recovers via read-back with 1 chapter total!
        with LichessClient(
            "lip_fake_token",
            transport=httpx.MockTransport(server.handler),
            sleep_fn=lambda _: None,
        ) as lichess:
            pub_summary = run_publish(
                repo=repo,
                client=lichess,
                player_username="alice_chess",
                study_ids=("Study001",),
                limit=1,
                sleep_fn=lambda _: None,
                clock=lambda: fixed_time,
            )

        assert server.post_count == 1
        assert len(server.studies["Study001"]) == 1
        assert pub_summary.games_recovered_from_study == 1
        assert pub_summary.discrepancies == []
        assert len(repo.get_sent_uploads("alice_chess")) == 1
        assert repo.get_sending_uploads("alice_chess") == []

        status = repo.get_status_overview("alice_chess")
        assert status.total_games == 1
        assert status.analyzed_games == 1
        assert status.mistakes_found == 1
        assert status.uploads_sent == 1
        assert status.pending_upload == 0
