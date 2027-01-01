import { describe, expect, it } from "vitest";
import type { StoredProgressState } from "../types";
import { afterMiss, afterReveal, afterSolve, REPEAT_DAYS } from "./usePuzzleProgress";

const DAY = 24 * 60 * 60 * 1000;
const EMPTY: StoredProgressState = { entries: {}, currentStreak: 0, bestStreak: 0 };

describe("repetition", () => {
  it("waits longer each time a puzzle is solved when it is due", () => {
    let state = EMPTY;
    let now = 0;
    const waits: number[] = [];
    for (let i = 0; i < 7; i++) {
      state = afterSolve(state, "a", 1, now);
      const dueAt = state.entries.a.dueAt!;
      waits.push((dueAt - now) / DAY);
      now = dueAt;
    }
    expect(waits).toEqual([...REPEAT_DAYS.slice(1), 60, 60]);
    expect(state.currentStreak).toBe(1);
  });

  it("does not wait longer when a puzzle is solved again too early", () => {
    const once = afterSolve(EMPTY, "a", 1, 0);
    expect(afterSolve(once, "a", 1, DAY)).toBe(once);
  });

  it("brings a puzzle back the next day after a mistake, and keeps the first result", () => {
    const solved = afterSolve(EMPTY, "a", 1, 0);
    const again = afterSolve(afterMiss(solved, "a"), "a", 2, 3 * DAY);
    expect(again.entries.a).toMatchObject({ firstTry: true, box: 0, dueAt: 4 * DAY });
    expect(again.currentStreak).toBe(1);
  });

  it("never gives first-try credit after a miss or the solution", () => {
    for (const before of [afterMiss(EMPTY, "a"), afterReveal(EMPTY, "a", 0, 0)]) {
      const state = afterSolve(before, "a", 1, 0);
      expect(state.entries.a).toMatchObject({ status: "solved", firstTry: false, dueAt: DAY });
      expect(state.currentStreak).toBe(0);
    }
  });
});
