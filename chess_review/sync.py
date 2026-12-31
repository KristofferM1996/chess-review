"""Orchestration for fetching Chess.com games, persisting atomically, and reconciling."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime

from chess_review.chesscom_client import ChessComClient
from chess_review.db import GameRepository
from chess_review.models import ArchiveSyncState, SyncSummary
from chess_review.parser import parse_archive_games

logger = logging.getLogger(__name__)


def utc_now() -> datetime:
    """Return current UTC timestamp truncated to milliseconds for DATETIME2(3)."""
    now = datetime.now(UTC).replace(tzinfo=None)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def _normalize_archive_filter(archive_filter: str | None) -> tuple[int, int] | None:
    if archive_filter is None:
        return None
    match = re.fullmatch(r"\s*(\d{4})[-/](\d{2})\s*", archive_filter)
    if not match:
        raise ValueError("archive_filter must be formatted as YYYY-MM or YYYY/MM.")
    year, month = int(match.group(1)), int(match.group(2))
    if not (1 <= month <= 12):
        raise ValueError("archive_filter month must be between 01 and 12.")
    return year, month


def run_sync(
    client: ChessComClient,
    repo: GameRepository | None,
    player_username: str,
    *,
    dry_run: bool = False,
    archive_filter: str | None = None,
    ignore_etag: bool = False,
    record_run: bool = True,
    clock: Callable[[], datetime] = utc_now,
) -> SyncSummary:
    """Fetch Chess.com archives sequentially, persist atomically, and reconcile counts."""
    normalized_player = player_username.strip().lower()
    if not normalized_player:
        raise ValueError("player_username must not be empty.")
    if not dry_run and repo is None:
        raise ValueError("A database repository is required when dry_run is False.")

    filter_ym = _normalize_archive_filter(archive_filter)
    summary = SyncSummary(player_username=normalized_player, dry_run=dry_run)

    run_id: int | None = None
    existing_sync_map: dict[str, ArchiveSyncState] = {}
    existing_game_urls: set[str] = set()

    if repo is not None:
        if not dry_run:
            if record_run:
                run_id = repo.start_sync_run(normalized_player, clock(), dry_run=False)
            existing_sync_map = repo.get_archive_sync_map(normalized_player)
        else:
            try:
                existing_sync_map = repo.get_archive_sync_map(normalized_player)
                existing_game_urls = repo.get_existing_game_urls(normalized_player)
            except Exception:
                logger.info("Dry run: skipping cached database lookup (database not initialized).")
                existing_sync_map = {}
                existing_game_urls = set()

    try:
        archives = client.list_archives(normalized_player)
        if filter_ym is not None:
            archives = [a for a in archives if (a.year, a.month) == filter_ym]

        for archive in archives:
            summary.archives_checked += 1
            cached = existing_sync_map.get(archive.archive_url)
            etag_to_send = None if ignore_etag or cached is None else cached.etag

            fetch_result = client.fetch_archive(archive, etag=etag_to_send)
            fetched_at = clock()

            if fetch_result.is_not_modified:
                summary.archives_not_modified += 1
                logger.info("Archive %s unchanged (HTTP 304).", archive.label)
                if not dry_run and repo is not None:
                    repo.record_archive_not_modified(archive, fetch_result.etag, fetched_at)
                continue

            parsed_games = parse_archive_games(
                fetch_result.raw_games,
                player_username=normalized_player,
                archive=archive,
            )
            review_count = sum(1 for game in parsed_games if game.needs_review)
            summary.games_fetched += len(fetch_result.raw_games)
            summary.games_needs_review_in_run += review_count

            if dry_run:
                summary.dry_run_games.extend(parsed_games)
                for game in parsed_games:
                    if game.game_url in existing_game_urls:
                        summary.dry_run_existing_count += 1
                    else:
                        summary.dry_run_new_games.append(game)
                        existing_game_urls.add(game.game_url)
                logger.info(
                    "Dry run: archive %s returned %d games (%d flagged for review).",
                    archive.label,
                    len(fetch_result.raw_games),
                    review_count,
                )
            elif repo is not None:
                inserted, updated = repo.save_archive_and_games(
                    archive=archive,
                    player_username=normalized_player,
                    etag=fetch_result.etag,
                    fetched_at=fetched_at,
                    raw_game_count=len(fetch_result.raw_games),
                    games=parsed_games,
                )
                summary.games_inserted += inserted
                summary.games_updated += updated
                logger.info(
                    "Archive %s synced: %d fetched (%d inserted, %d already stored, %d review).",
                    archive.label,
                    len(fetch_result.raw_games),
                    inserted,
                    updated,
                    review_count,
                )

        if not dry_run and repo is not None:
            reconciliation_rows = repo.reconcile_player(normalized_player)
            summary.discrepancies = [row for row in reconciliation_rows if row.count_diff != 0]

            if filter_ym is None:
                synced_urls = {row.archive_url for row in reconciliation_rows}
                for archive in archives:
                    if archive.archive_url not in synced_urls:
                        summary.extra_discrepancies.append(
                            f"Archive {archive.label} returned by Chess.com is missing "
                            "from dbo.archive_sync"
                        )

            counts = repo.count_player_games(normalized_player)
            reconciled_total = sum(row.stored_game_count for row in reconciliation_rows)
            if reconciled_total != counts.total_games:
                summary.extra_discrepancies.append(
                    f"Archive view total ({reconciled_total}) disagrees with dbo.games total "
                    f"({counts.total_games})"
                )

            summary.total_games_in_db = counts.total_games
            summary.total_losses_in_db = counts.loss_games
            summary.total_needs_review_in_db = counts.needs_review_games
            summary.review_reasons_in_db = repo.get_review_reason_summary(normalized_player)

            if run_id is not None:
                repo.finish_sync_run(
                    run_id,
                    finished_at=clock(),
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
        if not dry_run and repo is not None and run_id is not None:
            try:
                repo.finish_sync_run(
                    run_id,
                    finished_at=clock(),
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
                logger.exception("Failed to record sync run failure in database.")
        raise
