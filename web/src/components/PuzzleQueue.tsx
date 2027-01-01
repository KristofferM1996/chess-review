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
  const listRef = useRef<HTMLUListElement | null>(null);
  const activeButtonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    // scrollIntoView would also scroll the page, and hide the board on a phone.
    const list = listRef.current;
    const item = activeButtonRef.current?.getBoundingClientRect();
    if (!list || !item) {
      return;
    }
    const view = list.getBoundingClientRect();
    if (item.top < view.top) {
      list.scrollTop -= view.top - item.top;
    } else if (item.bottom > view.bottom) {
      list.scrollTop += item.bottom - view.bottom;
    }
  }, [activeId]);

  return (
    <div className="panel-card queue-card">
      <div className="queue-header">
        <h2>Puzzle queue</h2>
        <span className="queue-sub">Click any position to jump directly</span>
      </div>
      <ul className="puzzle-queue" ref={listRef}>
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
