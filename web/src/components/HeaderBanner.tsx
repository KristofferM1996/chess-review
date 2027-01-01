import type { ReactElement } from "react";

interface HeaderBannerProps {
  engineLabel: string;
  totalPuzzles: number;
  solved: number;
  accuracy: number | null;
  currentStreak: number;
  bestStreak: number;
  finished: number;
  onResetStats: () => void;
}

export function HeaderBanner({
  engineLabel,
  totalPuzzles,
  solved,
  accuracy,
  currentStreak,
  bestStreak,
  finished,
  onResetStats,
}: HeaderBannerProps): ReactElement {
  return (
    <header className="top-banner">
      <div className="banner-inner">
        <div className="banner-title-group">
          <h1 className="banner-title">Chess Review</h1>
          <p className="banner-subtitle">
            Find a better move than I did. My first big mistake in games I lost,
            found by {engineLabel}.{" "}
            <a href="https://github.com/KristofferM1996/chess-review">
              See the code on GitHub
            </a>
          </p>
        </div>

        <div className="banner-stats" aria-label="Practice session summary">
          <div className="stat-pill">
            <span className="stat-value">
              {solved} / {totalPuzzles}
            </span>
            <span className="stat-label">Solved</span>
          </div>
          <div className="stat-pill">
            <span className="stat-value">
              {accuracy !== null ? `${accuracy}%` : "—"}
            </span>
            <span className="stat-label">1st-Try Acc.</span>
          </div>
          <div
            className="stat-pill"
            title={bestStreak > 0 ? `Best streak: ${bestStreak}` : "Consecutive first-try solves"}
          >
            <span className="stat-value">{currentStreak}</span>
            <span className="stat-label">Streak</span>
          </div>
          {finished > 0 && (
            <button
              type="button"
              className="btn-banner-reset"
              onClick={onResetStats}
            >
              Reset stats
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
