"""Offline tests for the check of the first mistake against the move that decided the game."""

from __future__ import annotations

import chess

from chess_review.analyzer import PositionEval
from chess_review.turning_point import MoveChance, last_playable_move, my_chances, summarize


def move(ply: int, chance: float, phase: str = "middlegame", clock: float = 300.0) -> MoveChance:
    return MoveChance(ply, chance, phase, clock)


def test_a_game_i_got_back_into_is_decided_later() -> None:
    chances = [move(1, 50), move(3, 20), move(5, 60), move(7, 10)]
    assert last_playable_move(chances, 40).ply == 5


def test_a_game_that_was_never_playable_has_no_turning_point() -> None:
    assert last_playable_move([move(1, 10)], 40) is None


def test_summary_counts_the_first_mistake_only_when_it_decided_the_game() -> None:
    games = [
        (1, [move(1, 50, "opening"), move(3, 10)]),
        (1, [move(1, 50, "opening"), move(3, 10), move(5, 60, "endgame", 20), move(7, 5)]),
    ]
    text = summarize(games, 40)
    assert "first mistake decided it 50%" in text
    assert "opening 50%, middlegame 0%, endgame 50%" in text
    assert "more than 2 min left 50%" in text


def test_chances_are_seen_from_my_side() -> None:
    class WhiteIsWinning:
        engine_name = "fake"

        def evaluate(self, board: chess.Board) -> PositionEval:
            return PositionEval(score_white_cp=500, mate_white=None, best_move_uci=None)

    pgn = "1. e4 e5 2. Nf3 Nc6 1-0"
    assert [m.ply for m in my_chances(pgn, "black", WhiteIsWinning())] == [2, 4]
    assert all(m.chance < 20 for m in my_chances(pgn, "black", WhiteIsWinning()))
    assert all(m.chance > 80 for m in my_chances(pgn, "white", WhiteIsWinning()))
