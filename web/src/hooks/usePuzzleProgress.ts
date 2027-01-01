import { useCallback, useEffect, useMemo, useState } from "react";
import { isDue } from "../chess/puzzleEngine";
import type {
  PracticePuzzle,
  ProgressMap,
  PuzzleProgressEntry,
  StoredProgressState,
} from "../types";

// v3: puzzle IDs follow the position. In v2 they followed the order in the file, so saved
// progress could end up on another puzzle after a new export.
const STORAGE_KEY = "chess-review-practice-progress-v3";
const DAY_MS = 24 * 60 * 60 * 1000;
/** Days until a puzzle comes back, by how many times in a row it was solved cleanly. */
export const REPEAT_DAYS = [1, 3, 7, 14, 30, 60];

const EMPTY_STATE: StoredProgressState = {
  entries: {},
  currentStreak: 0,
  bestStreak: 0,
};

const NEW_ENTRY: PuzzleProgressEntry = {
  status: "missed",
  firstTry: false,
  attempts: 0,
  missed: false,
  box: 0,
  dueAt: null,
};

function loadStoredState(): StoredProgressState {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return EMPTY_STATE;
    }
    const parsed = JSON.parse(raw) as Partial<StoredProgressState>;
    return {
      entries:
        parsed.entries && typeof parsed.entries === "object"
          ? (parsed.entries as ProgressMap)
          : {},
      currentStreak:
        typeof parsed.currentStreak === "number" ? parsed.currentStreak : 0,
      bestStreak: typeof parsed.bestStreak === "number" ? parsed.bestStreak : 0,
    };
  } catch {
    return EMPTY_STATE;
  }
}

export function afterMiss(state: StoredProgressState, id: string): StoredProgressState {
  const entry = state.entries[id] ?? NEW_ENTRY;
  return {
    ...state,
    entries: { ...state.entries, [id]: { ...entry, missed: true } },
    currentStreak: entry.status === "solved" ? state.currentStreak : 0,
  };
}

export function afterSolve(
  state: StoredProgressState,
  id: string,
  attempts: number,
  now: number
): StoredProgressState {
  const existing = state.entries[id];
  const clean = !existing?.missed;
  const again = existing?.status === "solved";
  const firstTry = again ? existing.firstTry : clean && !existing;

  let box = 0;
  if (clean && again) {
    // Solving it again before it is due does not show that I still remember it.
    if (!isDue(existing, now)) {
      return state;
    }
    box = Math.min(existing.box + 1, REPEAT_DAYS.length - 1);
  } else if (clean) {
    box = 1;
  }
  const currentStreak = firstTry && !again ? state.currentStreak + 1 : state.currentStreak;
  return {
    entries: {
      ...state.entries,
      [id]: {
        status: "solved",
        firstTry,
        attempts: again ? existing.attempts : attempts,
        missed: false,
        box,
        dueAt: now + REPEAT_DAYS[box] * DAY_MS,
      },
    },
    currentStreak,
    bestStreak: Math.max(state.bestStreak, currentStreak),
  };
}

export function afterReveal(
  state: StoredProgressState,
  id: string,
  attempts: number,
  now: number
): StoredProgressState {
  const existing = state.entries[id];
  const solved = existing?.status === "solved";
  return {
    ...state,
    entries: {
      ...state.entries,
      [id]: {
        status: solved ? "solved" : "revealed",
        firstTry: solved && existing.firstTry,
        attempts: solved ? existing.attempts : attempts,
        missed: true,
        box: 0,
        dueAt: now + REPEAT_DAYS[0] * DAY_MS,
      },
    },
    currentStreak: solved ? state.currentStreak : 0,
  };
}

export function usePuzzleProgress(puzzles: PracticePuzzle[]) {
  const [state, setState] = useState<StoredProgressState>(loadStoredState);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Ignore restricted storage environments.
    }
  }, [state]);

  const recordMiss = useCallback((id: string) => {
    setState((prev) => afterMiss(prev, id));
  }, []);

  const recordSolved = useCallback((id: string, attempts: number) => {
    const now = Date.now();
    setState((prev) => afterSolve(prev, id, attempts, now));
  }, []);

  const recordRevealed = useCallback((id: string, attempts: number) => {
    const now = Date.now();
    setState((prev) => afterReveal(prev, id, attempts, now));
  }, []);

  const resetProgress = useCallback(() => {
    setState(EMPTY_STATE);
  }, []);

  const stats = useMemo(() => {
    // Only puzzles on the page count. Progress on puzzles from an older export is kept.
    const now = Date.now();
    const entries = puzzles.flatMap((p) => state.entries[p.id] ?? []);
    const finished = entries.filter((e) => e.status !== "missed");
    const firstTry = finished.filter((e) => e.firstTry).length;
    return {
      solved: finished.filter((e) => e.status === "solved").length,
      started: entries.length,
      due: entries.filter((e) => isDue(e, now)).length,
      accuracy:
        finished.length > 0 ? Math.round((firstTry / finished.length) * 100) : null,
      currentStreak: state.currentStreak,
      bestStreak: state.bestStreak,
    };
  }, [state, puzzles]);

  return {
    progress: state.entries,
    stats,
    recordMiss,
    recordSolved,
    recordRevealed,
    resetProgress,
  };
}
