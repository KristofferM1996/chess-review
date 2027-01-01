"""Offline unit tests for anonymized practice puzzle export (Milestone 5)."""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path

import chess
import pytest

from chess_review.analyzer import PositionEval
from chess_review.models import PracticePuzzleCandidate
from chess_review.puzzles import (
    build_practice_puzzles,
    deepen_puzzle,
    extract_previous_move_uci,
    select_puzzles,
    valid_puzzles,
    write_practice_puzzles_json,
)


def _make_candidate(
    *,
    idx: int,
    phase: str = "opening",
    opening: str = "Italian Game",
    color: str = "black",
    fen: str = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
    mistake_uci: str = "h7h6",
    mistake_san: str = "h6",
    best_uci: str = "g8f6",
    best_san: str = "Nf6",
    best_line_uci: str = "g8f6 d2d3 f8c5",
    best_line_san: str = "3...Nf6 4.d3 Bc5",
    mistake_ply: int = 6,
    pgn: str | None = "1. e4 e5 2. Nf3 Nc6 3. Bc4 h6 0-1",
) -> PracticePuzzleCandidate:
    return PracticePuzzleCandidate(
        game_url=f"https://www.chess.com/game/live/9900{idx}",
        player_color=color,
        time_class="rapid",
        opening_family=opening,
        game_phase=phase,
        mistake_ply=mistake_ply,
        mistake_move_number=(mistake_ply + 1) // 2,
        mistake_san=mistake_san,
        mistake_uci=mistake_uci,
        best_move_san=best_san,
        best_move_uci=best_uci,
        best_line_san=best_line_san,
        best_line_uci=best_line_uci,
        eval_before_text="+0.15",
        eval_after_text="+2.40",
        cp_loss=225,
        win_chance_drop=24.3,
        clock_remaining_seconds=540.0,
        mistake_fen=fen,
        pgn=pgn,
    )


def test_extract_previous_move_uci_reads_move_before_mistake() -> None:
    pgn = '[Event "Test"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 h6 *'
    assert extract_previous_move_uci(pgn, mistake_ply=6) == "f1c4"
    assert extract_previous_move_uci(pgn, mistake_ply=1) is None
    assert extract_previous_move_uci(None, mistake_ply=6) is None


def test_build_practice_puzzles_validates_legality_and_strips_pii(tmp_path: Path) -> None:
    valid_opening = _make_candidate(idx=1, phase="opening", opening="Italian Game")
    valid_endgame = _make_candidate(
        idx=2,
        phase="endgame",
        opening="London System",
        color="white",
        fen="6k1/5ppp/8/8/8/5Q2/5PPP/6K1 w - - 0 35",
        mistake_uci="g1h1",
        mistake_san="Kh1",
        best_uci="f3a8",
        best_san="Qa8#",
        best_line_uci="f3a8",
        best_line_san="35.Qa8#",
        mistake_ply=69,
        pgn=None,
    )
    illegal_move = _make_candidate(
        idx=3,
        fen="rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
        mistake_uci="a1a8",  # illegal
        best_uci="e7e5",
    )

    puzzles = select_puzzles(valid_puzzles([valid_opening, valid_endgame, illegal_move]), limit=10)
    assert len(puzzles) == 2
    assert {p.phase for p in puzzles} == {"Opening", "Endgame"}

    # The ID follows the position, so progress saved in the browser survives a new export.
    alone = valid_puzzles([valid_endgame])[0]
    assert alone.id in {p.id for p in puzzles}
    assert len({p.id for p in puzzles}) == 2

    for puzzle in puzzles:
        board = chess.Board(puzzle.fen)
        assert chess.Move.from_uci(puzzle.bestMoveUci) in board.legal_moves
        assert chess.Move.from_uci(puzzle.mistakeUci) in board.legal_moves

    out = write_practice_puzzles_json(puzzles, tmp_path / "puzzles.json", engine="Fake (depth 9)")
    raw = out.read_text(encoding="utf-8")
    assert "chess.com" not in raw
    assert "9900" not in raw
    parsed = json.loads(raw)
    assert parsed["schemaVersion"] == 2
    assert parsed["engine"] == "Fake (depth 9)"
    assert parsed["puzzleCount"] == 2
    assert parsed["puzzles"][0]["previousMoveUci"] == "f1c4"


def test_select_puzzles_rejects_non_positive_limit() -> None:
    with pytest.raises(ValueError, match="positive integer"):
        select_puzzles([], limit=0)


def test_exported_web_puzzles_json_is_legal_diverse_and_privacy_clean() -> None:
    puzzles_file = Path(__file__).resolve().parent.parent / "web" / "public" / "puzzles.json"
    if not puzzles_file.is_file():
        pytest.skip("web/public/puzzles.json not exported yet")

    raw = puzzles_file.read_text(encoding="utf-8")
    lowered = raw.lower()
    for forbidden in ("chess.com", "lichess", "c:\\users\\", "lip_"):
        assert forbidden not in lowered

    data = json.loads(raw)
    assert data["schemaVersion"] == 2
    puzzles = data["puzzles"]
    assert len(puzzles) == data["puzzleCount"] >= 20
    assert len({p["fen"] for p in puzzles}) == len(puzzles)

    # First 10 puzzles should showcase distinct opening families (no early repetition).
    top10_families = [p["openingFamily"] for p in puzzles[:10]]
    assert len(set(top10_families)) >= 8

    for p in puzzles:
        board = chess.Board(p["fen"])
        best_mv = chess.Move.from_uci(p["bestMoveUci"])
        mistake_mv = chess.Move.from_uci(p["mistakeUci"])
        assert best_mv in board.legal_moves
        assert mistake_mv in board.legal_moves
        assert best_mv != mistake_mv
        assert p["acceptedMovesUci"][0] == p["bestMoveUci"]
        assert p["mistakeUci"] not in p["acceptedMovesUci"]
        assert p["winChanceDrop"] >= 15
        for uci in p["acceptedMovesUci"]:
            assert chess.Move.from_uci(uci) in board.legal_moves
        pv_board = board.copy()
        for uci in p["bestLineUci"]:
            mv = chess.Move.from_uci(uci)
            assert mv in pv_board.legal_moves
            pv_board.push(mv)


class _FakeTopMoves:
    """Scores by side to move: the starting position has three moves, the mistake loses."""

    engine_name = "Fake"

    def __init__(self, after_mistake_cp: int) -> None:
        self.after_mistake_cp = after_mistake_cp

    def evaluate_top(self, board: chess.Board, count: int) -> list[PositionEval]:
        # Black to move, so a negative score is good for the player.
        scores = (("f8c5", -40), ("g8f6", -30), ("d7d6", 60))
        return [PositionEval(cp, None, uci, (uci,)) for uci, cp in scores]

    def evaluate(self, board: chess.Board) -> PositionEval:
        return PositionEval(self.after_mistake_cp, None, None)


def test_deep_check_accepts_equal_moves_and_updates_the_evaluation() -> None:
    puzzle = valid_puzzles([_make_candidate(idx=1)])[0]
    checked = deepen_puzzle(puzzle, _FakeTopMoves(after_mistake_cp=400))
    assert checked is not None
    assert checked.id == puzzle.id
    assert checked.bestMoveUci == "f8c5"
    assert checked.bestLineSan == "3...Bc5"
    assert checked.acceptedMovesUci == ["f8c5", "g8f6"]
    assert (checked.evalBefore, checked.evalAfter, checked.cpLoss) == ("+0.40", "-4.00", 440)


def test_deep_check_drops_a_move_that_was_not_a_major_mistake() -> None:
    puzzle = valid_puzzles([_make_candidate(idx=1)])[0]
    assert deepen_puzzle(puzzle, _FakeTopMoves(after_mistake_cp=0)) is None


def test_build_practice_puzzles_returns_checked_puzzles_and_engine_name() -> None:
    puzzles, engine = build_practice_puzzles(
        [_make_candidate(idx=1)], lambda: nullcontext(_FakeTopMoves(400)), workers=2
    )
    assert engine == "Fake"
    assert [p.bestMoveUci for p in puzzles] == ["f8c5"]
