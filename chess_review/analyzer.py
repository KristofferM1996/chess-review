"""Stockfish mistake detection and annotated PGN generation for lost games."""

from __future__ import annotations

import io
import logging
import math
import queue
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import chess
import chess.engine
import chess.pgn

from chess_review.config import DEFAULT_ANALYSIS_DEPTH
from chess_review.db import GameRepository
from chess_review.models import (
    AnalysisRunSummary,
    AnalysisSettings,
    GameAnalysisResult,
    PendingAnalysisGame,
)

logger = logging.getLogger(__name__)

MATE_SCORE_CP = 10_000
MAX_PV_PLIES = 6
# Lichess winning-chances logistic constant (from lichess-org/lila WinPercent model).
WIN_CHANCE_MULTIPLIER = -0.00368208
MIN_WIN_CHANCE_DROP = 15.0

PIECE_MATERIAL = {
    chess.QUEEN: 9,
    chess.ROOK: 5,
    chess.BISHOP: 3,
    chess.KNIGHT: 3,
}


@dataclass(frozen=True)
class PositionEval:
    """Engine evaluation normalized to White's perspective."""

    score_white_cp: int
    mate_white: int | None
    best_move_uci: str | None
    pv_uci: tuple[str, ...] = ()

    @property
    def effective_pv_uci(self) -> tuple[str, ...]:
        if self.pv_uci:
            return self.pv_uci
        if self.best_move_uci:
            return (self.best_move_uci,)
        return ()


class PositionEvaluator(Protocol):
    """Protocol allowing offline tests to substitute Stockfish with deterministic evals."""

    @property
    def engine_name(self) -> str: ...

    def evaluate(self, board: chess.Board) -> PositionEval: ...


class StockfishEvaluator:
    """UCI Stockfish wrapper backed by python-chess with depth and per-move time caps."""

    def __init__(
        self,
        stockfish_path: Path,
        *,
        depth: int = DEFAULT_ANALYSIS_DEPTH,
        move_time_limit_seconds: float = 2.0,
        threads: int = 1,
        hash_mb: int = 64,
    ) -> None:
        if depth <= 0:
            raise ValueError("depth must be positive.")
        if move_time_limit_seconds <= 0:
            raise ValueError("move_time_limit_seconds must be positive.")
        if not stockfish_path.is_file():
            raise FileNotFoundError(f"Stockfish executable not found: {stockfish_path}")
        self._path = stockfish_path
        self._depth = depth
        self._move_time_limit = move_time_limit_seconds
        self._threads = threads
        self._hash_mb = hash_mb
        self._engine: chess.engine.SimpleEngine | None = None
        self._engine_name = f"Stockfish ({stockfish_path.stem})"

    @property
    def engine_name(self) -> str:
        return self._engine_name

    def __enter__(self) -> StockfishEvaluator:
        self._engine = chess.engine.SimpleEngine.popen_uci(str(self._path))
        name = self._engine.id.get("name")
        if name:
            self._engine_name = str(name)[:100]
        config: dict[str, int] = {}
        if "Threads" in self._engine.options:
            config["Threads"] = self._threads
        if "Hash" in self._engine.options:
            config["Hash"] = self._hash_mb
        if config:
            self._engine.configure(config)
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self._engine is not None:
            try:
                self._engine.quit()
            except Exception:
                logger.debug("Ignoring error while shutting down Stockfish process.", exc_info=True)
            finally:
                self._engine = None

    def evaluate(self, board: chess.Board) -> PositionEval:
        if self._engine is None:
            raise RuntimeError("StockfishEvaluator must be used as a context manager.")
        limit = chess.engine.Limit(depth=self._depth, time=self._move_time_limit)
        return self._position_eval(self._engine.analyse(board, limit))

    def evaluate_top(self, board: chess.Board, count: int) -> list[PositionEval]:
        """Evaluate the best `count` moves, best first."""
        if self._engine is None:
            raise RuntimeError("StockfishEvaluator must be used as a context manager.")
        limit = chess.engine.Limit(depth=self._depth, time=self._move_time_limit)
        infos = self._engine.analyse(board, limit, multipv=count)
        return [self._position_eval(info) for info in infos]

    @staticmethod
    def _position_eval(info: chess.engine.InfoDict) -> PositionEval:
        pov_score = info["score"].white()
        mate_white = pov_score.mate()
        score_white_cp = int(pov_score.score(mate_score=MATE_SCORE_CP))
        pv = info.get("pv") or []
        pv_uci = tuple(move.uci() for move in pv[:MAX_PV_PLIES])
        best_move_uci = pv_uci[0] if pv_uci else None
        return PositionEval(
            score_white_cp=score_white_cp,
            mate_white=mate_white,
            best_move_uci=best_move_uci,
            pv_uci=pv_uci,
        )


def _utc_now() -> datetime:
    now = datetime.now(UTC).replace(tzinfo=None)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def _player_pov(evaluation: PositionEval, player_color: str) -> tuple[int, int | None]:
    if player_color == "white":
        return evaluation.score_white_cp, evaluation.mate_white
    if player_color == "black":
        mate_black = -evaluation.mate_white if evaluation.mate_white is not None else None
        return -evaluation.score_white_cp, mate_black
    raise ValueError(f"Unsupported player_color: {player_color!r}")


def winning_chance_percent(score_cp: int, mate_in: int | None) -> float:
    """Convert player-POV centipawns or mate score to winning chances in [0, 100].

    Uses Lichess's published logistic WinPercent curve so swings inside an already
    completely won (+9 -> +6.5) or lost (-6 -> -9) position are not mislabeled as blunders.
    """
    if mate_in is not None:
        return 100.0 if (mate_in > 0 or (mate_in == 0 and score_cp > 0)) else 0.0
    clamped = max(-1000, min(1000, score_cp))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(WIN_CHANCE_MULTIPLIER * clamped)) - 1.0)


def format_eval_text(score_cp: int, mate_in: int | None) -> str:
    if mate_in is not None:
        return f"#{mate_in}"
    return f"{score_cp / 100:+.2f}"


def format_move_label(move_number: int, player_color: str, san: str) -> str:
    dots = "." if player_color == "white" else "..."
    return f"{move_number}{dots}{san}"


def format_clock_text(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def classify_game_phase(board: chess.Board, fullmove_number: int) -> str:
    """Classify board position into opening, middlegame, or endgame deterministically."""
    non_pawn_material = 0
    for piece_type, weight in PIECE_MATERIAL.items():
        count = len(board.pieces(piece_type, chess.WHITE)) + len(
            board.pieces(piece_type, chess.BLACK)
        )
        non_pawn_material += count * weight

    queens_remaining = len(board.pieces(chess.QUEEN, chess.WHITE)) + len(
        board.pieces(chess.QUEEN, chess.BLACK)
    )
    if non_pawn_material <= 24 or (queens_remaining == 0 and non_pawn_material <= 28):
        return "endgame"
    if fullmove_number <= 10:
        return "opening"
    return "middlegame"


def _format_pv_san(board: chess.Board, pv_uci: tuple[str, ...]) -> tuple[str | None, str | None]:
    """Validate and format an engine principal variation as SAN and UCI strings."""
    if not pv_uci:
        return None, None
    sim_board = board.copy(stack=False)
    valid_uci: list[str] = []
    san_parts: list[str] = []

    for index, uci in enumerate(pv_uci[:MAX_PV_PLIES]):
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in sim_board.legal_moves:
            break
        san = sim_board.san(move)
        if sim_board.turn == chess.WHITE:
            san_parts.append(f"{sim_board.fullmove_number}.{san}")
        elif index == 0:
            san_parts.append(f"{sim_board.fullmove_number}...{san}")
        else:
            san_parts.append(san)
        valid_uci.append(uci)
        sim_board.push(move)

    if not valid_uci:
        return None, None
    return " ".join(san_parts)[:200], " ".join(valid_uci)[:120]


def _is_major_mistake(
    *,
    before_cp: int,
    before_mate: int | None,
    after_cp: int,
    after_mate: int | None,
    blunder_threshold_cp: int,
    min_win_chance_drop: float,
) -> tuple[bool, float]:
    before_win = winning_chance_percent(before_cp, before_mate)
    after_win = winning_chance_percent(after_cp, after_mate)
    win_drop = round(max(0.0, before_win - after_win), 2)

    # Walking into a forced mate when you had reasonable chances is always a major mistake.
    if (
        (before_mate is None or before_mate > 0)
        and (after_mate is not None and after_mate < 0)
        and win_drop >= min_win_chance_drop
    ):
        return True, win_drop

    cp_loss = before_cp - after_cp
    return (cp_loss >= blunder_threshold_cp and win_drop >= min_win_chance_drop), win_drop


def _build_mistake_comment(
    *,
    move_label: str,
    best_move_san: str,
    best_line_san: str | None,
    eval_before_text: str,
    eval_after_text: str,
    cp_loss: int,
    win_chance_drop: float,
    game_phase: str,
    clock_remaining_seconds: float | None,
) -> str:
    better_text = best_line_san if best_line_san else best_move_san
    if eval_after_text.startswith("#-"):
        loss_detail = f"allows forced mate, -{win_chance_drop:.1f}% win chance"
    elif eval_before_text.startswith("#") and not eval_before_text.startswith("#-"):
        loss_detail = f"missed forced mate, -{win_chance_drop:.1f}% win chance"
    else:
        loss_detail = f"loss: {cp_loss / 100:.2f} pawns, -{win_chance_drop:.1f}% win chance"
    parts = [
        f"First major mistake ({game_phase}): {move_label} drops evaluation from "
        f"{eval_before_text} to {eval_after_text} ({loss_detail}).",
        f"Better: {better_text}.",
    ]
    if clock_remaining_seconds is not None:
        parts.append(f"Clock: {format_clock_text(clock_remaining_seconds)}.")
    return " ".join(parts)[:1000]


def _needs_review_result(
    game: PendingAnalysisGame,
    *,
    engine_name: str,
    depth: int,
    blunder_threshold_cp: int,
    note: str,
    timestamp: datetime,
) -> GameAnalysisResult:
    return GameAnalysisResult(
        game_url=game.game_url,
        analysis_status="needs_review",
        engine_name=engine_name,
        analysis_depth=depth,
        blunder_threshold_cp=blunder_threshold_cp,
        mistake_ply=None,
        mistake_move_number=None,
        mistake_san=None,
        mistake_uci=None,
        best_move_san=None,
        best_move_uci=None,
        best_line_san=None,
        best_line_uci=None,
        eval_before_cp=None,
        eval_after_cp=None,
        cp_loss=None,
        win_chance_drop=None,
        eval_before_text=None,
        eval_after_text=None,
        game_phase=None,
        clock_remaining_seconds=None,
        mistake_fen=None,
        comment_text=None,
        analysis_note=note[:500],
        analyzed_at_utc=timestamp,
    )


def analyze_game(
    game: PendingAnalysisGame,
    evaluator: PositionEvaluator,
    *,
    depth: int,
    blunder_threshold_cp: int = 200,
    min_win_chance_drop: float = MIN_WIN_CHANCE_DROP,
    analyzed_at: datetime | None = None,
) -> GameAnalysisResult:
    """Find the first major mistake by the player in one lost game."""
    timestamp = analyzed_at if analyzed_at is not None else _utc_now()
    if game.player_color not in {"white", "black"}:
        return _needs_review_result(
            game,
            engine_name=evaluator.engine_name,
            depth=depth,
            blunder_threshold_cp=blunder_threshold_cp,
            note=f"Invalid player_color {game.player_color!r} for Stockfish analysis",
            timestamp=timestamp,
        )

    parsed = chess.pgn.read_game(io.StringIO(game.pgn))
    if parsed is None or parsed.errors:
        return _needs_review_result(
            game,
            engine_name=evaluator.engine_name,
            depth=depth,
            blunder_threshold_cp=blunder_threshold_cp,
            note="Could not parse PGN for Stockfish analysis",
            timestamp=timestamp,
        )

    player_turn = chess.WHITE if game.player_color == "white" else chess.BLACK
    board = parsed.board()

    for ply, node in enumerate(parsed.mainline(), start=1):
        move = node.move
        if board.turn == player_turn:
            before_eval = evaluator.evaluate(board)
            pv_uci = before_eval.effective_pv_uci
            best_move_uci = pv_uci[0] if pv_uci else None
            fullmove_number = board.fullmove_number
            fen_before = board.fen()
            phase = classify_game_phase(board, fullmove_number)
            played_san = board.san(move)

            best_move_san: str | None = None
            if best_move_uci:
                try:
                    best_move_obj = chess.Move.from_uci(best_move_uci)
                    if best_move_obj in board.legal_moves:
                        best_move_san = board.san(best_move_obj)
                except ValueError:
                    best_move_san = None
            best_line_san, best_line_uci = _format_pv_san(board, pv_uci)

            board.push(move)
            if best_move_uci and move.uci() == best_move_uci:
                continue
            after_eval = evaluator.evaluate(board)

            before_cp, before_mate = _player_pov(before_eval, game.player_color)
            after_cp, after_mate = _player_pov(after_eval, game.player_color)

            is_mistake, win_drop = _is_major_mistake(
                before_cp=before_cp,
                before_mate=before_mate,
                after_cp=after_cp,
                after_mate=after_mate,
                blunder_threshold_cp=blunder_threshold_cp,
                min_win_chance_drop=min_win_chance_drop,
            )

            if is_mistake and best_move_san is not None and best_move_uci is not None:
                cp_loss = max(0, before_cp - after_cp)
                eval_before_text = format_eval_text(before_cp, before_mate)
                eval_after_text = format_eval_text(after_cp, after_mate)
                clock_remaining = node.clock()
                move_label = format_move_label(fullmove_number, game.player_color, played_san)
                comment_text = _build_mistake_comment(
                    move_label=move_label,
                    best_move_san=best_move_san,
                    best_line_san=best_line_san,
                    eval_before_text=eval_before_text,
                    eval_after_text=eval_after_text,
                    cp_loss=cp_loss,
                    win_chance_drop=win_drop,
                    game_phase=phase,
                    clock_remaining_seconds=clock_remaining,
                )
                return GameAnalysisResult(
                    game_url=game.game_url,
                    analysis_status="mistake_found",
                    engine_name=evaluator.engine_name,
                    analysis_depth=depth,
                    blunder_threshold_cp=blunder_threshold_cp,
                    mistake_ply=ply,
                    mistake_move_number=fullmove_number,
                    mistake_san=played_san,
                    mistake_uci=move.uci(),
                    best_move_san=best_move_san,
                    best_move_uci=best_move_uci,
                    best_line_san=best_line_san,
                    best_line_uci=best_line_uci,
                    eval_before_cp=before_cp,
                    eval_after_cp=after_cp,
                    cp_loss=cp_loss,
                    win_chance_drop=win_drop,
                    eval_before_text=eval_before_text,
                    eval_after_text=eval_after_text,
                    game_phase=phase,
                    clock_remaining_seconds=clock_remaining,
                    mistake_fen=fen_before,
                    comment_text=comment_text,
                    analysis_note=None,
                    analyzed_at_utc=timestamp,
                )
        else:
            board.push(move)

    return GameAnalysisResult(
        game_url=game.game_url,
        analysis_status="no_major_mistake",
        engine_name=evaluator.engine_name,
        analysis_depth=depth,
        blunder_threshold_cp=blunder_threshold_cp,
        mistake_ply=None,
        mistake_move_number=None,
        mistake_san=None,
        mistake_uci=None,
        best_move_san=None,
        best_move_uci=None,
        best_line_san=None,
        best_line_uci=None,
        eval_before_cp=None,
        eval_after_cp=None,
        cp_loss=None,
        win_chance_drop=None,
        eval_before_text=None,
        eval_after_text=None,
        game_phase=None,
        clock_remaining_seconds=None,
        mistake_fen=None,
        comment_text=None,
        analysis_note=(
            f"No single move exceeded {blunder_threshold_cp} cp and "
            f"{min_win_chance_drop:.0f}% win-chance drop"
        ),
        analyzed_at_utc=timestamp,
    )


def build_chapter_name(
    *,
    end_time_utc: datetime | None,
    opening_name: str | None,
    mistake_move_number: int,
    player_color: str,
    mistake_san: str,
) -> str:
    """Build a concise Lichess chapter title (within Lichess's 100-character limit)."""
    date_part = end_time_utc.strftime("%Y-%m-%d") if end_time_utc else "Unknown date"
    move_label = format_move_label(mistake_move_number, player_color, mistake_san)
    opening_part = opening_name.strip() if opening_name and opening_name.strip() else "Chess"
    title = f"{date_part} | {opening_part} | {move_label}?"
    if len(title) <= 100:
        return title
    overhead = len(f"{date_part} |  | {move_label}?")
    trimmed_opening = opening_part[: max(1, 100 - overhead - 3)].rstrip() + "..."
    return f"{date_part} | {trimmed_opening} | {move_label}?"[:100]


def build_annotated_pgn(
    *,
    raw_pgn: str,
    game_url: str,
    player_color: str,
    mistake_ply: int,
    mistake_move_number: int,
    mistake_san: str,
    best_move_san: str,
    best_move_uci: str,
    comment_text: str,
    opening_name: str | None,
    end_time_utc: datetime | None,
    best_line_uci: str | None = None,
) -> tuple[str, str]:
    """Create a clean PGN with embedded Chess.com URL, mistake comment, and PV sideline."""
    source_game = chess.pgn.read_game(io.StringIO(raw_pgn))
    if source_game is None:
        raise ValueError(f"Cannot build annotated PGN for unreadable game: {game_url}")

    chapter_name = build_chapter_name(
        end_time_utc=end_time_utc,
        opening_name=opening_name,
        mistake_move_number=mistake_move_number,
        player_color=player_color,
        mistake_san=mistake_san,
    )

    clean_game = chess.pgn.Game()
    # Adds the FEN and SetUp headers if the game did not start from the normal position.
    clean_game.setup(source_game.board())
    for tag in ("Event", "Date", "White", "Black", "Result", "ECO", "TimeControl"):
        value = source_game.headers.get(tag)
        if value:
            clean_game.headers[tag] = value
    clean_game.headers["Site"] = "Chess.com"
    clean_game.headers["Link"] = game_url
    clean_game.comment = f"Source: {game_url} | {comment_text}"

    pv_moves = [m for m in (best_line_uci or best_move_uci).split() if m]

    board = source_game.board()
    current_node: chess.pgn.GameNode = clean_game
    for ply, source_node in enumerate(source_game.mainline(), start=1):
        move = source_node.move
        parent_node = current_node
        next_node = parent_node.add_variation(move)
        if ply == mistake_ply:
            next_node.comment = comment_text
            if pv_moves:
                sim_board = board.copy(stack=False)
                var_node: chess.pgn.GameNode = parent_node
                for idx, uci in enumerate(pv_moves[:MAX_PV_PLIES]):
                    try:
                        alt_move = chess.Move.from_uci(uci)
                    except ValueError:
                        break
                    if alt_move not in sim_board.legal_moves:
                        break
                    if idx == 0 and alt_move == move:
                        break
                    var_node = var_node.add_variation(alt_move)
                    if idx == 0:
                        var_node.comment = f"Better line starting with {best_move_san}"
                    sim_board.push(alt_move)
        source_clock = source_node.clock()
        if source_clock is not None:
            next_node.set_clock(source_clock)
        board.push(move)
        current_node = next_node

    exporter = chess.pgn.StringExporter(headers=True, variations=True, comments=True)
    annotated_pgn = clean_game.accept(exporter).strip()
    return chapter_name, annotated_pgn


def _record_analysis_result(
    summary: AnalysisRunSummary,
    result: GameAnalysisResult,
    *,
    repo: GameRepository,
    dry_run: bool,
) -> None:
    summary.games_analyzed += 1
    if result.analysis_status == "mistake_found":
        summary.mistakes_found += 1
    elif result.analysis_status == "no_major_mistake":
        summary.no_major_mistake += 1
    else:
        summary.flagged_needs_review += 1

    if not dry_run:
        repo.save_game_analysis(result)


def _games_to_analyze(
    repo: GameRepository,
    player_username: str,
    *,
    limit: int,
    game_url: str | None,
    stratified: bool,
    outcome: str | None,
    outdated_for: AnalysisSettings | None,
    dry_run: bool,
    clock: Callable[[], datetime],
) -> list[PendingAnalysisGame]:
    player = player_username.strip().lower()
    if stratified and game_url is None and not dry_run:
        repo.extend_analysis_sample(player, limit, clock())
    return repo.get_games_pending_analysis(
        player,
        limit=limit,
        game_url=game_url,
        stratified=stratified,
        outcome=outcome,
        outdated_for=outdated_for,
    )


def run_analysis(
    repo: GameRepository,
    evaluator: PositionEvaluator,
    player_username: str,
    *,
    depth: int = DEFAULT_ANALYSIS_DEPTH,
    blunder_threshold_cp: int = 200,
    limit: int = 10,
    game_url: str | None = None,
    stratified: bool = False,
    outcome: str | None = "loss",
    outdated_for: AnalysisSettings | None = None,
    dry_run: bool = False,
    clock: Callable[[], datetime] = _utc_now,
) -> AnalysisRunSummary:
    """Analyze pending games with Stockfish and persist results idempotently."""

    @contextmanager
    def shared_evaluator() -> Iterator[PositionEvaluator]:
        yield evaluator

    return run_analysis_parallel(
        repo,
        shared_evaluator,
        player_username,
        depth=depth,
        blunder_threshold_cp=blunder_threshold_cp,
        limit=limit,
        workers=1,
        game_url=game_url,
        stratified=stratified,
        outcome=outcome,
        outdated_for=outdated_for,
        dry_run=dry_run,
        clock=clock,
    )


def run_analysis_parallel(
    repo: GameRepository,
    evaluator_factory: Callable[[], AbstractContextManager[PositionEvaluator]],
    player_username: str,
    *,
    depth: int = DEFAULT_ANALYSIS_DEPTH,
    blunder_threshold_cp: int = 200,
    limit: int = 10,
    workers: int = 4,
    game_url: str | None = None,
    stratified: bool = False,
    outcome: str | None = "loss",
    outdated_for: AnalysisSettings | None = None,
    dry_run: bool = False,
    clock: Callable[[], datetime] = _utc_now,
) -> AnalysisRunSummary:
    """Run Stockfish in one or more workers while saving results on the calling thread.

    Stockfish is not started when there is nothing to analyze.
    """
    if workers <= 0:
        raise ValueError("workers must be a positive integer.")

    pending = _games_to_analyze(
        repo,
        player_username,
        limit=limit,
        game_url=game_url,
        stratified=stratified,
        outcome=outcome,
        outdated_for=outdated_for,
        dry_run=dry_run,
        clock=clock,
    )
    summary = AnalysisRunSummary()
    if not pending:
        return summary

    work_queue: queue.Queue[PendingAnalysisGame] = queue.Queue()
    for game in pending:
        work_queue.put(game)
    results_queue: queue.Queue[GameAnalysisResult | BaseException] = queue.Queue()
    stop = threading.Event()

    def _worker() -> None:
        try:
            with evaluator_factory() as evaluator:
                while not stop.is_set():
                    try:
                        game = work_queue.get_nowait()
                    except queue.Empty:
                        return
                    result = analyze_game(
                        game,
                        evaluator,
                        depth=depth,
                        blunder_threshold_cp=blunder_threshold_cp,
                        analyzed_at=clock(),
                    )
                    results_queue.put(result)
        except BaseException as exc:
            results_queue.put(exc)

    total = len(pending)
    worker_count = min(workers, total)
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        for _ in range(worker_count):
            pool.submit(_worker)
        try:
            for completed in range(1, total + 1):
                item = results_queue.get()
                if isinstance(item, BaseException):
                    raise item
                _record_analysis_result(summary, item, repo=repo, dry_run=dry_run)
                logger.info(
                    "Analyzed %d/%d %s: %s (%s)",
                    completed,
                    total,
                    item.game_url,
                    item.analysis_status,
                    item.comment_text or item.analysis_note or "",
                )
        finally:
            # After an error the other workers finish the game they are on and then stop.
            stop.set()

    return summary
