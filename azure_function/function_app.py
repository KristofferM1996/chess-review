"""Azure Functions Python v2 timer trigger wrapping the core chess_review pipeline."""

from __future__ import annotations

import logging
import os
import stat
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

from chess_review.analyzer import PositionEvaluator, StockfishEvaluator, run_analysis
from chess_review.chesscom_client import ChessComClient
from chess_review.config import Settings, load_settings
from chess_review.db import GameRepository, SqlServerRepository
from chess_review.lichess_client import LichessClient
from chess_review.models import SyncSummary
from chess_review.publisher import run_publish
from chess_review.sync import run_sync, utc_now

logger = logging.getLogger(__name__)

# Default daily schedule: 04:00 UTC every day.
DAILY_SCHEDULE_CRON = "0 0 4 * * *"


def ensure_executable(path: Path) -> Path:
    """Ensure a bundled Linux Stockfish binary has executable permissions after zip deploy."""
    if os.name != "nt" and path.is_file():
        mode = path.stat().st_mode
        if not (mode & stat.S_IXUSR):
            path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def parse_daily_limit(raw_value: str | None, *, default: int = 10) -> int:
    if not raw_value or not raw_value.strip():
        return default
    value = int(raw_value.strip())
    if value <= 0:
        raise ValueError("DAILY_LIMIT must be a positive integer.")
    return value


def run_daily_pipeline(
    *,
    settings: Settings,
    repo: GameRepository,
    chesscom_client: ChessComClient,
    evaluator_factory: Callable[[], AbstractContextManager[PositionEvaluator]],
    lichess_client: LichessClient | None,
    daily_limit: int = 10,
) -> SyncSummary:
    """Execute one scheduled sync -> Stockfish analysis -> Lichess publish & reconcile run."""
    run_id = repo.start_sync_run(settings.chesscom_username, utc_now(), dry_run=False)
    summary = SyncSummary(player_username=settings.chesscom_username, dry_run=False)

    try:
        summary = run_sync(
            client=chesscom_client,
            repo=repo,
            player_username=settings.chesscom_username,
            dry_run=False,
            record_run=False,
        )

        with evaluator_factory() as evaluator:
            analysis_summary = run_analysis(
                repo=repo,
                evaluator=evaluator,
                player_username=settings.chesscom_username,
                depth=settings.analysis_depth,
                blunder_threshold_cp=settings.blunder_threshold_cp,
                limit=daily_limit,
                dry_run=False,
            )
        summary.games_analyzed = analysis_summary.games_analyzed
        summary.mistakes_found = analysis_summary.mistakes_found
        summary.games_needs_review_in_run += analysis_summary.flagged_needs_review

        if lichess_client is not None and settings.lichess_study_ids:
            publish_summary = run_publish(
                repo=repo,
                client=lichess_client,
                player_username=settings.chesscom_username,
                study_ids=settings.lichess_study_ids,
                limit=daily_limit,
                dry_run=False,
                max_retries=settings.max_retries,
            )
            summary.games_sent = publish_summary.games_sent
            summary.games_recovered_from_study = publish_summary.games_recovered_from_study
            summary.games_skipped_study_full = publish_summary.games_skipped_study_full
            summary.games_needs_review_in_run += publish_summary.games_flagged_needs_review
            summary.extra_discrepancies.extend(publish_summary.discrepancies)

        repo.finish_sync_run(
            run_id,
            finished_at=utc_now(),
            status="completed",
            archives_checked=summary.archives_checked,
            archives_not_modified=summary.archives_not_modified,
            games_fetched=summary.games_fetched,
            games_inserted=summary.games_inserted,
            games_updated=summary.games_updated,
            games_analyzed=summary.games_analyzed,
            games_sent=summary.games_sent,
            games_needs_review=summary.games_needs_review_in_run,
            discrepancy_count=summary.discrepancy_count,
        )
        return summary
    except Exception as exc:
        try:
            repo.finish_sync_run(
                run_id,
                finished_at=utc_now(),
                status="failed",
                archives_checked=summary.archives_checked,
                archives_not_modified=summary.archives_not_modified,
                games_fetched=summary.games_fetched,
                games_inserted=summary.games_inserted,
                games_updated=summary.games_updated,
                games_analyzed=summary.games_analyzed,
                games_sent=summary.games_sent,
                games_needs_review=summary.games_needs_review_in_run,
                discrepancy_count=summary.discrepancy_count,
                error_message=str(exc),
            )
        except Exception:
            logger.exception("Failed to record failed timer run in dbo.sync_runs.")
        raise


try:
    import azure.functions as func
except ImportError:  # pragma: no cover - allows offline unit testing without azure-functions
    func = None


if func is not None:  # pragma: no cover - Azure runtime binding
    app = func.FunctionApp()

    @app.timer_trigger(
        schedule=DAILY_SCHEDULE_CRON,
        arg_name="timer",
        run_on_startup=False,
        use_monitor=True,
    )
    def daily_chess_review(timer: func.TimerRequest) -> None:
        if timer.past_due:
            logger.warning("Timer trigger is past due; running catch-up sync now.")

        settings = load_settings(
            require_username=True,
            require_db=True,
            require_stockfish=True,
            require_lichess=True,
        )
        assert settings.sql_connection_string is not None
        assert settings.stockfish_path is not None
        assert settings.lichess_token is not None

        stockfish_path = ensure_executable(settings.stockfish_path)
        daily_limit = parse_daily_limit(os.environ.get("DAILY_LIMIT"), default=10)

        with (
            SqlServerRepository.connect(settings.sql_connection_string) as repo,
            ChessComClient(
                user_agent=settings.user_agent,
                timeout_seconds=settings.request_timeout_seconds,
                max_retries=settings.max_retries,
                backoff_seconds=settings.retry_backoff_seconds,
            ) as chesscom_client,
            LichessClient(
                token=settings.lichess_token,
                user_agent=settings.user_agent,
                timeout_seconds=settings.request_timeout_seconds,
                max_retries=settings.max_retries,
            ) as lichess_client,
        ):
            summary = run_daily_pipeline(
                settings=settings,
                repo=repo,
                chesscom_client=chesscom_client,
                evaluator_factory=lambda: StockfishEvaluator(
                    stockfish_path,
                    depth=settings.analysis_depth,
                ),
                lichess_client=lichess_client,
                daily_limit=daily_limit,
            )

        logger.info("Scheduled run finished:\n%s", summary.format_report())
        if summary.discrepancy_count > 0:
            raise RuntimeError(
                f"Reconciliation detected {summary.discrepancy_count} discrepancy(ies)."
            )
