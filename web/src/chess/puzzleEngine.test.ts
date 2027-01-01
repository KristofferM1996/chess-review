import { describe, expect, it } from "vitest";
import exportedDataset from "../../public/puzzles.json";
import {
  applySingleUci,
  applyUciSequence,
  buildPvSteps,
  computeMaterialBalance,
  evaluateMove,
  filterPuzzles,
  formatClockRemaining,
  formatEvalLossSummary,
  isPromotionMove,
  parsePlayerEvalToWhitePercent,
  parsePlayerEvalToWinPercent,
  splitUci,
} from "./puzzleEngine";
import type { PracticePuzzle, ProgressMap, PuzzleDataset } from "../types";

const SAMPLE_PUZZLE: PracticePuzzle = {
  id: "p-001",
  openingFamily: "Italian Game",
  timeClass: "Rapid",
  phase: "Opening",
  playerColor: "black",
  moveNumber: 3,
  fen: "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
  previousMoveUci: "f1c4",
  mistakeUci: "h7h6",
  mistakeSan: "h6",
  bestMoveUci: "g8f6",
  bestMoveSan: "Nf6",
  bestLineSan: "3...Nf6 4.d3 Bc5",
  bestLineUci: ["g8f6", "d2d3", "f8c5"],
  acceptedMovesUci: ["g8f6"],
  evalBefore: "+0.15",
  evalAfter: "-2.40",
  cpLoss: 255,
  winChanceDrop: 24.3,
  clockRemainingSec: 540,
};

const ENDGAME_PUZZLE: PracticePuzzle = {
  id: "p-002",
  openingFamily: "London System",
  timeClass: "Blitz",
  phase: "Endgame",
  playerColor: "white",
  moveNumber: 35,
  fen: "6k1/5ppp/8/8/8/5Q2/5PPP/6K1 w - - 0 35",
  previousMoveUci: null,
  mistakeUci: "g1h1",
  mistakeSan: "Kh1",
  bestMoveUci: "f3a8",
  bestMoveSan: "Qa8#",
  bestLineSan: "35.Qa8#",
  bestLineUci: ["f3a8"],
  acceptedMovesUci: ["f3a8"],
  evalBefore: "+#1",
  evalAfter: "+3.20",
  cpLoss: 900,
  winChanceDrop: 41.2,
  clockRemainingSec: 25,
};

const PROMOTION_PUZZLE: PracticePuzzle = {
  id: "p-003",
  openingFamily: "Scotch Game",
  timeClass: "Rapid",
  phase: "Endgame",
  playerColor: "white",
  moveNumber: 42,
  fen: "8/4P1k1/8/8/8/8/6PP/6K1 w - - 0 42",
  previousMoveUci: null,
  mistakeUci: "g1f2",
  mistakeSan: "Kf2",
  bestMoveUci: "e7e8q",
  bestMoveSan: "e8=Q",
  bestLineSan: "42.e8=Q",
  bestLineUci: ["e7e8q"],
  acceptedMovesUci: ["e7e8q"],
  evalBefore: "+8.50",
  evalAfter: "+1.20",
  cpLoss: 730,
  winChanceDrop: 38.0,
  clockRemainingSec: 120,
};

describe("puzzleEngine", () => {
  it("classifies best move, original blunder, alternative legal move, and illegal move", () => {
    const solved = evaluateMove(SAMPLE_PUZZLE, "g8", "f6");
    expect(solved?.status).toBe("solved");
    expect(solved?.playedSan).toBe("Nf6");

    const blunder = evaluateMove(SAMPLE_PUZZLE, "h7", "h6");
    expect(blunder?.status).toBe("game_mistake");
    expect(blunder?.playedSan).toBe("h6");

    const wrong = evaluateMove(SAMPLE_PUZZLE, "f8", "c5");
    expect(wrong?.status).toBe("wrong_move");
    expect(wrong?.playedSan).toBe("Bc5");

    const illegal = evaluateMove(SAMPLE_PUZZLE, "a8", "a1");
    expect(illegal).toBeNull();
  });

  it("handles pawn promotion detection and evaluation", () => {
    expect(isPromotionMove(PROMOTION_PUZZLE.fen, "e7", "e8")).toBe(true);
    expect(isPromotionMove(PROMOTION_PUZZLE.fen, "g1", "f2")).toBe(false);

    const queenPromo = evaluateMove(PROMOTION_PUZZLE, "e7", "e8", "q");
    expect(queenPromo?.status).toBe("solved");
    expect(queenPromo?.playedSan).toBe("e8=Q");

    const knightPromo = evaluateMove(PROMOTION_PUZZLE, "e7", "e8", "n");
    expect(knightPromo?.status).toBe("wrong_move");
    expect(knightPromo?.playedSan).toBe("e8=N+");
  });

  it("builds clickable PV steps and supports single-UCI blunder inspection", () => {
    const steps = buildPvSteps(SAMPLE_PUZZLE.fen, SAMPLE_PUZZLE.bestLineUci);
    expect(steps.map((s) => s.moveLabel)).toEqual(["3…Nf6", "4.d3", "4…Bc5"]);

    const step2 = applyUciSequence(SAMPLE_PUZZLE.fen, SAMPLE_PUZZLE.bestLineUci, 2);
    expect(step2.appliedSteps).toBe(2);
    expect(step2.lastMove).toEqual({ from: "d2", to: "d3" });

    const blunder = applySingleUci(SAMPLE_PUZZLE.fen, SAMPLE_PUZZLE.mistakeUci);
    expect(blunder?.san).toBe("h6");
    expect(blunder?.lastMove).toEqual({ from: "h7", to: "h6" });
  });

  it("computes material balance cleanly from FEN", () => {
    expect(computeMaterialBalance(SAMPLE_PUZZLE.fen)).toEqual({
      whiteAdvantage: 0,
      label: "Material: Equal",
    });
    expect(computeMaterialBalance(ENDGAME_PUZZLE.fen)).toEqual({
      whiteAdvantage: 9,
      label: "White +9",
    });
  });

  it("formats remaining clock, mate loss summaries, and handles Player-POV eval polarity & #-N mates", () => {
    expect(formatClockRemaining(540)).toBe("9m 00s");
    expect(formatClockRemaining(25)).toBe("0m 25s");
    expect(formatClockRemaining(null)).toBe("No clock");

    expect(formatEvalLossSummary(10039, "#-1", "+0.40")).toBe("allows forced mate");
    expect(formatEvalLossSummary(9680, "+3.20", "+#1")).toBe("missed forced mate");
    expect(formatEvalLossSummary(225, "-2.40", "+0.15")).toBe("225 cp loss");

    // Player POV parsing (including Stockfish analyzer's "#-1" / "#-6" format)
    expect(parsePlayerEvalToWinPercent("0.00")).toBe(50);
    expect(parsePlayerEvalToWinPercent("+#1")).toBe(96);
    expect(parsePlayerEvalToWinPercent("#-1")).toBe(4);
    expect(parsePlayerEvalToWinPercent("#-6")).toBe(4);
    expect(parsePlayerEvalToWinPercent("-#3")).toBe(4);

    // Polarity conversion to White bar percentage:
    // White winning (+3.00) -> high White %; Black winning (+3.00 Black POV) -> low White %!
    expect(parsePlayerEvalToWhitePercent("+3.00", "white")).toBeGreaterThan(70);
    expect(parsePlayerEvalToWhitePercent("+3.00", "black")).toBeLessThan(30);
    // Black getting mated (#-6 Black POV) -> White winning (96%)!
    expect(parsePlayerEvalToWhitePercent("#-6", "black")).toBe(96);
    // White getting mated (#-1 White POV) -> Black winning (4% White)!
    expect(parsePlayerEvalToWhitePercent("#-1", "white")).toBe(4);
  });

  it("filters by phase, opening, time class, and respects pinned puzzle in unsolved mode", () => {
    const all = [SAMPLE_PUZZLE, ENDGAME_PUZZLE];
    const progress: ProgressMap = {
      "p-001": {
        status: "solved",
        firstTry: true,
        attempts: 1,
        missed: false,
        box: 1,
        dueAt: 1000,
      },
    };

    expect(
      filterPuzzles(
        all,
        { phase: "Endgame", openingFamily: "All", timeClass: "All", onlyUnsolved: false, onlyDue: false },
        progress
      ).map((p) => p.id)
    ).toEqual(["p-002"]);

    expect(
      filterPuzzles(
        all,
        { phase: "All", openingFamily: "All", timeClass: "All", onlyUnsolved: true, onlyDue: false },
        progress
      ).map((p) => p.id)
    ).toEqual(["p-002"]);

    // While viewing the just-solved puzzle, pinning keeps it visible until user navigates away
    expect(
      filterPuzzles(
        all,
        { phase: "All", openingFamily: "All", timeClass: "All", onlyUnsolved: true, onlyDue: false },
        progress,
        "p-001"
      ).map((p) => p.id)
    ).toEqual(["p-001", "p-002"]);

    const due = { phase: "All", openingFamily: "All", timeClass: "All", onlyUnsolved: false, onlyDue: true } as const;
    expect(filterPuzzles(all, due, progress, null, 999)).toEqual([]);
    expect(filterPuzzles(all, due, progress, null, 1000).map((p) => p.id)).toEqual(["p-001"]);
  });

  it("validates every exported puzzle in public/puzzles.json end-to-end with chess.js", () => {
    const dataset = exportedDataset as PuzzleDataset;
    expect(dataset.puzzles.length).toBeGreaterThanOrEqual(20);

    for (const puzzle of dataset.puzzles) {
      const best = splitUci(puzzle.bestMoveUci);
      const blunder = splitUci(puzzle.mistakeUci);
      expect(best).not.toBeNull();
      expect(blunder).not.toBeNull();

      const solvedEval = evaluateMove(
        puzzle,
        best!.from,
        best!.to,
        best!.promotion as "q" | "r" | "b" | "n" | undefined
      );
      expect(solvedEval?.status, `${puzzle.id} bestMove`).toBe("solved");
      expect(solvedEval?.playedSan).toBe(puzzle.bestMoveSan);

      expect(puzzle.acceptedMovesUci[0]).toBe(puzzle.bestMoveUci);
      for (const uci of puzzle.acceptedMovesUci) {
        expect(applySingleUci(puzzle.fen, uci), `${puzzle.id} ${uci}`).not.toBeNull();
      }

      const blunderEval = evaluateMove(
        puzzle,
        blunder!.from,
        blunder!.to,
        blunder!.promotion as "q" | "r" | "b" | undefined
      );
      expect(blunderEval?.status, `${puzzle.id} mistakeMove`).toBe("game_mistake");
      expect(blunderEval?.playedSan).toBe(puzzle.mistakeSan);

      const pv = buildPvSteps(puzzle.fen, puzzle.bestLineUci);
      expect(pv.length).toBeGreaterThanOrEqual(1);
      expect(pv[0].uci).toBe(puzzle.bestMoveUci);

      const beforePct = parsePlayerEvalToWhitePercent(puzzle.evalBefore, puzzle.playerColor);
      const afterPct = parsePlayerEvalToWhitePercent(puzzle.evalAfter, puzzle.playerColor);
      expect(beforePct).toBeGreaterThanOrEqual(4);
      expect(beforePct).toBeLessThanOrEqual(96);
      expect(afterPct).toBeGreaterThanOrEqual(4);
      expect(afterPct).toBeLessThanOrEqual(96);
    }
  });
});
