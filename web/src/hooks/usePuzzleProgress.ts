import { useCallback, useEffect, useMemo, useState } from "react";
import type { ProgressMap, StoredProgressState } from "../types";

const STORAGE_KEY = "chess-review-practice-progress-v2";

const EMPTY_STATE: StoredProgressState = {
  entries: {},
  currentStreak: 0,
  bestStreak: 0,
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

export function usePuzzleProgress() {
  const [state, setState] = useState<StoredProgressState>(loadStoredState);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch {
      // Ignore restricted storage environments.
    }
  }, [state]);

  const recordSolved = useCallback(
    (puzzleId: string, firstTry: boolean, attempts: number) => {
      setState((prev) => {
        const existing = prev.entries[puzzleId];
        if (existing?.status === "solved") {
          return prev;
        }
        const wasRevealed = existing?.status === "revealed";
        const effectiveFirstTry = firstTry && !wasRevealed;
        const nextStreak = effectiveFirstTry
          ? prev.currentStreak + 1
          : wasRevealed
            ? prev.currentStreak
            : 0;
        return {
          entries: {
            ...prev.entries,
            [puzzleId]: {
              status: "solved",
              firstTry: effectiveFirstTry,
              attempts,
            },
          },
          currentStreak: nextStreak,
          bestStreak: Math.max(prev.bestStreak, nextStreak),
        };
      });
    },
    []
  );

  const recordRevealed = useCallback((puzzleId: string, attempts: number) => {
    setState((prev) => {
      if (prev.entries[puzzleId]?.status === "solved") {
        return prev;
      }
      return {
        entries: {
          ...prev.entries,
          [puzzleId]: { status: "revealed", firstTry: false, attempts },
        },
        currentStreak: 0,
        bestStreak: prev.bestStreak,
      };
    });
  }, []);

  const resetProgress = useCallback(() => {
    setState(EMPTY_STATE);
  }, []);

  const stats = useMemo(() => {
    const entries = Object.values(state.entries);
    const solved = entries.filter((e) => e.status === "solved").length;
    const firstTry = entries.filter(
      (e) => e.status === "solved" && e.firstTry
    ).length;
    const finished = entries.length;
    const accuracy =
      finished > 0 ? Math.round((firstTry / finished) * 100) : null;
    return {
      solved,
      firstTry,
      finished,
      accuracy,
      currentStreak: state.currentStreak,
      bestStreak: state.bestStreak,
    };
  }, [state]);

  return {
    progress: state.entries,
    stats,
    recordSolved,
    recordRevealed,
    resetProgress,
  };
}
