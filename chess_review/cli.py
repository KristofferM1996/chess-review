"""Command-line entry point for chess-review."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from chess_review.analyzer import StockfishEvaluator, run_analysis, run_analysis_parallel
from chess_review.chesscom_client import ChessComClient, ChessComError
from chess_review.config import ConfigError, load_settings
from chess_review.db import SqlServerRepository, redact_connection_string
from chess_review.lichess_client import LichessClient, LichessError
from chess_review.models import (
    LichessStudyState,
    ReviewGameRow,
    ReviewReasonCount,
    StatusOverview,
    SyncSummary,
)
from chess_review.publisher import reconcile_lichess_studies, run_publish
from chess_review.puzzles import build_practice_puzzles, write_practice_puzzles_json
from chess_review.sync import run_sync, utc_now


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
        help="Analyze unanalyzed lost games with Stockfish to find the first major mistake.",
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
            "Select a deterministic SHA-256 proportional stratified sample across time classes "
            "for --analyze instead of newest-first."
        ),
    )
    parser.add_argument(
        "--depth",
        type=int,
        default=None,
        help="Override Stockfish search depth for --analyze (defaults to ANALYSIS_DEPTH / 14).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of parallel local Stockfish worker processes for --analyze (default: 1).",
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
) -> str:
    lines = [
        "Database status",
        f"  total games:           {overview.total_games}",
        f"  total losses:          {overview.total_losses}",
        f"  games needing review:  {overview.games_needs_review}",
        f"  analyzed losses:       {overview.analyzed_games}",
        f"    mistakes found:      {overview.mistakes_found}",
        f"    no major mistake:    {overview.no_major_mistake}",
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
            require_stockfish=args.analyze,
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
        except Exception as exc:
            safe_target = redact_connection_string(settings.sql_connection_string)
            print(f"Database error ({safe_target}): {exc}", file=sys.stderr)
            return 1
        print(format_status_report(overview, studies))
        return 0

    if args.export_puzzles is not None:
        assert settings.sql_connection_string is not None
        export_limit = args.limit if args.limit is not None else 60
        try:
            with SqlServerRepository.connect(settings.sql_connection_string) as repo:
                candidates = repo.get_practice_puzzle_candidates(settings.chesscom_username)
            puzzles = build_practice_puzzles(candidates, limit=export_limit)
            out_path = write_practice_puzzles_json(puzzles, args.export_puzzles)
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
                rows = repo.reconcile_player(settings.chesscom_username)
                summary.discrepancies = [row for row in rows if row.count_diff != 0]
                counts = repo.count_player_games(settings.chesscom_username)
                reconciled_total = sum(row.stored_game_count for row in rows)
                if reconciled_total != counts.total_games:
                    summary.extra_discrepancies.append(
                        f"Archive view total ({reconciled_total}) disagrees with "
                        f"dbo.games total ({counts.total_games})"
                    )
                summary.total_games_in_db = counts.total_games
                summary.total_losses_in_db = counts.loss_games
                summary.total_needs_review_in_db = counts.needs_review_games
                summary.review_reasons_in_db = repo.get_review_reason_summary(
                    settings.chesscom_username
                )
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
            print(f"Reconciliation failed: {exc}", file=sys.stderr)
            return 1
        print(summary.format_report())
        return 2 if summary.discrepancy_count > 0 else 0

    repo: SqlServerRepository | None = None
    run_id: int | None = None
    summary = SyncSummary(player_username=settings.chesscom_username, dry_run=args.dry_run)

    try:
        if settings.sql_connection_string:
            try:
                repo = SqlServerRepository.connect(
                    settings.sql_connection_string,
                    create_localdb_if_missing=not args.dry_run,
                )
                if not args.dry_run:
                    repo.initialize_schema()
            except Exception as exc:
                if need_db:
                    safe_target = redact_connection_string(settings.sql_connection_string)
                    print(f"Database error ({safe_target}): {exc}", file=sys.stderr)
                    return 1
                logging.getLogger(__name__).info(
                    "Dry run proceeding without database connection (%s).", exc
                )
                repo = None

        if not args.dry_run and repo is not None:
            run_id = repo.start_sync_run(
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
                    repo=repo,
                    player_username=settings.chesscom_username,
                    dry_run=args.dry_run,
                    archive_filter=args.archive,
                    ignore_etag=args.ignore_etag,
                    record_run=False,
                )
        elif not args.dry_run and repo is not None:
            rows = repo.reconcile_player(settings.chesscom_username)
            summary.discrepancies = [row for row in rows if row.count_diff != 0]
            counts = repo.count_player_games(settings.chesscom_username)
            reconciled_total = sum(row.stored_game_count for row in rows)
            if reconciled_total != counts.total_games:
                summary.extra_discrepancies.append(
                    f"Archive view total ({reconciled_total}) disagrees with "
                    f"dbo.games total ({counts.total_games})"
                )
            summary.total_games_in_db = counts.total_games
            summary.total_losses_in_db = counts.loss_games
            summary.total_needs_review_in_db = counts.needs_review_games
            summary.review_reasons_in_db = repo.get_review_reason_summary(
                settings.chesscom_username
            )

        run_limit = args.limit if args.limit is not None else 10

        if args.analyze:
            assert repo is not None
            assert settings.stockfish_path is not None
            effective_depth = args.depth if args.depth is not None else settings.analysis_depth
            stockfish_path = settings.stockfish_path
            if args.workers > 1:
                analysis_summary = run_analysis_parallel(
                    repo=repo,
                    evaluator_factory=lambda: StockfishEvaluator(
                        stockfish_path,
                        depth=effective_depth,
                    ),
                    player_username=settings.chesscom_username,
                    depth=effective_depth,
                    blunder_threshold_cp=settings.blunder_threshold_cp,
                    limit=run_limit,
                    workers=args.workers,
                    game_url=args.game_url,
                    stratified=args.stratified,
                    dry_run=args.dry_run,
                )
            else:
                with StockfishEvaluator(
                    stockfish_path,
                    depth=effective_depth,
                ) as evaluator:
                    analysis_summary = run_analysis(
                        repo=repo,
                        evaluator=evaluator,
                        player_username=settings.chesscom_username,
                        depth=effective_depth,
                        blunder_threshold_cp=settings.blunder_threshold_cp,
                        limit=run_limit,
                        game_url=args.game_url,
                        stratified=args.stratified,
                        dry_run=args.dry_run,
                    )
            summary.games_analyzed = analysis_summary.games_analyzed
            summary.mistakes_found = analysis_summary.mistakes_found
            summary.games_needs_review_in_run += analysis_summary.flagged_needs_review

        if args.publish:
            assert repo is not None
            lichess_client: LichessClient | None = None
            try:
                if settings.lichess_token and settings.lichess_study_ids:
                    lichess_client = LichessClient(
                        token=settings.lichess_token,
                        user_agent=settings.user_agent,
                        timeout_seconds=settings.request_timeout_seconds,
                        max_retries=settings.max_retries,
                    )
                publish_summary = run_publish(
                    repo=repo,
                    client=lichess_client,
                    player_username=settings.chesscom_username,
                    study_ids=settings.lichess_study_ids,
                    limit=run_limit,
                    game_url=args.game_url,
                    dry_run=args.dry_run,
                    max_retries=settings.max_retries,
                )
            finally:
                if lichess_client is not None:
                    lichess_client.close()

            summary.games_sent = publish_summary.games_sent
            summary.games_recovered_from_study = publish_summary.games_recovered_from_study
            summary.games_skipped_study_full = publish_summary.games_skipped_study_full
            summary.games_needs_review_in_run += publish_summary.games_flagged_needs_review
            summary.extra_discrepancies.extend(publish_summary.discrepancies)
            summary.dry_run_upload_previews = publish_summary.dry_run_previews

        if not args.dry_run and repo is not None and run_id is not None:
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
    except (ChessComError, LichessError, FileNotFoundError, ValueError) as exc:
        if not args.dry_run and repo is not None and run_id is not None:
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
                logging.getLogger(__name__).exception("Failed to record run failure in database.")
        print(f"Run failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        if not args.dry_run and repo is not None and run_id is not None:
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
                logging.getLogger(__name__).exception("Failed to record run failure in database.")
        print(f"Unexpected error: {exc}", file=sys.stderr)
        return 1
    finally:
        if repo is not None:
            repo.close()

    print(summary.format_report())
    if summary.discrepancy_count > 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
