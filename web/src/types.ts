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
  status: "solved" | "revealed";
  firstTry: boolean;
  attempts: number;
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
}

export interface BoardArrow {
  from: string;
  to: string;
  color: "teal" | "crimson";
}
