export type PieceColor = "white" | "black";
export type GamePhase = "Opening" | "Middlegame" | "Endgame";
export type TimeClass = "Rapid" | "Blitz" | "Bullet" | "Daily";

export interface PracticePuzzle {
  id: string;
  openingFamily: string;
  timeClass: TimeClass;
  phase: GamePhase;
  playerColor: PieceColor;
  moveNumber: number;
  fen: string;
  previousMoveUci: string | null;
  mistakeUci: string;
  mistakeSan: string;
  bestMoveUci: string;
  bestMoveSan: string;
  bestLineSan: string;
  bestLineUci: string[];
  /** Moves that are about as good as the best one. The best move is the first. */
  acceptedMovesUci: string[];
  evalBefore: string;
  evalAfter: string;
  cpLoss: number;
  winChanceDrop: number;
  clockRemainingSec: number | null;
}

export interface PuzzleDataset {
  schemaVersion: number;
  engine: string;
  puzzleCount: number;
  puzzles: PracticePuzzle[];
}

export type AttemptStatus =
  | "idle"
  | "solved"
  | "revealed"
  | "game_mistake"
  | "wrong_move";

export type InspectMode = "pv" | "compare" | "blunder";

export interface MoveEvaluation {
  status: Exclude<AttemptStatus, "idle" | "revealed">;
  playedUci: string;
  playedSan: string;
  resultingFen: string;
}

export interface PvStep {
  step: number;
  moveLabel: string;
  uci: string;
  san: string;
  fen: string;
  lastMove: { from: string; to: string };
}

export interface MaterialSummary {
  whiteAdvantage: number;
  label: string;
}

export interface PuzzleProgressEntry {
  /** "missed" means a wrong move or a hint, but not finished yet. */
  status: "solved" | "revealed" | "missed";
  firstTry: boolean;
  attempts: number;
  /** A wrong move, a hint or the solution since the last time it was solved. */
  missed: boolean;
  /** How many times in a row it was solved without a miss. Decides the next interval. */
  box: number;
  /** When the puzzle should be repeated, in milliseconds since 1970. */
  dueAt: number | null;
}

export type ProgressMap = Record<string, PuzzleProgressEntry>;

export interface StoredProgressState {
  entries: ProgressMap;
  currentStreak: number;
  bestStreak: number;
}

export interface FilterState {
  phase: "All" | GamePhase;
  openingFamily: string;
  timeClass: "All" | TimeClass;
  onlyUnsolved: boolean;
  onlyDue: boolean;
}

export interface BoardArrow {
  from: string;
  to: string;
  color: "teal" | "crimson";
}
