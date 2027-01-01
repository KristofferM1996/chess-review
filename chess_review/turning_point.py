"""Check if the first major mistake in a lost game was also the one that decided it.

The analyzer stops at the first major mistake, which naturally comes early. This check follows
the same games to the end and finds the last move where the position was still playable.

Some games are lost on time or resigned while the position is still playable. No move decided
those, so they are counted separately.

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
FROM dbo.analysis_sample AS s
INNER JOIN dbo.games AS g ON g.game_url = s.game_url
INNER JOIN dbo.v_current_analyses AS a ON a.game_url = g.game_url
WHERE g.player_username = ?
"""


@dataclass(frozen=True)
class MoveChance:
    """My winning chance just before one of my own moves."""

    ply: int
    chance: float
    phase: str
    clock_seconds: float | None


@dataclass(frozen=True)
class GameChances:
    """My winning chance before each of my moves, and in the final position."""

    moves: list[MoveChance]
    final: float


def my_chances(pgn: str, player_color: str, evaluator: PositionEvaluator) -> GameChances:
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        return GameChances([], 0.0)
    board = game.board()
    my_turn = chess.WHITE if player_color == "white" else chess.BLACK
    chances = []

    def my_chance(position: chess.Board) -> float:
        return winning_chance_percent(*_player_pov(evaluator.evaluate(position), player_color))

    for ply, node in enumerate(game.mainline(), start=1):
        if board.turn == my_turn:
            chance = my_chance(board)
            phase = classify_game_phase(board, board.fullmove_number)
            chances.append(MoveChance(ply, chance, phase, node.clock()))
        board.push(node.move)
    return GameChances(chances, 0.0 if board.is_checkmate() else my_chance(board))


def deciding_move(game: GameChances, limit: float) -> MoveChance | None:
    """Return my last move from a playable position, if the position was lost after it."""
    if game.final >= limit:
        return None
    return next((move for move in reversed(game.moves) if move.chance >= limit), None)


def summarize(games: list[tuple[int | None, GameChances]], limit: float) -> str:
    still_playable = sum(game.final >= limit for _, game in games)
    turning = [(first, deciding_move(game, limit)) for first, game in games]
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
        f"more than 2 min left {share(sum(c >= 120 for c in clocks), len(clocks))}. "
        f"Not counted: {still_playable} games that were still playable at the end"
    )


def main() -> int:  # pragma: no cover - needs the database and Stockfish
    from chess_review.config import load_settings
    from chess_review.db import SqlServerRepository

    settings = load_settings(require_username=True, require_db=True, require_stockfish=True)
    stockfish_path = settings.stockfish_path
    assert settings.sql_connection_string is not None
    assert stockfish_path is not None
    with SqlServerRepository.connect(settings.sql_connection_string) as repo:
        rows = repo.fetch_all(SAMPLE_SQL, (settings.chesscom_username,))

    def work(part: list[tuple]) -> list[tuple[int | None, GameChances]]:
        with StockfishEvaluator(stockfish_path, depth=settings.analysis_depth) as engine:
            return [(first, my_chances(pgn, color, engine)) for pgn, color, first in part]

    with ThreadPoolExecutor(WORKERS) as pool:
        parts = pool.map(work, [rows[i::WORKERS] for i in range(WORKERS)])
        games = [game for part in parts for game in part]
    for limit in PLAYABLE_LIMITS:
        print(summarize(games, limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
