import { Chess, type Move, type Square } from "chess.js";
import type {
  FilterState,
  MaterialSummary,
  MoveEvaluation,
  PracticePuzzle,
  ProgressMap,
  PuzzleProgressEntry,
  PvStep,
} from "../types";

export interface ParsedSquarePiece {
  square: Square;
  color: "w" | "b";
  type: "p" | "n" | "b" | "r" | "q" | "k";
}

const PIECE_VALUES: Record<ParsedSquarePiece["type"], number> = {
  p: 1,
  n: 3,
  b: 3,
  r: 5,
  q: 9,
  k: 0,
};

export function splitUci(uci: string | null | undefined): {
  from: string;
  to: string;
  promotion?: string;
} | null {
  if (!uci || uci.length < 4) {
    return null;
  }
  const clean = uci.trim().toLowerCase();
  return {
    from: clean.slice(0, 2),
    to: clean.slice(2, 4),
    promotion: clean.length >= 5 ? clean.slice(4, 5) : undefined,
  };
}

export function getLegalMovesFromSquare(fen: string, from: string): Move[] {
  const chess = new Chess(fen);
  return chess.moves({ square: from as Square, verbose: true });
}

export function isPromotionMove(fen: string, from: string, to: string): boolean {
  const moves = getLegalMovesFromSquare(fen, from);
  return moves.some((m) => m.to === to && Boolean(m.promotion));
}

export function evaluateMove(
  puzzle: PracticePuzzle,
  from: string,
  to: string,
  promotion?: "q" | "r" | "b" | "n"
): MoveEvaluation | null {
  const chess = new Chess(puzzle.fen);
  const legalMoves = chess.moves({ square: from as Square, verbose: true });
  const candidate = legalMoves.find(
    (m) => m.to === to && (!m.promotion || m.promotion === (promotion ?? "q"))
  );
  if (!candidate) {
    return null;
  }

  const move = chess.move({
    from,
    to,
    promotion: candidate.promotion ? (promotion ?? "q") : undefined,
  });
  if (!move) {
    return null;
  }

  const playedUci = `${move.from}${move.to}${move.promotion ?? ""}`.toLowerCase();
  const mistakeUci = puzzle.mistakeUci.trim().toLowerCase();

  let status: MoveEvaluation["status"] = "wrong_move";
  if (puzzle.acceptedMovesUci.includes(playedUci)) {
    status = "solved";
  } else if (playedUci === mistakeUci) {
    status = "game_mistake";
  }

  return {
    status,
    playedUci,
    playedSan: move.san,
    resultingFen: chess.fen(),
  };
}

export function applySingleUci(
  startFen: string,
  uci: string
): { fen: string; lastMove: { from: string; to: string }; san: string } | null {
  const parsed = splitUci(uci);
  if (!parsed) {
    return null;
  }
  const chess = new Chess(startFen);
  try {
    const moved = chess.move({
      from: parsed.from,
      to: parsed.to,
      promotion: parsed.promotion as "q" | "r" | "b" | "n" | undefined,
    });
    if (!moved) {
      return null;
    }
    return {
      fen: chess.fen(),
      lastMove: { from: moved.from, to: moved.to },
      san: moved.san,
    };
  } catch {
    return null;
  }
}

export function buildPvSteps(startFen: string, uciMoves: string[]): PvStep[] {
  const chess = new Chess(startFen);
  const steps: PvStep[] = [];

  for (let i = 0; i < uciMoves.length; i++) {
    const parsed = splitUci(uciMoves[i]);
    if (!parsed) {
      break;
    }
    const moveNumber = chess.moveNumber();
    const isWhiteTurn = chess.turn() === "w";
    try {
      const moved = chess.move({
        from: parsed.from,
        to: parsed.to,
        promotion: parsed.promotion as "q" | "r" | "b" | "n" | undefined,
      });
      if (!moved) {
        break;
      }
      const prefix = isWhiteTurn ? `${moveNumber}.` : `${moveNumber}…`;
      steps.push({
        step: i + 1,
        moveLabel: `${prefix}${moved.san}`,
        uci: `${moved.from}${moved.to}${moved.promotion ?? ""}`,
        san: moved.san,
        fen: chess.fen(),
        lastMove: { from: moved.from, to: moved.to },
      });
    } catch {
      break;
    }
  }
  return steps;
}

export function applyUciSequence(
  startFen: string,
  uciMoves: string[],
  stepCount: number
): { fen: string; lastMove: { from: string; to: string } | null; appliedSteps: number } {
  const steps = buildPvSteps(startFen, uciMoves);
  const clamped = Math.max(0, Math.min(stepCount, steps.length));
  if (clamped === 0) {
    return { fen: startFen, lastMove: null, appliedSteps: 0 };
  }
  const target = steps[clamped - 1];
  return {
    fen: target.fen,
    lastMove: target.lastMove,
    appliedSteps: clamped,
  };
}

export function computeMaterialBalance(fen: string): MaterialSummary {
  const chess = new Chess(fen);
  let whitePts = 0;
  let blackPts = 0;
  for (const row of chess.board()) {
    for (const cell of row) {
      if (!cell) {
        continue;
      }
      const val = PIECE_VALUES[cell.type];
      if (cell.color === "w") {
        whitePts += val;
      } else {
        blackPts += val;
      }
    }
  }
  const diff = whitePts - blackPts;
  if (diff === 0) {
    return { whiteAdvantage: 0, label: "Material: Equal" };
  }
  return {
    whiteAdvantage: diff,
    label: diff > 0 ? `White +${diff}` : `Black +${Math.abs(diff)}`,
  };
}

export function formatClockRemaining(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) {
    return "No clock";
  }
  const rounded = Math.max(0, Math.round(seconds));
  const mins = Math.floor(rounded / 60);
  const secs = rounded % 60;
  return `${mins}m ${String(secs).padStart(2, "0")}s`;
}

export function parsePlayerEvalToWinPercent(evalText: string): number {
  const cleaned = evalText.trim();
  if (cleaned.includes("#") || cleaned.toUpperCase().includes("M")) {
    // Handles "#-1", "-#1", "#-6", "+#2", "#+2", "#3", "-M2", "M2" from player POV.
    return cleaned.includes("-") ? 4 : 96;
  }
  const num = Number.parseFloat(cleaned);
  if (!Number.isFinite(num)) {
    return 50;
  }
  const cp = num * 100;
  const pct = 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * cp)) - 1);
  return Math.max(5, Math.min(95, Math.round(pct)));
}

export function parsePlayerEvalToWhitePercent(
  evalText: string,
  playerColor: "white" | "black"
): number {
  const playerPct = parsePlayerEvalToWinPercent(evalText);
  return playerColor === "white" ? playerPct : 100 - playerPct;
}

export function formatEvalLossSummary(
  cpLoss: number,
  evalAfter: string,
  evalBefore?: string
): string {
  if (evalAfter.includes("#") && evalAfter.includes("-")) {
    return "allows forced mate";
  }
  if (evalBefore && evalBefore.includes("#") && !evalBefore.includes("-")) {
    return "missed forced mate";
  }
  return `${cpLoss} cp loss`;
}

/** True when it is time to repeat a puzzle that was solved or shown earlier. */
export function isDue(entry: PuzzleProgressEntry | undefined, now: number): boolean {
  return entry?.dueAt != null && entry.dueAt <= now;
}

export function filterPuzzles(
  puzzles: PracticePuzzle[],
  filters: FilterState,
  progress: ProgressMap,
  pinnedPuzzleId?: string | null,
  now: number = Date.now()
): PracticePuzzle[] {
  return puzzles.filter((p) => {
    if (filters.phase !== "All" && p.phase !== filters.phase) {
      return false;
    }
    if (filters.openingFamily !== "All" && p.openingFamily !== filters.openingFamily) {
      return false;
    }
    if (filters.timeClass !== "All" && p.timeClass !== filters.timeClass) {
      return false;
    }
    if (
      filters.onlyUnsolved &&
      progress[p.id]?.status === "solved" &&
      p.id !== pinnedPuzzleId
    ) {
      return false;
    }
    if (filters.onlyDue && !isDue(progress[p.id], now) && p.id !== pinnedPuzzleId) {
      return false;
    }
    return true;
  });
}

export function getBoardPieces(fen: string): Map<string, ParsedSquarePiece> {
  const chess = new Chess(fen);
  const map = new Map<string, ParsedSquarePiece>();
  for (const row of chess.board()) {
    for (const cell of row) {
      if (cell) {
        map.set(cell.square, {
          square: cell.square,
          color: cell.color,
          type: cell.type,
        });
      }
    }
  }
  return map;
}

export function getCheckedKingSquare(fen: string): string | null {
  const chess = new Chess(fen);
  if (!chess.inCheck()) {
    return null;
  }
  const turn = chess.turn();
  for (const row of chess.board()) {
    for (const cell of row) {
      if (cell && cell.type === "k" && cell.color === turn) {
        return cell.square;
      }
    }
  }
  return null;
}
