"""Check if the first major mistake in a lost game was also the one that decided it.

The analyzer stops at the first major mistake, which naturally comes early. This check follows
the same games to the end and finds the last move where the position was still playable.

Run it with `python -m chess_review.turning_point`. It only reads from the database.
"""

from __future__ import annotations

import io
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import chess
import chess.pgn

from chess_review.analyzer import (
    PositionEvaluator,
    StockfishEvaluator,
    _player_pov,
    classify_game_phase,
    winning_chance_percent,
)

PLAYABLE_LIMITS = (30.0, 40.0, 50.0)
WORKERS = max(1, (os.cpu_count() or 2) // 2)

SAMPLE_SQL = """
SELECT g.pgn, g.player_color, a.mistake_ply
FROM dbo.games AS g
INNER JOIN dbo.game_analyses AS a ON a.game_url = g.game_url
WHERE g.player_username = ? AND g.rules = N'chess' AND g.rated = 1
  AND g.needs_review = 0 AND g.outcome = N'loss'
"""


@dataclass(frozen=True)
class MoveChance:
    """My winning chance just before one of my own moves."""

    ply: int
    chance: float
    phase: str
    clock_seconds: float | None


def my_chances(pgn: str, player_color: str, evaluator: PositionEvaluator) -> list[MoveChance]:
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        return []
    board = game.board()
    my_turn = chess.WHITE if player_color == "white" else chess.BLACK
    chances = []
    for ply, node in enumerate(game.mainline(), start=1):
        if board.turn == my_turn:
            chance = winning_chance_percent(*_player_pov(evaluator.evaluate(board), player_color))
            phase = classify_game_phase(board, board.fullmove_number)
            chances.append(MoveChance(ply, chance, phase, node.clock()))
        board.push(node.move)
    return chances


def last_playable_move(chances: list[MoveChance], limit: float) -> MoveChance | None:
    """Return my last move from a position where my winning chance was at least `limit`."""
    return next((move for move in reversed(chances) if move.chance >= limit), None)


def summarize(games: list[tuple[int | None, list[MoveChance]]], limit: float) -> str:
    turning = [(first, last_playable_move(chances, limit)) for first, chances in games]
    found = [(first, move) for first, move in turning if move is not None]
    if not found:
        return f"Limit {limit:.0f}%: no games"
    phases = Counter(move.phase for _, move in found)
    clocks = [move.clock_seconds for _, move in found if move.clock_seconds is not None]
    with_mistake = [(first, move) for first, move in found if first is not None]
    same = sum(first == move.ply for first, move in with_mistake)

    def share(part: int, whole: int) -> str:
        return f"{100 * part / whole:.0f}%" if whole else "-"

    return (
        f"Limit {limit:.0f}% ({len(found)} games): "
        f"first mistake decided it {share(same, len(with_mistake))}, "
        + ", ".join(f"{p} {share(phases[p], len(found))}" for p in ("opening", "middlegame"))
        + f", endgame {share(phases['endgame'], len(found))}, "
        f"more than 2 min left {share(sum(c >= 120 for c in clocks), len(clocks))}"
    )


def main() -> int:  # pragma: no cover - needs the database and Stockfish
    import mssql_python

    from chess_review.config import load_settings

    settings = load_settings(require_username=True, require_db=True, require_stockfish=True)
    connection = mssql_python.connect(settings.sql_connection_string)
    cursor = connection.cursor()
    cursor.execute(SAMPLE_SQL, (settings.chesscom_username,))
    rows = [tuple(row) for row in cursor.fetchall()]
    connection.close()

    def work(part: list[tuple]) -> list[tuple[int | None, list[MoveChance]]]:
        with StockfishEvaluator(settings.stockfish_path, depth=settings.analysis_depth) as engine:
            return [(first, my_chances(pgn, color, engine)) for pgn, color, first in part]

    with ThreadPoolExecutor(WORKERS) as pool:
        parts = pool.map(work, [rows[i::WORKERS] for i in range(WORKERS)])
        games = [game for part in parts for game in part]
    for limit in PLAYABLE_LIMITS:
        print(summarize(games, limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
