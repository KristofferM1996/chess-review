"""Offline tests for Stockfish mistake detection, winning chances, phase, and annotated PGN."""

from __future__ import annotations

import io
from datetime import datetime

import chess
import chess.pgn
import pytest

from chess_review.analyzer import (
    PositionEval,
    analyze_game,
    build_annotated_pgn,
    build_chapter_name,
    classify_game_phase,
    run_analysis_parallel,
    winning_chance_percent,
)
from chess_review.lichess_client import extract_chesscom_urls
from chess_review.models import GameAnalysisResult, PendingAnalysisGame

CLOCKED_LOSS_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.02.10"]
[White "alice_chess"]
[Black "carol_rook"]
[Result "0-1"]
[ECO "C20"]

1. e4 {[%clk 0:09:58.5]} e5 {[%clk 0:09:59.0]} 2. Qh5 {[%clk 0:09:40.0]} Nc6 {[%clk 0:09:50.0]}
3. g4 {[%clk 0:09:12.4]} Nf6 {[%clk 0:09:42.0]} 0-1
"""


class ScriptedEvaluator:
    """Deterministic PositionEvaluator returning scripted evals by ply index."""

    def __init__(self, evals_by_ply: dict[int, PositionEval]) -> None:
        self._evals = evals_by_ply
        self.calls = 0

    @property
    def engine_name(self) -> str:
        return "FakeStockfish 19"

    def evaluate(self, board: chess.Board) -> PositionEval:
        self.calls += 1
        ply = len(board.move_stack)
        return self._evals[ply]


def test_winning_chance_curve_ignores_swings_inside_decided_positions() -> None:
    assert winning_chance_percent(0, None) == 50.0
    assert winning_chance_percent(10000, 3) == 100.0
    assert winning_chance_percent(10000, 0) == 100.0
    assert winning_chance_percent(-10000, 0) == 0.0
    assert winning_chance_percent(-10000, -2) == 0.0
    # +9.00 -> +6.50 is a 250 cp drop, but win chance stays > 91% (< 6% drop).
    assert winning_chance_percent(900, None) - winning_chance_percent(650, None) < 6.0
    # +0.50 -> -1.50 is a 200 cp drop around equality (~18% win-chance drop).
    assert winning_chance_percent(50, None) - winning_chance_percent(-150, None) > 15.0


def test_analyze_game_finds_first_major_mistake_with_clock_phase_pv_and_fen() -> None:
    game = PendingAnalysisGame(
        game_url="https://www.chess.com/game/live/200001",
        player_username="alice_chess",
        player_color="white",
        end_time_utc=datetime(2026, 2, 10, 18, 0, 0),
        opening_name="Kings Pawn Game",
        eco_code="C20",
        time_class="rapid",
        ply_count=6,
        pgn=CLOCKED_LOSS_PGN,
    )
    evaluator = ScriptedEvaluator(
        {
            0: PositionEval(score_white_cp=25, mate_white=None, best_move_uci="e2e4"),
            1: PositionEval(score_white_cp=25, mate_white=None, best_move_uci="e7e5"),
            2: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="g1f3"),
            3: PositionEval(score_white_cp=-30, mate_white=None, best_move_uci="b8c6"),
            4: PositionEval(
                score_white_cp=-10,
                mate_white=None,
                best_move_uci="f1c4",
                pv_uci=("f1c4", "g8f6", "h5f7"),
            ),
            # Move 3. g4 drops from -10 cp to -320 cp -> 310 cp loss and > 24% win-chance drop!
            5: PositionEval(score_white_cp=-320, mate_white=None, best_move_uci="g8f6"),
        }
    )

    result = analyze_game(
        game,
        evaluator,
        depth=14,
        blunder_threshold_cp=200,
        analyzed_at=datetime(2026, 2, 11, 10, 0, 0),
    )

    assert result.analysis_status == "mistake_found"
    assert result.mistake_ply == 5
    assert result.mistake_move_number == 3
    assert result.mistake_san == "g4"
    assert result.mistake_uci == "g2g4"
    assert result.best_move_san == "Bc4"
    assert result.best_move_uci == "f1c4"
    assert result.best_line_san == "3.Bc4 Nf6 4.Qxf7#"
    assert result.best_line_uci == "f1c4 g8f6 h5f7"
    assert result.eval_before_cp == -10
    assert result.eval_after_cp == -320
    assert result.cp_loss == 310
    assert result.win_chance_drop is not None
    assert result.win_chance_drop > 20.0
    assert result.game_phase == "opening"
    assert result.clock_remaining_seconds == 552.4
    assert result.mistake_fen is not None
    assert result.comment_text is not None
    assert "3.g4" in result.comment_text
    assert "Better: 3.Bc4 Nf6 4.Qxf7#" in result.comment_text
    assert "Clock: 9:12" in result.comment_text


def test_analyze_game_skips_winning_cp_drop_and_finds_real_blunder_later() -> None:
    game = PendingAnalysisGame(
        game_url="https://www.chess.com/game/live/200010",
        player_username="alice_chess",
        player_color="white",
        end_time_utc=datetime(2026, 2, 10, 18, 0, 0),
        opening_name="Kings Pawn Game",
        eco_code="C20",
        time_class="rapid",
        ply_count=6,
        pgn=CLOCKED_LOSS_PGN,
    )
    evaluator = ScriptedEvaluator(
        {
            0: PositionEval(score_white_cp=900, mate_white=None, best_move_uci="d2d4"),
            # Move 1 drops +900 -> +650 (250 cp drop, still completely winning -> NOT a blunder)
            1: PositionEval(score_white_cp=650, mate_white=None, best_move_uci="e7e5"),
            2: PositionEval(score_white_cp=650, mate_white=None, best_move_uci="g1f3"),
            # Move 2 drops +650 -> -150 (real blunder turning a win into a loss!)
            3: PositionEval(score_white_cp=-150, mate_white=None, best_move_uci="b8c6"),
        }
    )

    result = analyze_game(game, evaluator, depth=14, blunder_threshold_cp=200)

    assert result.analysis_status == "mistake_found"
    assert result.mistake_ply == 3
    assert result.mistake_move_number == 2
    assert result.mistake_san == "Qh5"


def test_analyze_game_catches_mate_blunder_for_black() -> None:
    pgn = """[Event "Live Chess"]
[White "carol_rook"]
[Black "alice_chess"]
[Result "1-0"]

1. e4 e5 2. Qh5 g6 3. Qxe5+ 1-0
"""
    game = PendingAnalysisGame(
        game_url="https://www.chess.com/game/live/200002",
        player_username="alice_chess",
        player_color="black",
        end_time_utc=datetime(2026, 2, 10, 18, 0, 0),
        opening_name="Kings Pawn Game",
        eco_code="C20",
        time_class="blitz",
        ply_count=5,
        pgn=pgn,
    )
    evaluator = ScriptedEvaluator(
        {
            1: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="e7e5"),
            2: PositionEval(score_white_cp=25, mate_white=None, best_move_uci="g1f3"),
            3: PositionEval(score_white_cp=-15, mate_white=None, best_move_uci="b8c6"),
            4: PositionEval(score_white_cp=10000, mate_white=3, best_move_uci="h5e5"),
        }
    )

    result = analyze_game(game, evaluator, depth=14, blunder_threshold_cp=200)

    assert result.analysis_status == "mistake_found"
    assert result.mistake_ply == 4
    assert result.mistake_move_number == 2
    assert result.mistake_san == "g6"
    assert result.best_move_san == "Nc6"
    assert result.eval_after_text == "#-3"
    assert result.comment_text is not None
    assert "2...g6" in result.comment_text
    assert "allows forced mate" in result.comment_text
    assert "100." not in result.comment_text


def test_analyze_game_does_not_flag_when_no_single_move_crosses_threshold() -> None:
    pgn = '[Result "0-1"]\n\n1. e4 e5 2. Nf3 Nc6 0-1'
    game = PendingAnalysisGame(
        game_url="https://www.chess.com/game/live/200003",
        player_username="alice_chess",
        player_color="white",
        end_time_utc=None,
        opening_name=None,
        eco_code=None,
        time_class="rapid",
        ply_count=4,
        pgn=pgn,
    )
    evaluator = ScriptedEvaluator(
        {
            0: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="e2e4"),
            1: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="e7e5"),
            2: PositionEval(score_white_cp=15, mate_white=None, best_move_uci="g1f3"),
            3: PositionEval(score_white_cp=10, mate_white=None, best_move_uci="b8c6"),
        }
    )

    result = analyze_game(game, evaluator, depth=12, blunder_threshold_cp=200)

    assert result.analysis_status == "no_major_mistake"
    assert result.mistake_ply is None
    assert result.comment_text is None


def test_analyze_game_flags_invalid_player_color_as_needs_review() -> None:
    game = PendingAnalysisGame(
        game_url="https://www.chess.com/game/live/200009",
        player_username="alice_chess",
        player_color="unknown",
        end_time_utc=None,
        opening_name=None,
        eco_code=None,
        time_class="rapid",
        ply_count=4,
        pgn=CLOCKED_LOSS_PGN,
    )
    result = analyze_game(game, ScriptedEvaluator({}), depth=12)
    assert result.analysis_status == "needs_review"
    assert result.analysis_note is not None
    assert "player_color" in result.analysis_note


def test_classify_game_phase_distinguishes_opening_middlegame_and_endgame() -> None:
    start_board = chess.Board()
    assert classify_game_phase(start_board, fullmove_number=5) == "opening"
    assert classify_game_phase(start_board, fullmove_number=15) == "middlegame"

    endgame_board = chess.Board("4k3/8/8/8/8/8/4P3/4K2R w K - 0 35")
    assert classify_game_phase(endgame_board, fullmove_number=35) == "endgame"


def test_build_annotated_pgn_embeds_url_comment_and_multi_move_pv_variation() -> None:
    chapter_name, annotated_pgn = build_annotated_pgn(
        raw_pgn=CLOCKED_LOSS_PGN,
        game_url="https://www.chess.com/game/live/200001",
        player_color="white",
        mistake_ply=5,
        mistake_move_number=3,
        mistake_san="g4",
        best_move_san="Bc4",
        best_move_uci="f1c4",
        best_line_uci="f1c4 g8f6 h5f7",
        comment_text="First major mistake (opening): 3.g4 drops eval. Better: 3.Bc4 Nf6 4.Qxf7#.",
        opening_name="Kings Pawn Game",
        end_time_utc=datetime(2026, 2, 10, 18, 0, 0),
    )

    assert chapter_name == "2026-02-10 | Kings Pawn Game | 3.g4?"
    parsed = chess.pgn.read_game(io.StringIO(annotated_pgn))
    assert parsed is not None
    assert not parsed.errors
    assert parsed.headers["Link"] == "https://www.chess.com/game/live/200001"
    assert "https://www.chess.com/game/live/200001" in parsed.comment
    assert extract_chesscom_urls(parsed) == ("https://www.chess.com/game/live/200001",)

    nodes = list(parsed.mainline())
    mistake_node = nodes[4]
    assert "First major mistake" in mistake_node.comment
    # Preserves original Chess.com move clock timestamps ([%clk ...]) for Lichess study display
    assert nodes[0].clock() == 598.5
    assert mistake_node.clock() == 552.4
    parent_before_mistake = nodes[3]
    assert len(parent_before_mistake.variations) == 2
    alt_line_moves = [m.uci() for m in parent_before_mistake.variations[1].mainline_moves()]
    assert [parent_before_mistake.variations[1].move.uci(), *alt_line_moves] == [
        "f1c4",
        "g8f6",
        "h5f7",
    ]


def test_build_chapter_name_respects_100_char_lichess_limit() -> None:
    long_opening = "Very Long Classical Opening Name With Multiple Subvariations " * 3
    title = build_chapter_name(
        end_time_utc=datetime(2026, 2, 10, 18, 0, 0),
        opening_name=long_opening,
        mistake_move_number=24,
        player_color="black",
        mistake_san="Qxd4+",
    )
    assert len(title) <= 100
    assert title.endswith("| 24...Qxd4+?")


def test_run_analysis_parallel_persists_all_games_safely() -> None:
    from contextlib import contextmanager

    class _FakeAnalysisRepo:
        def __init__(self, pending: list[PendingAnalysisGame]) -> None:
            self.pending = pending
            self.analyses: dict[str, GameAnalysisResult] = {}
            self.stratified_seen = False
            self.sample_size: int | None = None

        def extend_analysis_sample(
            self, player_username: str, sample_size: int, selected_at: datetime
        ) -> None:
            self.sample_size = sample_size

        def get_games_pending_analysis(
            self,
            player_username: str,
            *,
            limit: int = 10,
            game_url: str | None = None,
            stratified: bool = False,
            outcome: str | None = "loss",
            outdated_for: object = None,
        ) -> list[PendingAnalysisGame]:
            self.stratified_seen = stratified
            return [g for g in self.pending if g.player_username == player_username][:limit]

        def save_game_analysis(self, result: GameAnalysisResult) -> None:
            self.analyses[result.game_url] = result

    pending = [
        PendingAnalysisGame(
            game_url=f"https://www.chess.com/game/live/30000{i}",
            player_username="alice_chess",
            player_color="white",
            end_time_utc=datetime(2026, 2, 10, 18, i, 0),
            opening_name="Kings Pawn Game",
            eco_code="C20",
            time_class="rapid" if i % 2 == 0 else "blitz",
            ply_count=6,
            pgn=CLOCKED_LOSS_PGN,
        )
        for i in range(4)
    ]
    repo = _FakeAnalysisRepo(pending)

    @contextmanager
    def factory():
        yield ScriptedEvaluator(
            {
                0: PositionEval(score_white_cp=25, mate_white=None, best_move_uci="e2e4"),
                1: PositionEval(score_white_cp=25, mate_white=None, best_move_uci="e7e5"),
                2: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="g1f3"),
                3: PositionEval(score_white_cp=-30, mate_white=None, best_move_uci="b8c6"),
                4: PositionEval(
                    score_white_cp=-10,
                    mate_white=None,
                    best_move_uci="f1c4",
                    pv_uci=("f1c4", "g8f6", "h5f7"),
                ),
                5: PositionEval(score_white_cp=-320, mate_white=None, best_move_uci="g8f6"),
            }
        )

    summary = run_analysis_parallel(
        repo=repo,
        evaluator_factory=factory,
        player_username="alice_chess",
        depth=12,
        limit=4,
        workers=2,
        stratified=True,
        dry_run=False,
    )

    assert repo.stratified_seen is True
    assert repo.sample_size == 4
    assert summary.games_analyzed == 4
    assert summary.mistakes_found == 4
    assert len(repo.analyses) == 4


def test_parallel_workers_stop_after_an_error() -> None:
    import threading
    from contextlib import contextmanager

    games = [
        PendingAnalysisGame(
            game_url=f"https://www.chess.com/game/live/4000{i:02d}",
            player_username="alice_chess",
            player_color="white",
            end_time_utc=None,
            opening_name=None,
            eco_code=None,
            time_class="rapid",
            ply_count=6,
            pgn=CLOCKED_LOSS_PGN,
        )
        for i in range(50)
    ]
    started = []
    failed = threading.Event()

    class _Repo:
        def get_games_pending_analysis(self, *_: object, **__: object) -> list[PendingAnalysisGame]:
            return games

        def save_game_analysis(self, result: GameAnalysisResult) -> None:
            failed.set()
            raise RuntimeError("database is gone")

    class _Evaluator:
        engine_name = "fake"

        def evaluate(self, board: chess.Board) -> PositionEval:
            if board.ply() == 0:
                started.append(1)
                # Keep the other workers busy until the error has happened.
                if len(started) > 1:
                    failed.wait(5)
            return PositionEval(score_white_cp=0, mate_white=None, best_move_uci="a2a3")

    @contextmanager
    def factory():
        yield _Evaluator()

    with pytest.raises(RuntimeError, match="database is gone"):
        run_analysis_parallel(_Repo(), factory, "alice_chess", workers=3)
    assert len(started) < 25


def test_annotated_pgn_keeps_a_custom_start_position() -> None:
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    _, pgn = build_annotated_pgn(
        raw_pgn=f'[SetUp "1"]\n[FEN "{fen}"]\n[Result "0-1"]\n\n1. e4 Kd7 0-1',
        game_url="https://www.chess.com/game/live/1",
        player_color="white",
        mistake_ply=1,
        mistake_move_number=1,
        mistake_san="e4",
        best_move_san="e3",
        best_move_uci="e2e3",
        comment_text="Test.",
        opening_name=None,
        end_time_utc=None,
    )
    game = chess.pgn.read_game(io.StringIO(pgn))
    assert game is not None
    assert not game.errors
    assert game.board().fen() == fen
    assert [m.uci() for m in game.mainline_moves()] == ["e2e4", "e8d7"]
