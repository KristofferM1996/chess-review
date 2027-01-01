import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactElement,
} from "react";
import {
  applySingleUci,
  buildPvSteps,
  computeMaterialBalance,
  evaluateMove,
  filterPuzzles,
  formatClockRemaining,
  splitUci,
} from "./chess/puzzleEngine";
import { ChessBoard } from "./components/ChessBoard";
import { CoachPanel } from "./components/CoachPanel";
import { EvalBar } from "./components/EvalBar";
import { FilterBar } from "./components/FilterBar";
import { HeaderBanner } from "./components/HeaderBanner";
import { PuzzleQueue } from "./components/PuzzleQueue";
import { usePuzzleProgress } from "./hooks/usePuzzleProgress";
import type {
  AttemptStatus,
  BoardArrow,
  FilterState,
  InspectMode,
  PieceColor,
  PracticePuzzle,
  PuzzleDataset,
} from "./types";

interface AppProps {
  initialPuzzles?: PracticePuzzle[];
}

export function App({ initialPuzzles }: AppProps): ReactElement {
  const [puzzles, setPuzzles] = useState<PracticePuzzle[]>(initialPuzzles ?? []);
  const [engineLabel, setEngineLabel] = useState<string>("Stockfish");
  const [loading, setLoading] = useState<boolean>(!initialPuzzles);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [filters, setFilters] = useState<FilterState>({
    phase: "All",
    openingFamily: "All",
    timeClass: "All",
    onlyUnsolved: false,
    onlyDue: false,
  });

  const {
    progress,
    stats,
    recordMiss,
    recordSolved,
    recordRevealed,
    resetProgress,
  } = usePuzzleProgress(puzzles);
  const engineName = engineLabel.split(" (")[0];
  const [activePuzzleId, setActivePuzzleId] = useState<string | null>(
    initialPuzzles?.[0]?.id ?? null
  );
  const [pinnedPuzzleId, setPinnedPuzzleId] = useState<string | null>(null);

  // Per-puzzle interactive state
  const [attemptStatus, setAttemptStatus] = useState<AttemptStatus>("idle");
  const [lastPlayedSan, setLastPlayedSan] = useState<string | null>(null);
  const [attemptsOnCurrent, setAttemptsOnCurrent] = useState<number>(0);
  const [hintLevel, setHintLevel] = useState<0 | 1 | 2>(0);
  const [flipped, setFlipped] = useState<boolean>(false);
  const [wrongFen, setWrongFen] = useState<string | null>(null);
  const [wrongMove, setWrongMove] = useState<{ from: string; to: string } | null>(null);
  const [inspectMode, setInspectMode] = useState<InspectMode>("pv");
  const [pvStep, setPvStep] = useState<number>(0);

  useEffect(() => {
    if (initialPuzzles) {
      return;
    }
    let cancelled = false;
    async function loadDataset(): Promise<void> {
      try {
        const response = await fetch("./puzzles.json");
        if (!response.ok) {
          throw new Error(`HTTP ${response.status} loading puzzles.json`);
        }
        const data = (await response.json()) as PuzzleDataset;
        if (!cancelled) {
          setPuzzles(data.puzzles);
          setEngineLabel(data.engine || "Stockfish");
          setActivePuzzleId(data.puzzles[0]?.id ?? null);
          setLoading(false);
        }
      } catch (err) {
        if (!cancelled) {
          setLoadError(
            err instanceof Error ? err.message : "Could not load puzzle dataset."
          );
          setLoading(false);
        }
      }
    }
    void loadDataset();
    return () => {
      cancelled = true;
    };
  }, [initialPuzzles]);

  const openingOptions = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of puzzles) {
      counts.set(p.openingFamily, (counts.get(p.openingFamily) ?? 0) + 1);
    }
    return [...counts.entries()].sort(
      (a, b) => b[1] - a[1] || a[0].localeCompare(b[0])
    );
  }, [puzzles]);

  const isCompleted = attemptStatus === "solved" || attemptStatus === "revealed";

  const filteredPuzzles = useMemo(
    () => filterPuzzles(puzzles, filters, progress, pinnedPuzzleId),
    [puzzles, filters, progress, pinnedPuzzleId]
  );

  const activeIndex = useMemo(() => {
    if (filteredPuzzles.length === 0) {
      return -1;
    }
    const idx = filteredPuzzles.findIndex((p) => p.id === activePuzzleId);
    return idx >= 0 ? idx : 0;
  }, [filteredPuzzles, activePuzzleId]);

  const activePuzzle: PracticePuzzle | null =
    activeIndex >= 0 ? filteredPuzzles[activeIndex] : null;

  const pvSteps = useMemo(
    () =>
      activePuzzle
        ? buildPvSteps(activePuzzle.fen, activePuzzle.bestLineUci)
        : [],
    [activePuzzle]
  );

  const blunderResult = useMemo(
    () =>
      activePuzzle
        ? applySingleUci(activePuzzle.fen, activePuzzle.mistakeUci)
        : null,
    [activePuzzle]
  );

  const resetBoardState = useCallback(() => {
    setAttemptStatus("idle");
    setLastPlayedSan(null);
    setAttemptsOnCurrent(0);
    setHintLevel(0);
    setFlipped(false);
    setWrongFen(null);
    setWrongMove(null);
    setInspectMode("pv");
    setPvStep(0);
  }, []);

  const selectPuzzleById = useCallback(
    (id: string) => {
      setActivePuzzleId(id);
      setPinnedPuzzleId(null);
      resetBoardState();
    },
    [resetBoardState]
  );

  const goRelative = useCallback(
    (delta: number) => {
      if (filteredPuzzles.length === 0 || activeIndex < 0) {
        return;
      }
      const nextIdx =
        (activeIndex + delta + filteredPuzzles.length) % filteredPuzzles.length;
      selectPuzzleById(filteredPuzzles[nextIdx].id);
    },
    [filteredPuzzles, activeIndex, selectPuzzleById]
  );

  const handleMove = useCallback(
    (from: string, to: string, promotion?: "q" | "r" | "b" | "n") => {
      if (!activePuzzle || isCompleted) {
        return;
      }
      const evaluation = evaluateMove(activePuzzle, from, to, promotion);
      if (!evaluation) {
        return;
      }

      const nextAttempts = attemptsOnCurrent + 1;
      setAttemptsOnCurrent(nextAttempts);
      setLastPlayedSan(evaluation.playedSan);
      setAttemptStatus(evaluation.status);

      if (evaluation.status === "solved") {
        setWrongFen(null);
        setWrongMove(null);
        // The engine line starts with the best move, so it does not fit another good move.
        const playedBest = evaluation.playedUci === activePuzzle.bestMoveUci;
        setInspectMode(playedBest ? "pv" : "compare");
        setPvStep(playedBest ? Math.min(1, pvSteps.length) : 0);
        setPinnedPuzzleId(activePuzzle.id);
        recordSolved(activePuzzle.id, nextAttempts);
      } else {
        recordMiss(activePuzzle.id);
        setWrongFen(evaluation.resultingFen);
        setWrongMove({ from, to });
      }
    },
    [
      activePuzzle,
      isCompleted,
      attemptsOnCurrent,
      pvSteps.length,
      recordMiss,
      recordSolved,
    ]
  );

  const handleHint = useCallback(() => {
    if (!activePuzzle || isCompleted) {
      return;
    }
    if (wrongFen !== null || hintLevel === 0) {
      // Put the piece back first, so the hint is shown on the right position.
      setAttemptStatus("idle");
      setLastPlayedSan(null);
      setWrongFen(null);
      setWrongMove(null);
      setHintLevel(1);
      recordMiss(activePuzzle.id);
      return;
    }
    setHintLevel(2);
    setAttemptStatus("revealed");
    setWrongFen(null);
    setWrongMove(null);
    setInspectMode("pv");
    setPvStep(Math.min(1, pvSteps.length));
    setPinnedPuzzleId(activePuzzle.id);
    recordRevealed(activePuzzle.id, attemptsOnCurrent);
  }, [
    activePuzzle,
    isCompleted,
    hintLevel,
    wrongFen,
    pvSteps.length,
    attemptsOnCurrent,
    recordMiss,
    recordRevealed,
  ]);

  const handleRetry = useCallback(() => {
    if (activePuzzle && progress[activePuzzle.id]) {
      setPinnedPuzzleId(activePuzzle.id);
    }
    setAttemptStatus("idle");
    setLastPlayedSan(null);
    setWrongFen(null);
    setWrongMove(null);
    setInspectMode("pv");
    setPvStep(0);
    setHintLevel(0);
  }, [activePuzzle, progress]);

  const handleSelectInspectMode = useCallback(
    (mode: InspectMode) => {
      setInspectMode(mode);
      if (mode === "compare") {
        setPvStep(0);
      } else if (mode === "pv" && pvStep === 0 && pvSteps.length > 0) {
        setPvStep(1);
      }
    },
    [pvStep, pvSteps.length]
  );

  const handleSelectPvStep = useCallback(
    (step: number) => {
      const clamped = Math.max(0, Math.min(step, pvSteps.length));
      setPvStep(clamped);
      setInspectMode(clamped === 0 ? "compare" : "pv");
    },
    [pvSteps.length]
  );

  // Keyboard shortcuts (never intercept browser modifier combos like Ctrl+R / Ctrl+F)
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent): void {
      if (e.ctrlKey || e.metaKey || e.altKey) {
        return;
      }
      if (document.querySelector("[role='dialog']")) {
        return;
      }
      const target = e.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "SELECT" ||
          target.tagName === "TEXTAREA")
      ) {
        return;
      }
      if (e.key === "ArrowRight") {
        e.preventDefault();
        goRelative(1);
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        goRelative(-1);
      } else if (e.key === "Enter" && isCompleted) {
        const isOutsideBoardControl =
          target !== null &&
          !target.closest(".chess-board") &&
          Boolean(target.closest("button, a, [role='button']"));
        if (isOutsideBoardControl) {
          return;
        }
        e.preventDefault();
        goRelative(1);
      } else if (e.key.toLowerCase() === "h") {
        e.preventDefault();
        handleHint();
      } else if (e.key.toLowerCase() === "r") {
        e.preventDefault();
        handleRetry();
      } else if (e.key.toLowerCase() === "f") {
        e.preventDefault();
        setFlipped((v) => !v);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [goRelative, handleHint, handleRetry, isCompleted]);

  // Derived board view state
  const orientation: PieceColor = activePuzzle
    ? flipped
      ? activePuzzle.playerColor === "white"
        ? "black"
        : "white"
      : activePuzzle.playerColor
    : "white";

  const boardFen = useMemo(() => {
    if (!activePuzzle) {
      return "";
    }
    if (isCompleted) {
      if (inspectMode === "blunder" && blunderResult) {
        return blunderResult.fen;
      }
      if (inspectMode === "pv" && pvStep > 0 && pvSteps[pvStep - 1]) {
        return pvSteps[pvStep - 1].fen;
      }
      return activePuzzle.fen;
    }
    return wrongFen ?? activePuzzle.fen;
  }, [activePuzzle, isCompleted, inspectMode, blunderResult, pvStep, pvSteps, wrongFen]);

  const material = useMemo(
    () => (boardFen ? computeMaterialBalance(boardFen) : null),
    [boardFen]
  );

  const lastMoveHighlight = useMemo(() => {
    if (!activePuzzle) {
      return null;
    }
    if (isCompleted) {
      if (inspectMode === "blunder" && blunderResult) {
        return blunderResult.lastMove;
      }
      if (inspectMode === "pv" && pvStep > 0 && pvSteps[pvStep - 1]) {
        return pvSteps[pvStep - 1].lastMove;
      }
      return splitUci(activePuzzle.previousMoveUci);
    }
    return wrongFen ? wrongMove : splitUci(activePuzzle.previousMoveUci);
  }, [
    activePuzzle,
    isCompleted,
    inspectMode,
    blunderResult,
    pvStep,
    pvSteps,
    wrongFen,
    wrongMove,
  ]);

  const hintSquare = useMemo(() => {
    if (!activePuzzle || isCompleted || hintLevel !== 1) {
      return null;
    }
    return splitUci(activePuzzle.bestMoveUci)?.from ?? null;
  }, [activePuzzle, isCompleted, hintLevel]);

  const arrows = useMemo<BoardArrow[]>(() => {
    if (!activePuzzle) {
      return [];
    }
    const list: BoardArrow[] = [];
    if (isCompleted && inspectMode === "compare") {
      const best = splitUci(activePuzzle.bestMoveUci);
      const blunder = splitUci(activePuzzle.mistakeUci);
      if (best) {
        list.push({ from: best.from, to: best.to, color: "teal" });
      }
      if (blunder) {
        list.push({ from: blunder.from, to: blunder.to, color: "crimson" });
      }
    } else if (attemptStatus === "game_mistake") {
      const blunder = splitUci(activePuzzle.mistakeUci);
      if (blunder) {
        list.push({ from: blunder.from, to: blunder.to, color: "crimson" });
      }
    }
    return list;
  }, [activePuzzle, isCompleted, inspectMode, attemptStatus]);

  const shownEvalText =
    activePuzzle &&
    (attemptStatus === "game_mistake" ||
      (isCompleted && inspectMode === "blunder"))
      ? activePuzzle.evalAfter
      : activePuzzle?.evalBefore ?? "0.00";

  return (
    <div className="app-shell">
      <HeaderBanner
        engineLabel={engineLabel}
        totalPuzzles={puzzles.length}
        solved={stats.solved}
        accuracy={stats.accuracy}
        currentStreak={stats.currentStreak}
        bestStreak={stats.bestStreak}
        started={stats.started}
        onResetStats={() => {
          resetProgress();
          setPinnedPuzzleId(null);
          resetBoardState();
        }}
      />

      <FilterBar
        filters={filters}
        totalPuzzles={puzzles.length}
        filteredCount={filteredPuzzles.length}
        openingOptions={openingOptions}
        dueCount={stats.due}
        hasDaily={puzzles.some((p) => p.timeClass === "Daily")}
        onChange={(next) => {
          setFilters(next);
          setPinnedPuzzleId(null);
          const nextMatches = filterPuzzles(puzzles, next, progress, null);
          const stillVisible =
            activePuzzle !== null &&
            nextMatches.some((p) => p.id === activePuzzle.id);
          if (!stillVisible) {
            setActivePuzzleId(nextMatches[0]?.id ?? null);
            resetBoardState();
          }
        }}
      />

      <main className="workspace">
        {loading && (
          <div className="empty-card">Loading puzzles…</div>
        )}

        {!loading && loadError && (
          <div className="empty-card error-text">
            Could not load puzzles: {loadError}
          </div>
        )}

        {!loading && !loadError && !activePuzzle && (
          <div className="empty-card">
            <p>
              {filters.onlyDue
                ? "Nothing to repeat right now. Solved puzzles come back later."
                : filters.onlyUnsolved
                  ? "All puzzles matching the current filters are solved!"
                  : "No puzzles match the current filters."}
            </p>
            <button
              type="button"
              className="btn-primary"
              onClick={() => {
                setFilters(
                  filters.onlyUnsolved || filters.onlyDue
                    ? { ...filters, onlyUnsolved: false, onlyDue: false }
                    : {
                        phase: "All",
                        openingFamily: "All",
                        timeClass: "All",
                        onlyUnsolved: false,
                        onlyDue: false,
                      }
                );
                setActivePuzzleId(null);
                setPinnedPuzzleId(null);
                resetBoardState();
              }}
            >
              {filters.onlyUnsolved || filters.onlyDue
                ? "Show all puzzles"
                : "Clear filters"}
            </button>
          </div>
        )}

        {!loading && !loadError && activePuzzle && (
          <div className="workspace-grid">
            <section className="board-column" aria-label="Interactive chessboard">
              <div className="board-header-strip">
                <div className="turn-indicator">
                  <span
                    className={`color-swatch ${
                      activePuzzle.playerColor === "white"
                        ? "swatch-white"
                        : "swatch-black"
                    }`}
                    aria-hidden="true"
                  />
                  <strong>
                    {activePuzzle.playerColor === "white" ? "White" : "Black"} to
                    move
                  </strong>
                  <span className="muted-sep">·</span>
                  <span>Move {activePuzzle.moveNumber}</span>
                </div>
                <div className="board-meta-badges">
                  {material && (
                    <span className="meta-badge badge-material">
                      {material.label}
                    </span>
                  )}
                  <span className="meta-badge badge-clock">
                    Clock: {formatClockRemaining(activePuzzle.clockRemainingSec)}
                  </span>
                  <span className="meta-badge">
                    #{activeIndex + 1} / {filteredPuzzles.length}
                  </span>
                </div>
              </div>

              <div className="board-stage">
                <EvalBar
                  evalText={shownEvalText}
                  playerColor={activePuzzle.playerColor}
                  orientation={orientation}
                  revealed={isCompleted || attemptStatus === "game_mistake"}
                />
                <ChessBoard
                  key={activePuzzle.id}
                  fen={boardFen}
                  orientation={orientation}
                  interactive={attemptStatus === "idle"}
                  playerColor={activePuzzle.playerColor}
                  lastMove={lastMoveHighlight}
                  hintSquare={hintSquare}
                  arrows={arrows}
                  onMove={handleMove}
                />
              </div>

              {isCompleted && (
                <div className="pv-bar" aria-label="Engine line playback">
                  <span className="pv-title">
                    {inspectMode === "blunder"
                      ? `Viewing blunder (${activePuzzle.mistakeSan}?)`
                      : inspectMode === "compare"
                        ? "Start position (arrows)"
                        : "Engine line:"}
                  </span>
                  <div className="pv-controls">
                    <button
                      type="button"
                      className="btn-step"
                      aria-label="Start position (compare arrows)"
                      disabled={inspectMode === "compare" && pvStep === 0}
                      onClick={() => handleSelectPvStep(0)}
                    >
                      ⏮
                    </button>
                    <button
                      type="button"
                      className="btn-step"
                      aria-label="Previous engine move"
                      disabled={inspectMode !== "blunder" && pvStep === 0}
                      onClick={() =>
                        handleSelectPvStep(
                          inspectMode === "blunder" ? 0 : pvStep - 1
                        )
                      }
                    >
                      ◀
                    </button>
                    <span className="pv-step-count">
                      {inspectMode === "blunder"
                        ? "Blunder"
                        : `${pvStep} / ${pvSteps.length}`}
                    </span>
                    <button
                      type="button"
                      className="btn-step"
                      aria-label="Next engine move"
                      disabled={
                        inspectMode === "blunder"
                          ? pvSteps.length === 0
                          : pvStep >= pvSteps.length
                      }
                      onClick={() =>
                        handleSelectPvStep(
                          inspectMode === "blunder" ? 1 : pvStep + 1
                        )
                      }
                    >
                      ▶
                    </button>
                    <button
                      type="button"
                      className="btn-step"
                      aria-label="End of engine line"
                      disabled={
                        pvSteps.length === 0 ||
                        (inspectMode !== "blunder" && pvStep >= pvSteps.length)
                      }
                      onClick={() => handleSelectPvStep(pvSteps.length)}
                    >
                      ⏭
                    </button>
                  </div>
                  <code className="pv-san">
                    {inspectMode === "blunder"
                      ? `Game move: ${activePuzzle.moveNumber}${
                          activePuzzle.playerColor === "white" ? "." : "…"
                        }${activePuzzle.mistakeSan}? (${activePuzzle.evalBefore} → ${
                          activePuzzle.evalAfter
                        })`
                      : activePuzzle.bestLineSan}
                  </code>
                </div>
              )}
            </section>

            <aside
              className="coach-column"
              aria-label="Puzzle feedback and controls"
            >
              <CoachPanel
                puzzle={activePuzzle}
                engineName={engineName}
                attemptStatus={attemptStatus}
                lastPlayedSan={lastPlayedSan}
                hintLevel={hintLevel}
                hintSquare={hintSquare}
                inspectMode={inspectMode}
                pvSteps={pvSteps}
                pvStep={pvStep}
                showBestArrow={arrows.some((a) => a.color === "teal")}
                showBlunderArrow={arrows.some((a) => a.color === "crimson")}
                onHint={handleHint}
                onRetry={handleRetry}
                onFlip={() => setFlipped((v) => !v)}
                onSelectInspectMode={handleSelectInspectMode}
                onSelectPvStep={handleSelectPvStep}
                onNavigate={goRelative}
              />

              <PuzzleQueue
                puzzles={filteredPuzzles}
                activeId={activePuzzle.id}
                progress={progress}
                onSelect={selectPuzzleById}
              />
            </aside>
          </div>
        )}
      </main>
    </div>
  );
}
