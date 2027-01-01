"""Data models for Chess.com archives, Stockfish analysis, Lichess studies, and run summaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Increase this when analyze_game() changes what counts as a major mistake.
# `--analyze --reanalyze` then finds the games that were analyzed with the old definition.
ANALYSIS_VERSION = 1


@dataclass(frozen=True)
class ArchiveRef:
    archive_url: str
    year: int
    month: int

    @property
    def label(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"


@dataclass(frozen=True)
class ArchiveSyncState:
    archive_url: str
    etag: str | None
    last_fetched_at: datetime
    last_http_status: int
    last_seen_game_count: int


@dataclass(frozen=True)
class ArchiveFetchResult:
    archive: ArchiveRef
    status_code: int
    etag: str | None
    raw_games: list[dict[str, Any]] = field(default_factory=list)

    @property
    def is_not_modified(self) -> bool:
        return self.status_code == 304


@dataclass(frozen=True)
class ParsedGame:
    game_url: str
    chesscom_uuid: str | None
    archive_url: str
    player_username: str
    player_color: str | None
    player_rating: int | None
    opponent_username: str | None
    opponent_rating: int | None
    player_result_code: str | None
    opponent_result_code: str | None
    outcome: str
    rules: str | None
    time_class: str | None
    time_control: str | None
    rated: bool | None
    end_time_utc: datetime | None
    eco_code: str | None
    opening_url: str | None
    opening_name: str | None
    ply_count: int | None
    pgn: str | None
    needs_review: bool
    review_reason: str | None
    start_time_utc: datetime | None = None


@dataclass(frozen=True)
class ArchiveReconciliationRow:
    archive_url: str
    archive_year: int
    archive_month: int
    expected_game_count: int
    stored_game_count: int
    needs_review_count: int
    count_diff: int


@dataclass(frozen=True)
class PlayerGameCounts:
    total_games: int
    loss_games: int
    needs_review_games: int


@dataclass(frozen=True)
class ReviewReasonCount:
    review_reason: str
    game_count: int


@dataclass(frozen=True)
class ReviewGameRow:
    game_url: str
    archive_year: int
    archive_month: int
    outcome: str
    rules: str | None
    time_class: str | None
    ply_count: int | None
    review_reason: str


@dataclass(frozen=True)
class PendingAnalysisGame:
    game_url: str
    player_username: str
    player_color: str
    end_time_utc: datetime | None
    opening_name: str | None
    eco_code: str | None
    time_class: str | None
    ply_count: int | None
    pgn: str


@dataclass(frozen=True)
class GameAnalysisResult:
    game_url: str
    analysis_status: str
    engine_name: str
    analysis_depth: int
    blunder_threshold_cp: int
    mistake_ply: int | None
    mistake_move_number: int | None
    mistake_san: str | None
    mistake_uci: str | None
    best_move_san: str | None
    best_move_uci: str | None
    best_line_san: str | None
    best_line_uci: str | None
    eval_before_cp: int | None
    eval_after_cp: int | None
    cp_loss: int | None
    win_chance_drop: float | None
    eval_before_text: str | None
    eval_after_text: str | None
    game_phase: str | None
    clock_remaining_seconds: float | None
    mistake_fen: str | None
    comment_text: str | None
    analysis_note: str | None
    analyzed_at_utc: datetime
    analysis_version: int = ANALYSIS_VERSION


@dataclass(frozen=True)
class AnalysisSettings:
    """What an analysis was made with. Used to find analyses that should be made again."""

    engine_name: str
    depth: int
    blunder_threshold_cp: int
    version: int = ANALYSIS_VERSION


@dataclass(frozen=True)
class PendingUploadGame:
    game_url: str
    player_username: str
    player_color: str
    end_time_utc: datetime | None
    opening_name: str | None
    eco_code: str | None
    time_class: str | None
    pgn: str
    mistake_ply: int
    mistake_move_number: int
    mistake_san: str
    mistake_uci: str
    best_move_san: str
    best_move_uci: str
    best_line_san: str | None
    best_line_uci: str | None
    eval_before_cp: int | None
    eval_after_cp: int | None
    cp_loss: int | None
    win_chance_drop: float | None
    eval_before_text: str | None
    eval_after_text: str | None
    game_phase: str | None
    clock_remaining_seconds: float | None
    mistake_fen: str | None
    comment_text: str
    upload_status: str | None
    lichess_study_id: str | None
    attempt_count: int


@dataclass(frozen=True)
class LichessStudyState:
    study_id: str
    study_name: str | None
    chapter_count: int
    max_chapters: int
    is_full: bool
    last_checked_at_utc: datetime | None


@dataclass(frozen=True)
class LichessChapter:
    study_id: str
    chapter_id: str
    chapter_url: str | None
    name: str | None
    chesscom_urls: tuple[str, ...] = ()


@dataclass(frozen=True)
class StudySnapshot:
    study_id: str
    study_name: str | None
    chapters: list[LichessChapter] = field(default_factory=list)
    max_chapters: int = 64

    @property
    def chapter_count(self) -> int:
        return len(self.chapters)

    @property
    def is_full(self) -> bool:
        return self.chapter_count >= self.max_chapters

    def find_by_game_url(self, game_url: str) -> list[LichessChapter]:
        from chess_review.lichess_client import normalize_chesscom_url

        normalized = normalize_chesscom_url(game_url)
        return [
            chapter
            for chapter in self.chapters
            if any(normalize_chesscom_url(url) == normalized for url in chapter.chesscom_urls)
        ]


@dataclass(frozen=True)
class SentUploadRecord:
    game_url: str
    lichess_study_id: str
    lichess_chapter_id: str
    lichess_chapter_url: str | None
    chapter_name: str | None
    confirmed_at_utc: datetime | None


@dataclass(frozen=True)
class SendingUploadRecord:
    game_url: str
    lichess_study_id: str | None
    attempt_count: int
    last_attempt_at_utc: datetime | None
    last_error: str | None


@dataclass(frozen=True)
class PracticePuzzleCandidate:
    game_url: str
    player_color: str
    time_class: str | None
    opening_family: str
    game_phase: str | None
    mistake_ply: int
    mistake_move_number: int
    mistake_san: str
    mistake_uci: str
    best_move_san: str
    best_move_uci: str
    best_line_san: str | None
    best_line_uci: str | None
    eval_before_text: str | None
    eval_after_text: str | None
    cp_loss: int | None
    win_chance_drop: float | None
    clock_remaining_seconds: float | None
    mistake_fen: str
    pgn: str | None


@dataclass(frozen=True)
class StatusOverview:
    total_games: int
    total_losses: int
    games_needs_review: int
    analyzed_games: int
    mistakes_found: int
    no_major_mistake: int
    pending_analysis: int
    uploads_sent: int
    uploads_sending: int
    uploads_study_full: int
    uploads_needs_review: int
    pending_upload: int
    analyses_needs_review: int = 0


@dataclass(frozen=True)
class LastRun:
    started_at_utc: datetime
    status: str
    duration_seconds: int | None
    max_gb_seconds: float | None
    analyses_failed: int | None
    pending_analysis: int | None
    pending_upload: int | None
    error_message: str | None


@dataclass(frozen=True)
class DryRunUploadPreview:
    game_url: str
    target_study_id: str | None
    chapter_name: str
    comment_text: str
    status_note: str


@dataclass
class AnalysisRunSummary:
    games_analyzed: int = 0
    mistakes_found: int = 0
    no_major_mistake: int = 0
    flagged_needs_review: int = 0


@dataclass
class PublishRunSummary:
    games_sent: int = 0
    games_recovered_from_study: int = 0
    games_skipped_study_full: int = 0
    games_flagged_needs_review: int = 0
    discrepancies: list[str] = field(default_factory=list)
    dry_run_previews: list[DryRunUploadPreview] = field(default_factory=list)


@dataclass
class SyncSummary:
    player_username: str
    dry_run: bool
    archives_checked: int = 0
    archives_not_modified: int = 0
    games_fetched: int = 0
    games_inserted: int = 0
    games_updated: int = 0
    games_analyzed: int = 0
    mistakes_found: int = 0
    games_sent: int = 0
    games_recovered_from_study: int = 0
    games_skipped_study_full: int = 0
    games_needs_review_in_run: int = 0
    total_games_in_db: int | None = None
    total_losses_in_db: int | None = None
    total_needs_review_in_db: int | None = None
    discrepancies: list[ArchiveReconciliationRow] = field(default_factory=list)
    extra_discrepancies: list[str] = field(default_factory=list)
    review_reasons_in_db: list[ReviewReasonCount] = field(default_factory=list)
    dry_run_games: list[ParsedGame] = field(default_factory=list)
    dry_run_new_games: list[ParsedGame] = field(default_factory=list)
    dry_run_existing_count: int = 0
    dry_run_upload_previews: list[DryRunUploadPreview] = field(default_factory=list)

    @property
    def discrepancy_count(self) -> int:
        return len(self.discrepancies) + len(self.extra_discrepancies)

    def format_report(self) -> str:
        header = "Run summary (dry run — no writes)" if self.dry_run else "Run summary"
        lines = [
            header,
            f"  archives checked:      {self.archives_checked}",
            f"  archives unchanged:    {self.archives_not_modified}",
            f"  fetched:               {self.games_fetched}",
        ]
        if self.dry_run:
            lines.append(f"  would insert:          {len(self.dry_run_new_games)}")
            lines.append(f"  already stored:        {self.dry_run_existing_count}")
            lines.append(f"  would flag for review: {self.games_needs_review_in_run}")
        else:
            lines.append(f"  inserted:              {self.games_inserted}")
            lines.append(f"  already stored:        {self.games_updated}")
        lines.extend(
            [
                f"  analyzed:              {self.games_analyzed}",
                f"  sent:                  {self.games_sent}",
                f"  discrepancies:         {self.discrepancy_count}",
            ]
        )
        if self.mistakes_found:
            lines.append(f"  mistakes found:        {self.mistakes_found}")
        if self.games_recovered_from_study:
            lines.append(f"  recovered from study:  {self.games_recovered_from_study}")
        if self.games_skipped_study_full:
            lines.append(f"  deferred (study full): {self.games_skipped_study_full}")
        if self.total_games_in_db is not None:
            lines.append(f"  total in database:     {self.total_games_in_db}")
        if self.total_losses_in_db is not None:
            lines.append(f"  losses in database:    {self.total_losses_in_db}")
        if self.total_needs_review_in_db is not None:
            lines.append(f"  needs review in db:    {self.total_needs_review_in_db}")

        if self.review_reasons_in_db:
            lines.append("Needs review breakdown:")
            for item in self.review_reasons_in_db:
                lines.append(f"  - {item.game_count}x {item.review_reason}")

        if self.discrepancies or self.extra_discrepancies:
            lines.append("Discrepancy details:")
            for row in self.discrepancies:
                lines.append(
                    f"  - {row.archive_year:04d}-{row.archive_month:02d}: "
                    f"expected {row.expected_game_count}, stored {row.stored_game_count} "
                    f"(diff {row.count_diff:+d})"
                )
            for message in self.extra_discrepancies:
                lines.append(f"  - {message}")

        if self.dry_run and self.dry_run_new_games:
            preview_limit = 10
            lines.append(
                f"Preview of new games to insert (showing up to {preview_limit} of "
                f"{len(self.dry_run_new_games)}):"
            )
            for game in self.dry_run_new_games[:preview_limit]:
                review_tag = f" [NEEDS REVIEW: {game.review_reason}]" if game.needs_review else ""
                lines.append(
                    f"  - {game.game_url} | {game.outcome} | "
                    f"{game.time_class or 'unknown'}{review_tag}"
                )

        if self.dry_run and self.dry_run_upload_previews:
            lines.append(f"Preview of Lichess study uploads ({len(self.dry_run_upload_previews)}):")
            for preview in self.dry_run_upload_previews:
                target = preview.target_study_id or "none"
                lines.append(
                    f"  - [{preview.status_note}] study={target} | {preview.chapter_name} | "
                    f"{preview.game_url}"
                )
                lines.append(f"      comment: {preview.comment_text}")

        return "\n".join(lines)
