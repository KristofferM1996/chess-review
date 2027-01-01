import type { ReactElement } from "react";
import type { FilterState, GamePhase, TimeClass } from "../types";

interface FilterBarProps {
  filters: FilterState;
  totalPuzzles: number;
  filteredCount: number;
  openingOptions: Array<[string, number]>;
  dueCount?: number;
  hasDaily?: boolean;
  onChange: (next: FilterState) => void;
}

export function FilterBar({
  filters,
  totalPuzzles,
  filteredCount,
  openingOptions,
  dueCount = 0,
  hasDaily = false,
  onChange,
}: FilterBarProps): ReactElement {
  const timeClassOptions: Array<"All" | TimeClass> = hasDaily
    ? ["All", "Rapid", "Blitz", "Bullet", "Daily"]
    : ["All", "Rapid", "Blitz", "Bullet"];
  return (
    <section className="filter-bar" aria-label="Filter puzzles">
      <div className="filter-inner">
        <div className="filter-group" role="group" aria-label="Game phase">
          {(["All", "Opening", "Middlegame", "Endgame"] as const).map((phase) => (
            <button
              key={phase}
              type="button"
              className={`pill-btn ${filters.phase === phase ? "pill-active" : ""}`}
              aria-pressed={filters.phase === phase}
              onClick={() =>
                onChange({ ...filters, phase: phase as "All" | GamePhase })
              }
            >
              {phase}
            </button>
          ))}
        </div>

        <label className="select-wrap">
          <span className="select-label">Opening</span>
          <select
            aria-label="Opening family"
            value={filters.openingFamily}
            onChange={(e) =>
              onChange({ ...filters, openingFamily: e.target.value })
            }
          >
            <option value="All">All openings ({totalPuzzles})</option>
            {openingOptions.map(([fam, count]) => (
              <option key={fam} value={fam}>
                {fam} ({count})
              </option>
            ))}
          </select>
        </label>

        <div className="filter-group" role="group" aria-label="Time class">
          {timeClassOptions.map((tc) => (
            <button
              key={tc}
              type="button"
              className={`pill-btn ${filters.timeClass === tc ? "pill-active" : ""}`}
              aria-pressed={filters.timeClass === tc}
              onClick={() => onChange({ ...filters, timeClass: tc })}
            >
              {tc}
            </button>
          ))}
        </div>

        <label className="toggle-unsolved">
          <input
            type="checkbox"
            checked={filters.onlyUnsolved}
            onChange={(e) =>
              onChange({ ...filters, onlyUnsolved: e.target.checked })
            }
          />
          <span>Unsolved only</span>
        </label>

        <label
          className="toggle-unsolved"
          title="Puzzles come back after a while, and sooner if you needed help"
        >
          <input
            type="checkbox"
            checked={filters.onlyDue}
            onChange={(e) => onChange({ ...filters, onlyDue: e.target.checked })}
          />
          <span>To repeat ({dueCount})</span>
        </label>

        <span className="filter-count">
          {filteredCount} puzzle{filteredCount === 1 ? "" : "s"}
        </span>
      </div>
    </section>
  );
}
