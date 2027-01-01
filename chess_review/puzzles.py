"""Export anonymized, chess-verified practice puzzles for the Milestone 5 React/TS web app."""

from __future__ import annotations

import hashlib
import io
import json
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Protocol

import chess
import chess.pgn

from chess_review.analyzer import (
    MIN_WIN_CHANCE_DROP,
    PositionEval,
    PositionEvaluator,
    _player_pov,
    format_eval_text,
    winning_chance_percent,
)
from chess_review.models import PracticePuzzleCandidate

PUZZLE_DEPTH = 20
CHECKED_MOVES = 6
# A move is accepted if it costs at most this many percentage points of winning chance.
ACCEPTED_LOSS_PP = 2.0

PHASE_LABELS: dict[str, str] = {
    "opening": "Opening",
    "middlegame": "Middlegame",
    "endgame": "Endgame",
}

TIME_CLASS_LABELS: dict[str, str] = {
    "rapid": "Rapid",
    "blitz": "Blitz",
    "bullet": "Bullet",
    "daily": "Daily",
}


class TopMovesEvaluator(PositionEvaluator, Protocol):
    def evaluate_top(self, board: chess.Board, count: int) -> list[PositionEval]: ...


@dataclass(frozen=True)
class PracticePuzzle:
    """Anonymized chess puzzle safe for client-side display and static GitHub Pages hosting."""

    id: str
    openingFamily: str
    timeClass: str
    phase: str
    playerColor: str
    moveNumber: int
    fen: str
    previousMoveUci: str | None
    mistakeUci: str
    mistakeSan: str
    bestMoveUci: str
    bestMoveSan: str
    bestLineSan: str
    bestLineUci: list[str]
    acceptedMovesUci: list[str]
    evalBefore: str
    evalAfter: str
    cpLoss: int
    winChanceDrop: float
    clockRemainingSec: float | None


def extract_previous_move_uci(raw_pgn: str | None, mistake_ply: int) -> str | None:
    """Return the opponent's 4-5 char UCI move immediately before mistake_ply, if parseable."""
    if not raw_pgn or mistake_ply <= 1:
        return None
    try:
        game = chess.pgn.read_game(io.StringIO(raw_pgn))
    except Exception:
        return None
    if game is None:
        return None

    target_ply = mistake_ply - 1
    for ply_idx, move in enumerate(game.mainline_moves(), start=1):
        if ply_idx == target_ply:
            return move.uci()
        if ply_idx > target_ply:
            break
    return None


def _format_line(
    board: chess.Board, best_move: chess.Move, line: list[str]
) -> tuple[list[str], str]:
    """Keep the legal part of an engine line that starts with the best move, as UCI and SAN."""
    if not line or line[0] != best_move.uci():
        line = [best_move.uci()]
    sim = board.copy()
    uci: list[str] = []
    san: list[str] = []
    for token in line[:8]:
        try:
            move = chess.Move.from_uci(token)
        except ValueError:
            break
        if move not in sim.legal_moves:
            break
        prefix = ""
        if sim.turn == chess.WHITE:
            prefix = f"{sim.fullmove_number}."
        elif not uci:
            prefix = f"{sim.fullmove_number}..."
        san.append(prefix + sim.san(move))
        uci.append(move.uci())
        sim.push(move)
    return uci, " ".join(san)


def _puzzle_id(fen: str, mistake_uci: str) -> str:
    """Make an ID from the position, so saved progress survives a new export."""
    return "p-" + hashlib.sha256(f"{fen}|{mistake_uci}".encode()).hexdigest()[:10]


def deepen_puzzle(puzzle: PracticePuzzle, evaluator: TopMovesEvaluator) -> PracticePuzzle | None:
    """Check the position again with a deeper search, and find every move that is good enough.

    Returns None when the game move was not a major mistake after all.
    """
    board = chess.Board(puzzle.fen)
    color = puzzle.playerColor
    top = [move for move in evaluator.evaluate_top(board, CHECKED_MOVES) if move.best_move_uci]
    if not top:
        return None

    def chance(evaluation: PositionEval) -> float:
        return winning_chance_percent(*_player_pov(evaluation, color))

    best = top[0]
    accepted = [
        str(move.best_move_uci) for move in top if chance(best) - chance(move) <= ACCEPTED_LOSS_PP
    ]

    after_board = board.copy()
    after_board.push(chess.Move.from_uci(puzzle.mistakeUci))
    after = evaluator.evaluate(after_board)
    drop = chance(best) - chance(after)
    if puzzle.mistakeUci in accepted or drop < MIN_WIN_CHANCE_DROP:
        return None

    best_move = chess.Move.from_uci(str(best.best_move_uci))
    line_uci, line_san = _format_line(board, best_move, list(best.effective_pv_uci))
    before_cp, before_mate = _player_pov(best, color)
    after_cp, after_mate = _player_pov(after, color)
    return replace(
        puzzle,
        bestMoveUci=best_move.uci(),
        bestMoveSan=board.san(best_move),
        bestLineSan=line_san,
        bestLineUci=line_uci,
        acceptedMovesUci=accepted,
        evalBefore=format_eval_text(before_cp, before_mate),
        evalAfter=format_eval_text(after_cp, after_mate),
        cpLoss=max(0, before_cp - after_cp),
        winChanceDrop=round(drop, 1),
    )


def _validate_candidate(candidate: PracticePuzzleCandidate) -> PracticePuzzle | None:
    """Validate FEN legality and engine line consistency, stripping all PII/URLs."""
    try:
        board = chess.Board(candidate.mistake_fen)
    except ValueError:
        return None

    expected_turn = chess.WHITE if candidate.player_color == "white" else chess.BLACK
    if board.turn != expected_turn:
        return None

    try:
        mistake_move = chess.Move.from_uci(candidate.mistake_uci)
        best_move = chess.Move.from_uci(candidate.best_move_uci)
    except ValueError:
        return None

    if mistake_move == best_move:
        return None
    if mistake_move not in board.legal_moves or best_move not in board.legal_moves:
        return None

    line_uci, line_san = _format_line(
        board, best_move, (candidate.best_line_uci or candidate.best_move_uci).split()
    )

    prev_uci = extract_previous_move_uci(candidate.pgn, candidate.mistake_ply)
    phase_label = PHASE_LABELS.get((candidate.game_phase or "").lower(), "Middlegame")
    tc_label = TIME_CLASS_LABELS.get((candidate.time_class or "").lower(), "Rapid")
    canonical_mistake_san = board.san(mistake_move)
    canonical_best_san = board.san(best_move)

    return PracticePuzzle(
        id=_puzzle_id(candidate.mistake_fen, mistake_move.uci()),
        openingFamily=candidate.opening_family,
        timeClass=tc_label,
        phase=phase_label,
        playerColor=candidate.player_color,
        moveNumber=candidate.mistake_move_number,
        fen=candidate.mistake_fen,
        previousMoveUci=prev_uci,
        mistakeUci=mistake_move.uci().strip().lower(),
        mistakeSan=canonical_mistake_san,
        bestMoveUci=best_move.uci().strip().lower(),
        bestMoveSan=canonical_best_san,
        bestLineSan=line_san,
        bestLineUci=line_uci,
        acceptedMovesUci=[best_move.uci()],
        evalBefore=candidate.eval_before_text or "0.00",
        evalAfter=candidate.eval_after_text or "0.00",
        cpLoss=int(candidate.cp_loss or 0),
        winChanceDrop=round(float(candidate.win_chance_drop or 0.0), 1),
        clockRemainingSec=(
            round(float(candidate.clock_remaining_seconds), 1)
            if candidate.clock_remaining_seconds is not None
            else None
        ),
    )


def _deterministic_rank(game_url: str) -> str:
    return hashlib.sha256(game_url.encode("utf-8")).hexdigest()


def valid_puzzles(candidates: list[PracticePuzzleCandidate]) -> list[PracticePuzzle]:
    """Turn analyzed mistakes into puzzles without personal data, in a fixed random order."""
    # Order deterministically by SHA-256 of game_url (never exposes game_url in output).
    puzzles: dict[str, PracticePuzzle] = {}
    for candidate in sorted(candidates, key=lambda c: _deterministic_rank(c.game_url)):
        puzzle = _validate_candidate(candidate)
        if puzzle is not None:
            puzzles.setdefault(puzzle.fen, puzzle)
    return list(puzzles.values())


def select_puzzles(puzzles: list[PracticePuzzle], *, limit: int = 60) -> list[PracticePuzzle]:
    """Pick a balanced set across phases and openings."""
    if limit <= 0:
        raise ValueError("limit must be a positive integer.")
    by_phase: dict[str, list[PracticePuzzle]] = defaultdict(list)
    for puzzle in puzzles:
        by_phase[puzzle.phase].append(puzzle)

    # Balance across Opening, Middlegame, and Endgame (round-robin with diversity across openings)
    # while ensuring Endgame gets meaningful representation (up to 15% of puzzles).
    phase_order = ["Opening", "Middlegame", "Endgame"]
    target_endgame = min(len(by_phase["Endgame"]), max(1, round(limit * 0.15)))
    remaining_after_endgame = max(0, limit - target_endgame)
    target_opening = min(len(by_phase["Opening"]), remaining_after_endgame // 2)
    target_middlegame = min(
        len(by_phase["Middlegame"]),
        remaining_after_endgame - target_opening,
    )

    quotas = {
        "Opening": target_opening,
        "Middlegame": target_middlegame,
        "Endgame": target_endgame,
    }

    def pick_diverse(items: list[PracticePuzzle], count: int) -> list[PracticePuzzle]:
        """Prefer distinct named opening families first before repeating a family."""
        named = [p for p in items if p.openingFamily != "Other / Unclassified"]
        unclassified = [p for p in items if p.openingFamily == "Other / Unclassified"]
        pool = named + unclassified

        by_family: dict[str, list[PracticePuzzle]] = defaultdict(list)
        for p in pool:
            by_family[p.openingFamily].append(p)

        chosen: list[PracticePuzzle] = []
        families = sorted(by_family.keys(), key=lambda f: (-len(by_family[f]), f))
        while len(chosen) < count:
            added_in_round = False
            for fam in families:
                if by_family[fam] and len(chosen) < count:
                    chosen.append(by_family[fam].pop(0))
                    added_in_round = True
            if not added_in_round:
                break
        return chosen

    selected: list[PracticePuzzle] = []
    used_fens: set[str] = set()
    for phase in phase_order:
        picked = pick_diverse(by_phase[phase], quotas[phase])
        selected.extend(picked)
        used_fens.update(p.fen for p in picked)

    # Top up if one phase had fewer available puzzles than its target quota.
    if len(selected) < limit:
        for phase in ("Middlegame", "Opening", "Endgame"):
            for p in by_phase[phase]:
                if len(selected) >= limit:
                    break
                if p.fen not in used_fens:
                    selected.append(p)
                    used_fens.add(p.fen)

    # Interleave phases while maximizing opening diversity globally so the visible
    # top of the queue showcases distinct opening families without early repeats.
    buckets: dict[str, list[PracticePuzzle]] = defaultdict(list)
    for p in selected:
        buckets[p.phase].append(p)

    interleaved: list[PracticePuzzle] = []
    family_use_count: dict[str, int] = defaultdict(int)
    last_family: str | None = None
    while any(buckets.values()):
        for phase in ("Opening", "Middlegame", "Endgame"):
            pool = buckets[phase]
            if not pool:
                continue
            # Prefer least-used named families and avoid repeating last_family.
            best_idx = min(
                range(len(pool)),
                key=lambda i: (
                    1 if pool[i].openingFamily == last_family else 0,
                    1 if pool[i].openingFamily == "Other / Unclassified" else 0,
                    family_use_count[pool[i].openingFamily],
                    i,
                ),
            )
            chosen = pool.pop(best_idx)
            interleaved.append(chosen)
            family_use_count[chosen.openingFamily] += 1
            last_family = chosen.openingFamily

    return interleaved


def build_practice_puzzles(
    candidates: list[PracticePuzzleCandidate],
    evaluator_factory: Callable[[], AbstractContextManager[TopMovesEvaluator]],
    *,
    limit: int = 60,
    workers: int = 1,
) -> tuple[list[PracticePuzzle], str]:
    """Build the puzzle set and check it with a deep search. Also returns the engine name."""
    # Some puzzles fail the check, so check more than needed and pick the final set after.
    shortlist = select_puzzles(valid_puzzles(candidates), limit=limit * 2)

    def check(part: list[PracticePuzzle]) -> tuple[list[PracticePuzzle | None], str]:
        with evaluator_factory() as evaluator:
            return [deepen_puzzle(puzzle, evaluator) for puzzle in part], evaluator.engine_name

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(check, [shortlist[i::workers] for i in range(workers)]))
    checked = {puzzle.id: puzzle for part, _ in results for puzzle in part if puzzle is not None}
    in_order = [checked[puzzle.id] for puzzle in shortlist if puzzle.id in checked]
    return select_puzzles(in_order, limit=limit), results[0][1]


def write_practice_puzzles_json(
    puzzles: list[PracticePuzzle], output_path: Path, *, engine: str
) -> Path:
    """Write anonymized puzzles JSON cleanly with stable formatting."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schemaVersion": 2,
        "engine": engine,
        "puzzleCount": len(puzzles),
        "puzzles": [asdict(p) for p in puzzles],
    }
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return output_path
