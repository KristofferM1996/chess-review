import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { App } from "./App";
import type { PracticePuzzle } from "./types";

const FIXTURE_PUZZLES: PracticePuzzle[] = [
  {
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
  },
  {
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
  },
  {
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
  },
];

describe("App interactive practice board", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("identifies the original game blunder, allows retry, solves, and supports clickable PV & blunder playback", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);

    expect(screen.getByText(/Black to move/i)).toBeInTheDocument();
    expect(screen.getByText(/Material: Equal/i)).toBeInTheDocument();

    // Play the original game blunder: h7 -> h6
    await user.click(screen.getByRole("button", { name: /^h7 — Black Pawn$/i }));
    await user.click(screen.getByRole("button", { name: /^h6 — empty$/i }));
    expect(screen.getByText(/That was the actual game mistake/i)).toBeInTheDocument();
    // Blunder legend must NOT spoil Stockfish's best move before the puzzle is solved
    expect(screen.queryByText(/Stockfish best/i)).not.toBeInTheDocument();
    expect(screen.getByText(/Game blunder \(h6\?\)/i)).toBeInTheDocument();

    // Retry and play Stockfish best move: g8 -> f6
    await user.click(screen.getByRole("button", { name: /Try again/i }));
    await user.click(screen.getByRole("button", { name: /^g8 — Black Knight$/i }));
    await user.click(screen.getByRole("button", { name: /^f6 — empty$/i }));

    expect(screen.getByText(/Correct — Nf6!/i)).toBeInTheDocument();
    expect(
      within(screen.getByLabelText(/Practice session summary/i)).getByText("1 / 3")
    ).toBeInTheDocument();

    // Click move #3 directly in clickable SAN PV chips -> advances playback to 3 / 3
    await user.click(screen.getByRole("button", { name: "4…Bc5" }));
    expect(screen.getByText("3 / 3")).toBeInTheDocument();

    // Switch to Play blunder mode -> updates eval bar to evalAfter (-2.40) and blunder summary
    await user.click(screen.getByRole("button", { name: /Play blunder \(h6\?\)/i }));
    expect(screen.getByLabelText(/Stockfish evaluation -2\.40/i)).toBeInTheDocument();
    expect(screen.getByText(/Game move: 3…h6\?/i)).toBeInTheDocument();

    // Switch to Compare arrows mode -> displays arrow legend
    await user.click(screen.getByRole("button", { name: /^Compare arrows$/i }));
    expect(screen.getByLabelText(/Board arrow legend/i)).toBeInTheDocument();
  });

  it("opens promotion picker on pawn promotion and persists first-try streak", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<App initialPuzzles={[FIXTURE_PUZZLES[2]]} />);

    await user.click(screen.getByRole("button", { name: /^e7 — White Pawn$/i }));
    await user.click(screen.getByRole("button", { name: /^e8 — empty$/i }));

    expect(screen.getByRole("dialog", { name: /Choose promotion piece/i })).toBeInTheDocument();
    // Pressing Escape dismisses promotion picker cleanly
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: /Choose promotion piece/i })).not.toBeInTheDocument();

    // Re-open promotion picker and promote to Queen
    await user.click(screen.getByRole("button", { name: /^e7 — White Pawn$/i }));
    await user.click(screen.getByRole("button", { name: /^e8 — empty$/i }));
    await user.click(screen.getByRole("button", { name: /Promote to Queen/i }));

    expect(screen.getByText(/Correct — e8=Q!/i)).toBeInTheDocument();
    expect(screen.getByText("100%")).toBeInTheDocument();

    // Remount confirms localStorage persistence
    unmount();
    render(<App initialPuzzles={[FIXTURE_PUZZLES[2]]} />);
    expect(screen.getByText("1 / 1")).toBeInTheDocument();
    expect(screen.getByText("100%")).toBeInTheDocument();
  });

  it("supports progressive 2-stage hints, phase filtering, and keyboard navigation", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);

    await user.keyboard("h");
    expect(screen.getByText(/look at the highlighted piece on/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Reveal solution/i }));
    expect(screen.getByText(/Engine solution: Nf6/i)).toBeInTheDocument();

    // ArrowRight moves cleanly to puzzle #2 (London System, White +9)
    await user.keyboard("{ArrowRight}");
    expect(screen.getByText(/White \+9/i)).toBeInTheDocument();

    // Filter to Endgame -> 2 puzzles
    await user.click(screen.getByRole("button", { name: /^Endgame$/i }));
    expect(screen.getByText(/2 puzzles$/i)).toBeInTheDocument();
  });

  it("keeps a just-solved puzzle visible in Unsolved-only mode, clears selection on switch, and ignores Ctrl+R", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);

    // Select a square, then switch puzzle -> selection must reset cleanly
    const g8 = screen.getByRole("button", { name: /^g8 — Black Knight$/i });
    await user.click(g8);
    expect(g8).toHaveAttribute("aria-pressed", "true");
    await user.keyboard("{ArrowRight}");
    const nextG8 = screen.getByRole("button", { name: /^g8 — Black King$/i });
    expect(nextG8).toHaveAttribute("aria-pressed", "false");

    // Enable Unsolved only, solve puzzle #2 (London System: f3 -> a8)
    await user.click(screen.getByLabelText(/Unsolved only/i));
    await user.click(screen.getByRole("button", { name: /^f3 — White Queen$/i }));
    await user.click(screen.getByRole("button", { name: /^a8 — empty$/i }));

    // Puzzle stays visible so user can read feedback and inspect arrows
    expect(screen.getByText(/Correct — Qa8#!/i)).toBeInTheDocument();

    // Ctrl+R must NOT hijack browser reload or reset the solved feedback
    await user.keyboard("{Control>}r{/Control}");
    expect(screen.getByText(/Correct — Qa8#!/i)).toBeInTheDocument();

    // Pressing Enter advances cleanly to the next unsolved puzzle (Move 42 Scotch Game)
    await user.keyboard("{Enter}");
    expect(screen.getByText(/Move 42/i)).toBeInTheDocument();
  });

  it("renders accurate Black-POV eval polarity and atomic Hint after a wrong move", async () => {
    const user = userEvent.setup();
    const blackWinning: PracticePuzzle = {
      ...FIXTURE_PUZZLES[0],
      evalBefore: "+4.13",
      evalAfter: "#-6",
      cpLoss: 10413,
    };
    render(<App initialPuzzles={[blackWinning]} />);

    // Play wrong move (h7 -> h6 blunder), then click Hint button -> resets cleanly to piece hint
    await user.click(screen.getByRole("button", { name: /^h7 — Black Pawn$/i }));
    await user.click(screen.getByRole("button", { name: /^h6 — empty$/i }));

    // While viewing Black getting mated (#-6), White should dominate the eval bar (96%)
    const evalBarAfterBlunder = screen.getByLabelText(/Stockfish evaluation #-6/i);
    expect(evalBarAfterBlunder).toHaveAttribute("data-white-pct", "96");

    await user.click(screen.getByRole("button", { name: /^Hint$/i }));
    expect(screen.getByText(/look at the highlighted piece on/i)).toBeInTheDocument();

    // Solve cleanly -> +4.13 Black POV means Black is winning (White pct < 25%)
    await user.click(screen.getByRole("button", { name: /^g8 — Black Knight$/i }));
    await user.click(screen.getByRole("button", { name: /^f6 — empty$/i }));
    const evalBarSolved = screen.getByLabelText(/Stockfish evaluation \+4\.13/i);
    expect(Number(evalBarSolved.getAttribute("data-white-pct"))).toBeLessThan(25);
    expect(screen.getByText(/allows forced mate/i)).toBeInTheDocument();
  });

  it("keeps puzzle pinned after switching to Endgame + Unsolved only + solving + clicking Reset", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);

    // Switch phase filter away from p-001 (Opening) to Endgame (p-002, p-003)
    await user.click(screen.getByRole("button", { name: /^Endgame$/i }));
    await user.click(screen.getByLabelText(/Unsolved only/i));

    // Solve p-002 (London System: f3 -> a8)
    await user.click(screen.getByRole("button", { name: /^f3 — White Queen$/i }));
    await user.click(screen.getByRole("button", { name: /^a8 — empty$/i }));
    expect(screen.getByText(/Correct — Qa8#!/i)).toBeInTheDocument();

    // Clicking Reset must keep p-002 pinned so user can practice it again
    await user.click(screen.getByRole("button", { name: /^Reset$/i }));
    expect(screen.getByText(/Move 35/i)).toBeInTheDocument();
    expect(screen.getByText(/Find a stronger move/i)).toBeInTheDocument();
  });

  it("never inflates 1st-try accuracy or streak after Reveal + Reset, and lets focused buttons handle Enter", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);

    // Reveal solution on p-001 -> then Reset -> then play the revealed move (g8 -> f6)
    await user.click(screen.getByRole("button", { name: /Hint \(highlight piece\)/i }));
    await user.click(screen.getByRole("button", { name: /Reveal solution/i }));
    expect(screen.getByText(/Engine solution: Nf6/i)).toBeInTheDocument();

    // Pressing Enter while focused on "Compare arrows" activates Compare arrows (must NOT skip to p-002)
    const compareBtn = screen.getByRole("button", { name: /^Compare arrows$/i });
    compareBtn.focus();
    await user.keyboard("{Enter}");
    expect(compareBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/Move 3/i)).toBeInTheDocument();

    // Reset and play Nf6 -> solved count becomes 1/3, but 1st-Try Acc must stay 0% and Streak 0
    await user.click(screen.getByRole("button", { name: /^Reset$/i }));
    await user.click(screen.getByRole("button", { name: /^g8 — Black Knight$/i }));
    await user.click(screen.getByRole("button", { name: /^f6 — empty$/i }));
    expect(screen.getByText(/Correct — Nf6!/i)).toBeInTheDocument();
    const summary = screen.getByLabelText(/Practice session summary/i);
    expect(within(summary).getByText("1 / 3")).toBeInTheDocument();
    expect(within(summary).getByText("0%")).toBeInTheDocument();
    expect(within(summary).getByText("0")).toBeInTheDocument();
  });

  const click = (user: ReturnType<typeof userEvent.setup>, name: RegExp) =>
    user.click(screen.getByRole("button", { name }));
  const summary = () => within(screen.getByLabelText(/Practice session summary/i));

  it("colours the board correctly: a1 is dark and h1 is light", () => {
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);
    expect(screen.getByRole("button", { name: /^a1 —/ })).toHaveClass("sq-dark");
    expect(screen.getByRole("button", { name: /^h1 —/ })).toHaveClass("sq-light");
    expect(screen.getByRole("button", { name: /^d1 —/ })).toHaveClass("sq-light");
  });

  it("puts the piece back before the H key shows a hint after a wrong move", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);
    await click(user, /^h7 — Black Pawn$/);
    await click(user, /^h6 — empty$/);
    await user.keyboard("h");
    expect(screen.getByText(/look at the highlighted piece on/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^h7 — Black Pawn$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^g8 — Black Knight$/ })).toHaveClass("sq-hint");
  });

  it.each([
    ["a hint and reset", ["h", "r"]],
    ["a hint and another puzzle", ["h", "{ArrowRight}", "{ArrowLeft}"]],
  ])("gives no first-try credit after %s", async (_, keys) => {
    const user = userEvent.setup();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);
    for (const key of keys) {
      await user.keyboard(key);
    }
    await click(user, /^g8 — Black Knight$/);
    await click(user, /^f6 — empty$/);
    expect(summary().getByText("1 / 3")).toBeInTheDocument();
    expect(summary().getByText("0%")).toBeInTheDocument();
  });

  it("gives no first-try credit after a wrong move, another puzzle and a reload", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<App initialPuzzles={FIXTURE_PUZZLES} />);
    await click(user, /^h7 — Black Pawn$/);
    await click(user, /^h6 — empty$/);
    await user.keyboard("{ArrowRight}");
    unmount();
    render(<App initialPuzzles={FIXTURE_PUZZLES} />);
    await click(user, /^g8 — Black Knight$/);
    await click(user, /^f6 — empty$/);
    expect(summary().getByText("0%")).toBeInTheDocument();
  });

  it("accepts a move that is about as good and names the engine's first choice", async () => {
    const user = userEvent.setup();
    const puzzle = { ...FIXTURE_PUZZLES[0], acceptedMovesUci: ["g8f6", "f8c5"] };
    render(<App initialPuzzles={[puzzle]} />);
    await click(user, /^f8 — Black Bishop$/);
    await click(user, /^c5 — empty$/);
    expect(screen.getByText("Correct — Bc5!")).toBeInTheDocument();
    expect(screen.getByText(/first choice is/)).toHaveTextContent("Nf6");
    expect(summary().getByText("100%")).toBeInTheDocument();
  });

  it("ignores shortcuts while the promotion picker is open", async () => {
    const user = userEvent.setup();
    render(<App initialPuzzles={[FIXTURE_PUZZLES[2], FIXTURE_PUZZLES[0]]} />);
    await click(user, /^e7 — White Pawn$/);
    await click(user, /^e8 — empty$/);
    await user.keyboard("{ArrowRight}hf");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.getByText("Move 42")).toBeInTheDocument();
  });

  it("counts only puzzles that are on the page", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<App initialPuzzles={FIXTURE_PUZZLES} />);
    await click(user, /^g8 — Black Knight$/);
    await click(user, /^f6 — empty$/);
    unmount();
    render(<App initialPuzzles={FIXTURE_PUZZLES.slice(1)} />);
    expect(summary().getByText("0 / 2")).toBeInTheDocument();
  });
});
