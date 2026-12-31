import { useEffect, useRef, type ReactElement } from "react";
import type { PracticePuzzle, ProgressMap } from "../types";

interface PuzzleQueueProps {
  puzzles: PracticePuzzle[];
  activeId: string;
  progress: ProgressMap;
  onSelect: (id: string) => void;
}

export function PuzzleQueue({
  puzzles,
  activeId,
  progress,
  onSelect,
}: PuzzleQueueProps): ReactElement {
  const activeButtonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    const el = activeButtonRef.current;
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ block: "nearest" });
    }
  }, [activeId]);

  return (
    <div className="panel-card queue-card">
      <div className="queue-header">
        <h2>Puzzle queue</h2>
        <span className="queue-sub">Click any position to jump directly</span>
      </div>
      <ul className="puzzle-queue">
        {puzzles.map((p, idx) => {
          const entry = progress[p.id];
          const isActive = p.id === activeId;
          return (
            <li key={p.id}>
              <button
                ref={isActive ? activeButtonRef : null}
                type="button"
                className={`queue-item ${isActive ? "queue-active" : ""}`}
                aria-current={isActive ? "true" : undefined}
                onClick={() => onSelect(p.id)}
              >
                <span
                  className={`queue-dot ${
                    entry?.status === "solved"
                      ? "dot-solved"
                      : entry?.status === "revealed"
                        ? "dot-revealed"
                        : "dot-open"
                  }`}
                  aria-hidden="true"
                />
                <span className="queue-num">#{idx + 1}</span>
                <span className="queue-opening">{p.openingFamily}</span>
                <span className="queue-phase">{p.phase}</span>
                <span className="queue-drop">
                  −{p.winChanceDrop.toFixed(0)} pp
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
