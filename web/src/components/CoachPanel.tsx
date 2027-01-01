import type { ReactElement } from "react";
import {
  formatClockRemaining,
  formatEvalLossSummary,
} from "../chess/puzzleEngine";
import type {
  AttemptStatus,
  InspectMode,
  PracticePuzzle,
  PvStep,
} from "../types";

interface CoachPanelProps {
  puzzle: PracticePuzzle;
  engineName: string;
  attemptStatus: AttemptStatus;
  lastPlayedSan: string | null;
  hintLevel: 0 | 1 | 2;
  hintSquare: string | null;
  inspectMode: InspectMode;
  pvSteps: PvStep[];
  pvStep: number;
  showBestArrow: boolean;
  showBlunderArrow: boolean;
  onHint: () => void;
  onRetry: () => void;
  onFlip: () => void;
  onSelectInspectMode: (mode: InspectMode) => void;
  onSelectPvStep: (step: number) => void;
  onNavigate: (delta: number) => void;
}

export function CoachPanel({
  puzzle,
  engineName,
  attemptStatus,
  lastPlayedSan,
  hintLevel,
  hintSquare,
  inspectMode,
  pvSteps,
  pvStep,
  showBestArrow,
  showBlunderArrow,
  onHint,
  onRetry,
  onFlip,
  onSelectInspectMode,
  onSelectPvStep,
  onNavigate,
}: CoachPanelProps): ReactElement {
  const isCompleted = attemptStatus === "solved" || attemptStatus === "revealed";
  const isWrong =
    attemptStatus === "game_mistake" || attemptStatus === "wrong_move";

  return (
    <div className="panel-card">
      <div className="context-tags">
        <span className="tag tag-navy">{puzzle.openingFamily}</span>
        <span className="tag tag-slate">{puzzle.phase}</span>
        <span className="tag tag-slate">{puzzle.timeClass}</span>
      </div>

      <div
        className={`feedback-box feedback-${attemptStatus}`}
        role="status"
        aria-live="polite"
      >
        {attemptStatus === "idle" && (
          <>
            <div className="feedback-heading">Find a stronger move</div>
            <p className="feedback-body">
              In the real game, my first big mistake happened here with{" "}
              <strong>{formatClockRemaining(puzzle.clockRemainingSec)}</strong> on
              the clock. Click or drag a {puzzle.playerColor} piece to find a
              better one.
            </p>
            {hintLevel === 1 && hintSquare && (
              <p className="hint-callout">
                Hint: look at the highlighted piece on{" "}
                <strong>{hintSquare}</strong>.
              </p>
            )}
          </>
        )}

        {attemptStatus === "solved" && (
          <>
            <div className="feedback-heading">
              Correct — {lastPlayedSan}!
            </div>
            <p className="feedback-body">
              {lastPlayedSan !== puzzle.bestMoveSan && (
                <>
                  {engineName}&apos;s first choice is{" "}
                  <strong>{puzzle.bestMoveSan}</strong>, but your move is about as
                  good.{" "}
                </>
              )}
              {engineName} holds <strong>{puzzle.evalBefore}</strong>. In the
              game, <strong>{puzzle.mistakeSan}?</strong> dropped the evaluation
              to <strong>{puzzle.evalAfter}</strong> (
              <strong>−{puzzle.winChanceDrop.toFixed(1)} pp</strong> win chance,{" "}
              {formatEvalLossSummary(puzzle.cpLoss, puzzle.evalAfter, puzzle.evalBefore)}).
            </p>
          </>
        )}

        {attemptStatus === "revealed" && (
          <>
            <div className="feedback-heading">
              Engine solution: {puzzle.bestMoveSan}
            </div>
            <p className="feedback-body">
              {engineName} holds <strong>{puzzle.evalBefore}</strong>. The game
              move <strong>{puzzle.mistakeSan}?</strong> fell to{" "}
              <strong>{puzzle.evalAfter}</strong> (
              <strong>−{puzzle.winChanceDrop.toFixed(1)} pp</strong> win chance,{" "}
              {formatEvalLossSummary(puzzle.cpLoss, puzzle.evalAfter, puzzle.evalBefore)}).
            </p>
          </>
        )}

        {attemptStatus === "game_mistake" && (
          <>
            <div className="feedback-heading">
              That was the actual game mistake ({puzzle.mistakeSan}?)
            </div>
            <p className="feedback-body">
              Playing <strong>{puzzle.mistakeSan}</strong> drops the position
              from <strong>{puzzle.evalBefore}</strong> to{" "}
              <strong>{puzzle.evalAfter}</strong> (
              <strong>−{puzzle.winChanceDrop.toFixed(1)} pp</strong> win
              chance). Try another move!
            </p>
          </>
        )}

        {attemptStatus === "wrong_move" && (
          <>
            <div className="feedback-heading">
              Not good enough ({lastPlayedSan})
            </div>
            <p className="feedback-body">
              There is a clearly better move in this position. Click{" "}
              <strong>Try again</strong> or use a <strong>Hint</strong>.
            </p>
          </>
        )}
      </div>

      {isCompleted && (
        <div className="inspect-panel" aria-label="Post-move inspection">
          <div className="inspect-tabs" role="group" aria-label="Board inspection mode">
            <button
              type="button"
              className={`inspect-tab ${inspectMode === "compare" ? "inspect-tab-active" : ""}`}
              aria-pressed={inspectMode === "compare"}
              onClick={() => onSelectInspectMode("compare")}
            >
              Compare arrows
            </button>
            <button
              type="button"
              className={`inspect-tab ${inspectMode === "pv" ? "inspect-tab-active" : ""}`}
              aria-pressed={inspectMode === "pv"}
              onClick={() => onSelectInspectMode("pv")}
            >
              Engine line ({pvSteps.length})
            </button>
            <button
              type="button"
              className={`inspect-tab inspect-tab-blunder ${
                inspectMode === "blunder" ? "inspect-tab-blunder-active" : ""
              }`}
              aria-pressed={inspectMode === "blunder"}
              onClick={() => onSelectInspectMode("blunder")}
            >
              Play blunder ({puzzle.mistakeSan}?)
            </button>
          </div>

          {pvSteps.length > 0 && (
            <div className="pv-chips" role="group" aria-label="Clickable engine variation">
              {pvSteps.map((s) => (
                <button
                  key={s.step}
                  type="button"
                  className={`pv-chip ${
                    inspectMode === "pv" && pvStep === s.step ? "pv-chip-active" : ""
                  }`}
                  onClick={() => onSelectPvStep(s.step)}
                >
                  {s.moveLabel}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="action-row">
        {isWrong ? (
          <button type="button" className="btn-primary" onClick={onRetry}>
            Try again
          </button>
        ) : isCompleted ? (
          <button
            type="button"
            className="btn-primary"
            onClick={() => onNavigate(1)}
          >
            Next puzzle →
          </button>
        ) : (
          <button type="button" className="btn-teal" onClick={onHint}>
            {hintLevel === 0 ? "Hint (highlight piece)" : "Reveal solution"}
          </button>
        )}

        {isWrong && (
          <button
            type="button"
            className="btn-secondary"
            onClick={onHint}
          >
            Hint
          </button>
        )}

        <button type="button" className="btn-secondary" onClick={onRetry}>
          Reset
        </button>
        <button type="button" className="btn-secondary" onClick={onFlip}>
          Flip
        </button>
      </div>

      {(showBestArrow || showBlunderArrow) && (
        <div className="arrow-legend" aria-label="Board arrow legend">
          {showBestArrow && (
            <span className="legend-chip">
              <span className="chip-dot chip-teal" aria-hidden="true" />
              {engineName} best ({puzzle.bestMoveSan})
            </span>
          )}
          {showBlunderArrow && (
            <span className="legend-chip">
              <span className="chip-dot chip-crimson" aria-hidden="true" />
              Game blunder ({puzzle.mistakeSan}?)
            </span>
          )}
        </div>
      )}

      <div className="nav-row">
        <button
          type="button"
          className="btn-nav"
          onClick={() => onNavigate(-1)}
        >
          ← Previous
        </button>
        <span className="shortcut-hint">
          Keys: ←/→ · H hint · R reset · F flip
        </span>
        <button
          type="button"
          className="btn-nav"
          onClick={() => onNavigate(1)}
        >
          Next →
        </button>
      </div>
    </div>
  );
}
