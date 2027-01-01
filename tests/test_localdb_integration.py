"""Integration tests against a real local SQL Server LocalDB test database.

Skipped automatically unless LOCALDB_TEST_CONNECTION_STRING is set, so `pytest`
runs completely offline in CI and on machines without LocalDB.
"""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime, timedelta

import httpx
import mssql_python
import pytest

from chess_review.analyzer import PositionEval, run_analysis
from chess_review.chesscom_client import ChessComClient, parse_archive_url
from chess_review.db import SqlServerRepository
from chess_review.lichess_client import LichessClient
from chess_review.models import AnalysisSettings, ParsedGame, SyncSummary
from chess_review.parser import parse_game
from chess_review.publisher import run_publish
from chess_review.sql_loader import load_sql
from chess_review.sync import record_run_result, run_sync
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
        cursor.execute("DELETE FROM dbo.analysis_sample;")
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


ARCHIVE = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")
NOW = datetime(2026, 3, 1, 12, 0, 0)


def _loss(number: int, **overrides: object) -> ParsedGame:
    payload = make_game_payload(
        url=f"https://www.chess.com/game/live/{number}",
        white_user="carol_rook",
        white_result="win",
        black_user="alice_chess",
        black_result="checkmated",
        pgn=SAMPLE_LOSS_PGN,
        **overrides,  # type: ignore[arg-type]
    )
    return parse_game(payload, player_username="alice_chess", archive=ARCHIVE)


def _save(repo: SqlServerRepository, games: list[ParsedGame], at: datetime = NOW) -> None:
    repo.save_archive_and_games(ARCHIVE, "alice_chess", None, at, len(games), games)


def _even_game() -> ScriptedEvaluator:
    return ScriptedEvaluator({ply: PositionEval(0, None, "a2a3") for ply in range(20)})


def _pending(repo: SqlServerRepository, **kwargs: object) -> list[str]:
    games = repo.get_games_pending_analysis("alice_chess", limit=100, **kwargs)  # type: ignore[arg-type]
    return [game.game_url for game in games]


def test_localdb_changed_moves_make_the_game_pending_again() -> None:
    with SqlServerRepository.connect(
        _test_connection_string(), create_localdb_if_missing=True
    ) as r:
        r.initialize_schema()
        _reset_tables(r)
        game = _loss(910001)
        _save(r, [game])
        run_analysis(r, _even_game(), "alice_chess", clock=lambda: NOW)
        assert _pending(r) == []

        # The same game again is not a change.
        _save(r, [game], NOW + timedelta(days=1))
        assert _pending(r) == []

        # Only the case is different, but "bxc4" and "Bxc4" are different moves.
        assert game.pgn is not None
        changed = replace(game, pgn=game.pgn.replace("d6", "D6"))
        _save(r, [changed], NOW + timedelta(days=2))
        assert _pending(r) == [game.game_url]
        assert r.get_status_overview("alice_chess").analyzed_games == 0

        run_analysis(r, _even_game(), "alice_chess", clock=lambda: NOW + timedelta(days=3))
        assert _pending(r) == []


def test_localdb_sample_is_proportional_stable_and_separate_from_new_analyses() -> None:
    with SqlServerRepository.connect(
        _test_connection_string(), create_localdb_if_missing=True
    ) as r:
        r.initialize_schema()
        _reset_tables(r)
        rapid = [_loss(920000 + i) for i in range(30)]
        blitz = [_loss(920100 + i, time_class="blitz", time_control="180") for i in range(10)]
        _save(r, rapid + blitz)

        planned = _pending(r, stratified=True)[:8]
        r.extend_analysis_sample("alice_chess", 8, NOW)
        sample = [row[0] for row in r.fetch_all("SELECT game_url FROM dbo.analysis_sample;")]
        assert sorted(sample) == sorted(planned)
        assert sum(url in {g.game_url for g in rapid} for url in sample) == 6

        # New games do not change who is in the sample, and asking again adds nothing.
        _save(r, [*rapid, *blitz, *(_loss(930000 + i) for i in range(50))])
        r.extend_analysis_sample("alice_chess", 8, NOW)
        again = [row[0] for row in r.fetch_all("SELECT game_url FROM dbo.analysis_sample;")]
        assert sorted(again) == sorted(sample)

        r.extend_analysis_sample("alice_chess", 12, NOW)
        ranks = r.fetch_all("SELECT sample_rank FROM dbo.analysis_sample ORDER BY sample_rank;")
        assert ranks == [(rank,) for rank in range(1, 13)]


def test_localdb_outcome_and_outdated_settings_select_the_right_games() -> None:
    with SqlServerRepository.connect(
        _test_connection_string(), create_localdb_if_missing=True
    ) as r:
        r.initialize_schema()
        _reset_tables(r)
        win = parse_game(
            make_game_payload(url="https://www.chess.com/game/live/940002"),
            player_username="alice_chess",
            archive=ARCHIVE,
        )
        loss = _loss(940001)
        _save(r, [loss, win])
        assert _pending(r) == [loss.game_url]
        assert _pending(r, outcome="win") == [win.game_url]
        assert sorted(_pending(r, outcome=None)) == [loss.game_url, win.game_url]

        run_analysis(r, _even_game(), "alice_chess", depth=12, clock=lambda: NOW)
        current = AnalysisSettings("FakeStockfish 19", depth=12, blunder_threshold_cp=200)
        assert _pending(r, outdated_for=current) == []
        for changed in (
            replace(current, depth=14),
            replace(current, engine_name="Stockfish 20"),
            replace(current, version=99),
        ):
            assert _pending(r, outdated_for=changed) == [loss.game_url]


def test_localdb_stopped_runs_are_closed_and_monitoring_is_filled() -> None:
    with SqlServerRepository.connect(
        _test_connection_string(), create_localdb_if_missing=True
    ) as r:
        r.initialize_schema()
        _reset_tables(r)
        _save(r, [_loss(950001)])
        r.start_sync_run("alice_chess", NOW, dry_run=False)
        second = r.start_sync_run("alice_chess", NOW + timedelta(days=1), dry_run=False)
        rows = r.fetch_all("SELECT status, error_message FROM dbo.sync_runs ORDER BY run_id;")
        assert rows == [("failed", "The run stopped without finishing."), ("running", None)]

        summary = SyncSummary(player_username="alice_chess", dry_run=False)
        record_run_result(r, second, summary, finished_at=NOW + timedelta(days=1, seconds=40))
        last = r.get_last_run("alice_chess")
        assert last is not None
        assert (last.status, last.duration_seconds, last.max_gb_seconds) == ("completed", 40, 60)
        assert (last.analyses_failed, last.pending_analysis, last.pending_upload) == (0, 1, 0)


def test_localdb_start_time_is_read_from_old_pgns() -> None:
    with SqlServerRepository.connect(
        _test_connection_string(), create_localdb_if_missing=True
    ) as r:
        r.initialize_schema()
        _reset_tables(r)
        headers = '[UTCDate "2026.01.15"]\n[UTCTime "10:40:05"]\n'
        game = _loss(960001)
        _save(r, [replace(game, pgn=headers + str(game.pgn)), _loss(960002)])
        cursor = r._conn.cursor()
        cursor.execute(load_sql("schema/004_backfill_start_time.sql"))
        cursor.close()
        rows = r.fetch_all("SELECT start_time_utc FROM dbo.games ORDER BY game_url;")
        assert rows == [(datetime(2026, 1, 15, 10, 40, 5),), (None,)]
