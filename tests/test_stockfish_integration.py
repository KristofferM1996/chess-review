"""Integration test against a real local Stockfish executable.

Skipped automatically unless STOCKFISH_PATH is set to an existing executable, so `pytest`
runs completely offline in CI and on machines without Stockfish.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from chess_review.analyzer import StockfishEvaluator, analyze_game
from chess_review.models import PendingAnalysisGame

pytestmark = pytest.mark.stockfish

FICTIONAL_BLUNDER_PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2026.02.15"]
[White "alice_chess"]
[Black "bob_knight"]
[Result "0-1"]
[ECO "C20"]

1. e4 {[%clk 0:09:59.0]} e5 {[%clk 0:09:59.0]}
2. Qh5 {[%clk 0:09:55.0]} Nc6 {[%clk 0:09:54.0]}
3. Bc4 {[%clk 0:09:40.0]} Nf6 {[%clk 0:09:38.0]}
4. Qf5 {[%clk 0:09:20.0]} d6 {[%clk 0:09:15.0]}
5. Qxf6 {[%clk 0:08:50.0]} Qxf6 {[%clk 0:08:45.0]} 0-1
"""


def test_real_stockfish_detects_queen_blunder_on_fictional_game() -> None:
    raw_path = os.environ.get("STOCKFISH_PATH", "").strip()
    if not raw_path:
        pytest.skip("Set STOCKFISH_PATH to run real Stockfish integration tests.")
    stockfish_path = Path(raw_path)
    if not stockfish_path.is_file():
        pytest.skip(f"Stockfish executable not found at {stockfish_path}")

    game = PendingAnalysisGame(
        game_url="https://www.chess.com/game/live/950001",
        player_username="alice_chess",
        player_color="white",
        end_time_utc=datetime(2026, 2, 15, 14, 0, 0),
        opening_name="Kings Pawn Game",
        eco_code="C20",
        time_class="rapid",
        ply_count=10,
        pgn=FICTIONAL_BLUNDER_PGN,
    )

    with StockfishEvaluator(stockfish_path, depth=10, move_time_limit_seconds=2.0) as evaluator:
        result = analyze_game(game, evaluator, depth=10, blunder_threshold_cp=200)

    assert result.analysis_status == "mistake_found"
    assert "Stockfish" in result.engine_name
    assert result.mistake_san is not None
    assert result.best_move_san is not None
    assert result.best_line_san is not None
    assert result.cp_loss is not None
    assert result.cp_loss >= 200
    assert result.win_chance_drop is not None
    assert result.win_chance_drop >= 15.0
    assert result.clock_remaining_seconds is not None
    assert result.mistake_fen is not None
    assert result.comment_text is not None
