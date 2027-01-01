"""Command-line entry point for chess-review."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from chess_review.analyzer import StockfishEvaluator, run_analysis_parallel
from chess_review.chesscom_client import ChessComClient, ChessComError
from chess_review.config import DEFAULT_ANALYSIS_DEPTH, ConfigError, load_settings
from chess_review.db import SqlServerRepository, redact_connection_string
from chess_review.lichess_client import LichessClient, LichessError
from chess_review.models import (
    AnalysisSettings,
    LastRun,
    LichessStudyState,
    ReviewGameRow,
    ReviewReasonCount,
    StatusOverview,
    SyncSummary,
)
from chess_review.publisher import reconcile_lichess_studies, run_publish
from chess_review.puzzles import (
    PUZZLE_DEPTH,
    build_practice_puzzles,
    write_practice_puzzles_json,
)
from chess_review.sync import reconcile_database, record_run_result, run_sync, utc_now


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chess-review",
        description="Sync Chess.com games to SQL Server, analyze losses with Stockfish, "
        "and publish mistakes to a private Lichess study.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be stored, analyzed, or sent without writing to SQL or Lichess.",
    )
    parser.add_argument(
        "--init-db",
        action="store_true",
        help=(
            "Create the LocalDB database (if needed), apply the T-SQL schema and views, then exit."
        ),
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Show a local database status overview (games, analysis, studies, uploads) and exit.",
    )
    parser.add_argument(
        "--show-review",
        action="store_true",
        help="List games currently marked for review in the database and exit.",
    )
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help="Run read-only reconciliation on SQL archives and (if configured) Lichess studies.",
    )
    parser.add_argument(
        "--skip-sync",
        action="store_true",
        help="Skip fetching from Chess.com (useful when running --analyze or --publish only).",
    )
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="Analyze unanalyzed games with Stockfish to find your first major mistake.",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Publish analyzed lost games with mistakes to Lichess and reconcile studies.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help=(
            "Maximum number of games to analyze/publish (default: 10) or puzzles to export "
            "with --export-puzzles (default: 60)."
        ),
    )
    parser.add_argument(
        "--stratified",
        action="store_true",
        help=(
            "Analyze a random sample of rated losses instead of newest-first, with the same "
            "share of each time class as all losses. --limit is the size of the whole sample. "
            "The sample is stored, so later runs keep the same games."
        ),
    )
    parser.add_argument(
        "--outcome",
        choices=("loss", "draw", "win", "all"),
        default="loss",
        help="Which games --analyze looks at (default: loss). Only losses are published.",
    )
    parser.add_argument(
        "--reanalyze",
        action="store_true",
        help=(
            "With --analyze: redo games that were analyzed with another engine, depth, "
            "blunder threshold or analysis version than the current one."
        ),
    )
    parser.add_argument(
        "--depth",
        type=int,
        default=None,
        help=(
            "Override Stockfish search depth for --analyze (defaults to ANALYSIS_DEPTH or "
            f"{DEFAULT_ANALYSIS_DEPTH}) or --export-puzzles (defaults to {PUZZLE_DEPTH})."
        ),
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of parallel local Stockfish processes (default: 1).",
    )
    parser.add_argument(
        "--game-url",
        default=None,
        help="Restrict --analyze and/or --publish to one specific Chess.com game URL.",
    )
    parser.add_argument(
        "--archive",
        metavar="YYYY-MM",
        default=None,
        help="Only check one specific monthly Chess.com archive (e.g. 2026-12).",
    )
    parser.add_argument(
        "--ignore-etag",
        action="store_true",
        help="Ignore cached ETag headers and re-fetch archives from Chess.com.",
    )
    parser.add_argument(
        "--export-puzzles",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            "Export anonymized, chess-verified Stockfish mistake puzzles to JSON "
            "for the React/TypeScript practice app and exit."
        ),
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional path to a .env file (defaults to .env in the current directory).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable detailed progress logging.",
    )
    return parser


def _configure_logging(verbose: bool) -> None:
    level = logging.INFO if verbose else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(levelname)s %(name)s: %(message)s",
    )


def format_review_report(
    reasons: list[ReviewReasonCount],
    games: list[ReviewGameRow],
) -> str:
    if not games:
        return "No games currently marked for review."

    lines = [f"Games needing review: {len(games)}", "Breakdown by reason:"]
    for item in reasons:
        lines.append(f"  - {item.game_count}x {item.review_reason}")
    lines.append("Games:")
    for game in games:
        lines.append(
            f"  - {game.archive_year:04d}-{game.archive_month:02d} | "
            f"{game.game_url} | {game.outcome} | {game.review_reason}"
        )
    return "\n".join(lines)


def format_status_report(
    overview: StatusOverview,
    studies: list[LichessStudyState],
    last_run: LastRun | None = None,
) -> str:
    lines = [
        "Database status",
        f"  total games:           {overview.total_games}",
        f"  total losses:          {overview.total_losses}",
        f"  games needing review:  {overview.games_needs_review}",
        f"  analyzed games:        {overview.analyzed_games}",
        f"    mistakes found:      {overview.mistakes_found}",
        f"    no major mistake:    {overview.no_major_mistake}",
        f"    needs review:        {overview.analyses_needs_review}",
        f"  pending analysis:      {overview.pending_analysis}",
        f"  Lichess sent:          {overview.uploads_sent}",
        f"  Lichess sending:       {overview.uploads_sending}",
        f"  Lichess study full:    {overview.uploads_study_full}",
        f"  Lichess needs review:  {overview.uploads_needs_review}",
        f"  pending upload:        {overview.pending_upload}",
    ]
    if studies:
        lines.append("Tracked Lichess studies:")
        for study in studies:
            full_tag = " [FULL]" if study.is_full else ""
            name_part = f" ({study.study_name})" if study.study_name else ""
            lines.append(
                f"  - {study.study_id}{name_part}: "
                f"{study.chapter_count}/{study.max_chapters} chapters{full_tag}"
            )
    if last_run is not None:
        lines.append(f"Last run: {last_run.started_at_utc:%Y-%m-%d %H:%M} UTC, {last_run.status}")
        if last_run.duration_seconds is not None:
            lines.append(
                f"  duration:              {last_run.duration_seconds} s "
                f"(at most {last_run.max_gb_seconds:.0f} GB-seconds in Azure)"
            )
        if last_run.pending_analysis is not None:
            lines.append(f"  failed analyses:       {last_run.analyses_failed}")
            lines.append(f"  still to analyze:      {last_run.pending_analysis}")
            lines.append(f"  still to upload:       {last_run.pending_upload}")
        if last_run.error_message:
            lines.append(f"  error:                 {last_run.error_message}")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)

    if args.limit is not None and args.limit <= 0:
        print("Configuration error: --limit must be a positive integer.", file=sys.stderr)
        return 1
    if args.workers <= 0:
        print("Configuration error: --workers must be a positive integer.", file=sys.stderr)
        return 1
    if args.depth is not None and args.depth <= 0:
        print("Configuration error: --depth must be a positive integer.", file=sys.stderr)
        return 1

    need_db = (
        not args.dry_run
        or args.init_db
        or args.status
        or args.show_review
        or args.reconcile
        or args.analyze
        or args.publish
        or args.export_puzzles is not None
    )
    try:
        settings = load_settings(
            env_file=args.env_file,
            require_username=not args.init_db,
            require_db=need_db,
            require_stockfish=args.analyze or args.export_puzzles is not None,
            require_lichess=args.publish and not args.dry_run,
        )
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1

    if args.init_db:
        assert settings.sql_connection_string is not None
        try:
            with SqlServerRepository.connect(
                settings.sql_connection_string,
                create_localdb_if_missing=True,
            ) as repo:
                repo.initialize_schema()
                repo.initialize_report_views()
        except Exception as exc:
            safe_target = redact_connection_string(settings.sql_connection_string)
            print(f"Database initialization failed ({safe_target}): {exc}", file=sys.stderr)
            return 1
        print("Database schema and views initialized successfully.")
        return 0

    if args.status:
        assert settings.sql_connection_string is not None
        try:
            with SqlServerRepository.connect(settings.sql_connection_string) as repo:
                overview = repo.get_status_overview(settings.chesscom_username)
                studies = repo.get_lichess_studies()
                last_run = repo.get_last_run(settings.chesscom_username)
        except Exception as exc:
            safe_target = redact_connection_string(settings.sql_connection_string)
            print(f"Database error ({safe_target}): {exc}", file=sys.stderr)
            return 1
        print(format_status_report(overview, studies, last_run))
        return 0

    if args.export_puzzles is not None:
        assert settings.sql_connection_string is not None
        assert settings.stockfish_path is not None
        export_limit = args.limit if args.limit is not None else 60
        try:
            with SqlServerRepository.connect(settings.sql_connection_string) as repo:
                candidates = repo.get_practice_puzzle_candidates(settings.chesscom_username)
            puzzle_depth = args.depth if args.depth is not None else PUZZLE_DEPTH
            stockfish_path = settings.stockfish_path
            puzzles, engine_name = build_practice_puzzles(
                candidates,
                lambda: StockfishEvaluator(
                    stockfish_path, depth=puzzle_depth, move_time_limit_seconds=60
                ),
                limit=export_limit,
                workers=args.workers,
            )
            out_path = write_practice_puzzles_json(
                puzzles, args.export_puzzles, engine=f"{engine_name} (depth {puzzle_depth})"
            )
        except Exception as exc:
            safe_target = redact_connection_string(settings.sql_connection_string)
            print(f"Puzzle export failed ({safe_target}): {exc}", file=sys.stderr)
            return 1
        print(f"Exported {len(puzzles)} anonymized practice puzzles to {out_path}.")
        return 0

    if args.show_review:
        assert settings.sql_connection_string is not None
        try:
            with SqlServerRepository.connect(settings.sql_connection_string) as repo:
                reasons = repo.get_review_reason_summary(settings.chesscom_username)
                games = repo.list_games_needing_review(settings.chesscom_username)
        except Exception as exc:
            safe_target = redact_connection_string(settings.sql_connection_string)
            print(f"Database error ({safe_target}): {exc}", file=sys.stderr)
            return 1
        print(format_review_report(reasons, games))
        return 0

    if args.reconcile:
        assert settings.sql_connection_string is not None
        summary = SyncSummary(player_username=settings.chesscom_username, dry_run=False)
        try:
            with SqlServerRepository.connect(settings.sql_connection_string) as repo:
                reconcile_database(repo, summary, settings.chesscom_username)
                if settings.lichess_token and settings.lichess_study_ids:
                    with LichessClient(
                        token=settings.lichess_token,
                        user_agent=settings.user_agent,
                        timeout_seconds=settings.request_timeout_seconds,
                        max_retries=settings.max_retries,
                    ) as lichess_client:
                        summary.extra_discrepancies.extend(
                            reconcile_lichess_studies(
                                repo=repo,
                                client=lichess_client,
                                player_username=settings.chesscom_username,
                                study_ids=settings.lichess_study_ids,
                                persist_study_counts=False,
                            )
                        )
        except Exception as exc:
            safe_target = redact_connection_string(settings.sql_connection_string)
            print(f"Reconciliation failed ({safe_target}): {exc}", file=sys.stderr)
            return 1
        print(summary.format_report())
        return 2 if summary.discrepancy_count > 0 else 0

    run_repo: SqlServerRepository | None = None
    run_id: int | None = None
    summary = SyncSummary(player_username=settings.chesscom_username, dry_run=args.dry_run)

    try:
        if settings.sql_connection_string:
            try:
                run_repo = SqlServerRepository.connect(
                    settings.sql_connection_string,
                    create_localdb_if_missing=not args.dry_run,
                )
                if not args.dry_run:
                    run_repo.initialize_schema()
            except Exception as exc:
                if need_db:
                    safe_target = redact_connection_string(settings.sql_connection_string)
                    print(f"Database error ({safe_target}): {exc}", file=sys.stderr)
                    return 1
                logging.getLogger(__name__).info(
                    "Dry run proceeding without database connection (%s).", exc
                )
                run_repo = None

        if not args.dry_run and run_repo is not None:
            run_id = run_repo.start_sync_run(
                settings.chesscom_username,
                utc_now(),
                dry_run=False,
            )

        if not args.skip_sync:
            with ChessComClient(
                user_agent=settings.user_agent,
                timeout_seconds=settings.request_timeout_seconds,
                max_retries=settings.max_retries,
                backoff_seconds=settings.retry_backoff_seconds,
            ) as client:
                summary = run_sync(
                    client=client,
                    repo=run_repo,
                    player_username=settings.chesscom_username,
                    dry_run=args.dry_run,
                    archive_filter=args.archive,
                    ignore_etag=args.ignore_etag,
                    record_run=False,
                )
        elif not args.dry_run and run_repo is not None:
            reconcile_database(run_repo, summary, settings.chesscom_username)

        run_limit = args.limit if args.limit is not None else 10

        if args.analyze:
            assert run_repo is not None
            assert settings.stockfish_path is not None
            effective_depth = args.depth if args.depth is not None else settings.analysis_depth
            stockfish_path = settings.stockfish_path

            def start_stockfish() -> StockfishEvaluator:
                return StockfishEvaluator(stockfish_path, depth=effective_depth)

            outdated_for: AnalysisSettings | None = None
            if args.reanalyze:
                with start_stockfish() as evaluator:
                    outdated_for = AnalysisSettings(
                        engine_name=evaluator.engine_name,
                        depth=effective_depth,
                        blunder_threshold_cp=settings.blunder_threshold_cp,
                    )
            analysis_summary = run_analysis_parallel(
                repo=run_repo,
                evaluator_factory=start_stockfish,
                player_username=settings.chesscom_username,
                depth=effective_depth,
                blunder_threshold_cp=settings.blunder_threshold_cp,
                limit=run_limit,
                workers=args.workers,
                game_url=args.game_url,
                stratified=args.stratified,
                outcome=None if args.outcome == "all" else args.outcome,
                outdated_for=outdated_for,
                dry_run=args.dry_run,
            )
            summary.games_analyzed = analysis_summary.games_analyzed
            summary.mistakes_found = analysis_summary.mistakes_found
            summary.games_needs_review_in_run += analysis_summary.flagged_needs_review

        if args.publish:
            assert run_repo is not None
            upload_client: LichessClient | None = None
            try:
                if settings.lichess_token and settings.lichess_study_ids:
                    upload_client = LichessClient(
                        token=settings.lichess_token,
                        user_agent=settings.user_agent,
                        timeout_seconds=settings.request_timeout_seconds,
                        max_retries=settings.max_retries,
                    )
                publish_summary = run_publish(
                    repo=run_repo,
                    client=upload_client,
                    player_username=settings.chesscom_username,
                    study_ids=settings.lichess_study_ids,
                    limit=run_limit,
                    game_url=args.game_url,
                    dry_run=args.dry_run,
                    max_retries=settings.max_retries,
                )
            finally:
                if upload_client is not None:
                    upload_client.close()

            summary.games_sent = publish_summary.games_sent
            summary.games_recovered_from_study = publish_summary.games_recovered_from_study
            summary.games_skipped_study_full = publish_summary.games_skipped_study_full
            summary.games_needs_review_in_run += publish_summary.games_flagged_needs_review
            summary.extra_discrepancies.extend(publish_summary.discrepancies)
            summary.dry_run_upload_previews = publish_summary.dry_run_previews

        if run_repo is not None and run_id is not None:
            record_run_result(run_repo, run_id, summary, finished_at=utc_now())
    except Exception as exc:
        if run_repo is not None and run_id is not None:
            try:
                record_run_result(run_repo, run_id, summary, finished_at=utc_now(), error=exc)
            except Exception:
                logging.getLogger(__name__).exception("Failed to record run failure in database.")
        expected = (ChessComError, LichessError, FileNotFoundError, ValueError)
        label = "Run failed" if isinstance(exc, expected) else "Unexpected error"
        print(f"{label}: {exc}", file=sys.stderr)
        return 1
    finally:
        if run_repo is not None:
            run_repo.close()

    print(summary.format_report())
    if summary.discrepancy_count > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
