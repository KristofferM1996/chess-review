"""Export anonymized, chess-verified practice puzzles for the Milestone 5 React/TS web app."""

from __future__ import annotations

import hashlib
import io
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import chess
import chess.pgn

from chess_review.models import PracticePuzzleCandidate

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

    # Validate the multi-move principal variation legally from mistake_fen and format SAN in sync.
    pv_board = board.copy()
    valid_pv_uci: list[str] = []
    valid_pv_san_parts: list[str] = []
    raw_pv_tokens = (candidate.best_line_uci or candidate.best_move_uci).split()
    for index, token in enumerate(raw_pv_tokens[:8]):
        try:
            mv = chess.Move.from_uci(token)
        except ValueError:
            break
        if mv not in pv_board.legal_moves:
            break
        san = pv_board.san(mv)
        if pv_board.turn == chess.WHITE:
            valid_pv_san_parts.append(f"{pv_board.fullmove_number}.{san}")
        elif index == 0:
            valid_pv_san_parts.append(f"{pv_board.fullmove_number}...{san}")
        else:
            valid_pv_san_parts.append(san)
        valid_pv_uci.append(mv.uci())
        pv_board.push(mv)

    if not valid_pv_uci or valid_pv_uci[0] != best_move.uci():
        valid_pv_uci = [best_move.uci()]
        first_san = board.san(best_move)
        dots = "." if board.turn == chess.WHITE else "..."
        valid_pv_san_parts = [f"{board.fullmove_number}{dots}{first_san}"]

    prev_uci = extract_previous_move_uci(candidate.pgn, candidate.mistake_ply)
    phase_label = PHASE_LABELS.get((candidate.game_phase or "").lower(), "Middlegame")
    tc_label = TIME_CLASS_LABELS.get((candidate.time_class or "").lower(), "Rapid")
    canonical_mistake_san = board.san(mistake_move)
    canonical_best_san = board.san(best_move)

    return PracticePuzzle(
        id="",  # assigned deterministically after stratified selection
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
        bestLineSan=" ".join(valid_pv_san_parts),
        bestLineUci=valid_pv_uci,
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


def build_practice_puzzles(
    candidates: list[PracticePuzzleCandidate],
    *,
    limit: int = 60,
) -> list[PracticePuzzle]:
    """Build a balanced, chess-verified, anonymized puzzle set across phases and openings."""
    if limit <= 0:
        raise ValueError("limit must be a positive integer.")

    # Order deterministically by SHA-256 of game_url (never exposes game_url in output).
    ordered = sorted(candidates, key=lambda c: _deterministic_rank(c.game_url))

    by_phase: dict[str, list[PracticePuzzle]] = defaultdict(list)
    seen_fens: set[str] = set()
    for cand in ordered:
        puzzle = _validate_candidate(cand)
        if puzzle is None or puzzle.fen in seen_fens:
            continue
        seen_fens.add(puzzle.fen)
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

    return [
        PracticePuzzle(
            id=f"p-{idx:03d}",
            openingFamily=p.openingFamily,
            timeClass=p.timeClass,
            phase=p.phase,
            playerColor=p.playerColor,
            moveNumber=p.moveNumber,
            fen=p.fen,
            previousMoveUci=p.previousMoveUci,
            mistakeUci=p.mistakeUci,
            mistakeSan=p.mistakeSan,
            bestMoveUci=p.bestMoveUci,
            bestMoveSan=p.bestMoveSan,
            bestLineSan=p.bestLineSan,
            bestLineUci=p.bestLineUci,
            evalBefore=p.evalBefore,
            evalAfter=p.evalAfter,
            cpLoss=p.cpLoss,
            winChanceDrop=p.winChanceDrop,
            clockRemainingSec=p.clockRemainingSec,
        )
        for idx, p in enumerate(interleaved, start=1)
    ]


def write_practice_puzzles_json(puzzles: list[PracticePuzzle], output_path: Path) -> Path:
    """Write anonymized puzzles JSON cleanly with stable formatting."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schemaVersion": 1,
        "engine": "Stockfish 19 (depth 12)",
        "puzzleCount": len(puzzles),
        "puzzles": [asdict(p) for p in puzzles],
    }
    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return output_path
