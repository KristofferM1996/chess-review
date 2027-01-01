"""Idempotent Lichess study publishing with lost-response read-back and reconciliation."""

from __future__ import annotations

import logging
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime

from chess_review.analyzer import build_annotated_pgn
from chess_review.db import GameRepository
from chess_review.lichess_client import (
    MAX_CHAPTERS_PER_STUDY,
    MIN_RATE_LIMIT_WAIT_SECONDS,
    LichessChapter,
    LichessClient,
    LichessEmptyImportError,
    LichessPermanentError,
    LichessStudyFullError,
    LichessTransientError,
    normalize_chesscom_url,
)
from chess_review.models import (
    DryRunUploadPreview,
    LichessStudyState,
    PendingUploadGame,
    PublishRunSummary,
    StudySnapshot,
)

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    now = datetime.now(UTC).replace(tzinfo=None)
    return now.replace(microsecond=(now.microsecond // 1000) * 1000)


def _find_game_across_snapshots(
    snapshots: dict[str, StudySnapshot],
    game_url: str,
) -> list[LichessChapter]:
    matches: list[LichessChapter] = []
    for snapshot in snapshots.values():
        matches.extend(snapshot.find_by_game_url(game_url))
    return matches


def _pick_available_study(
    study_ids: tuple[str, ...],
    snapshots: dict[str, StudySnapshot],
    full_studies: set[str],
) -> str | None:
    for study_id in study_ids:
        if study_id in full_studies:
            continue
        snapshot = snapshots.get(study_id)
        if snapshot is not None and snapshot.is_full:
            full_studies.add(study_id)
            continue
        return study_id
    return None


def _persist_snapshot_state(
    repo: GameRepository,
    snapshot: StudySnapshot,
    checked_at: datetime,
    *,
    force_full: bool = False,
) -> None:
    repo.upsert_lichess_study(
        LichessStudyState(
            study_id=snapshot.study_id,
            study_name=snapshot.study_name,
            chapter_count=max(snapshot.chapter_count, MAX_CHAPTERS_PER_STUDY)
            if force_full
            else snapshot.chapter_count,
            max_chapters=snapshot.max_chapters,
            is_full=force_full or snapshot.is_full,
            last_checked_at_utc=checked_at,
        )
    )


def _upload_single_game(
    *,
    repo: GameRepository,
    client: LichessClient,
    game: PendingUploadGame,
    study_ids: tuple[str, ...],
    snapshots: dict[str, StudySnapshot],
    full_studies: set[str],
    summary: PublishRunSummary,
    max_retries: int,
    backoff_seconds: float,
    sleep_fn: Callable[[float], None],
    clock: Callable[[], datetime],
) -> None:
    chapter_name, annotated_pgn = build_annotated_pgn(
        raw_pgn=game.pgn,
        game_url=game.game_url,
        player_color=game.player_color,
        mistake_ply=game.mistake_ply,
        mistake_move_number=game.mistake_move_number,
        mistake_san=game.mistake_san,
        best_move_san=game.best_move_san,
        best_move_uci=game.best_move_uci,
        best_line_uci=game.best_line_uci,
        comment_text=game.comment_text,
        opening_name=game.opening_name,
        end_time_utc=game.end_time_utc,
    )

    # Step 1: Always check loaded Lichess studies first so a game is never sent twice.
    existing_chapters = _find_game_across_snapshots(snapshots, game.game_url)
    if existing_chapters:
        chapter = existing_chapters[0]
        repo.mark_upload_sent(
            game_url=game.game_url,
            study_id=chapter.study_id,
            chapter_id=chapter.chapter_id,
            chapter_url=chapter.chapter_url,
            chapter_name=chapter.name or chapter_name,
            confirmed_at=clock(),
        )
        summary.games_recovered_from_study += 1
        logger.info(
            "Recovered existing chapter %s in study %s for %s (no duplicate POST).",
            chapter.chapter_id,
            chapter.study_id,
            game.game_url,
        )
        return

    # Step 2: Select a non-full study (preferring the study from a prior 'sending' attempt if open).
    candidate_studies: list[str] = []
    if game.lichess_study_id and game.lichess_study_id in study_ids:
        candidate_studies.append(game.lichess_study_id)
    for sid in study_ids:
        if sid not in candidate_studies:
            candidate_studies.append(sid)

    while True:
        target_study_id = _pick_available_study(tuple(candidate_studies), snapshots, full_studies)
        if target_study_id is None:
            repo.mark_upload_status(
                game_url=game.game_url,
                upload_status="study_full",
                study_id=game.lichess_study_id,
                chapter_name=chapter_name,
                attempt_at=clock(),
                last_error=(
                    "All configured Lichess studies have reached the 64-chapter limit. "
                    "Add another study ID to LICHESS_STUDY_IDS to continue."
                ),
            )
            summary.games_skipped_study_full += 1
            logger.warning(
                "Skipping %s: all configured Lichess studies are full (64 chapters).",
                game.game_url,
            )
            return

        # Step 3: Persist 'sending' BEFORE sending POST to Lichess.
        total_attempts = max_retries + 1
        study_became_full = False

        for attempt in range(1, total_attempts + 1):
            repo.mark_upload_sending(
                game_url=game.game_url,
                study_id=target_study_id,
                chapter_name=chapter_name,
                attempt_at=clock(),
            )
            try:
                created = client.import_chapter(
                    target_study_id,
                    pgn=annotated_pgn,
                    name=chapter_name,
                    orientation=game.player_color,
                )
            except LichessStudyFullError as exc:
                logger.warning("Study %s is full: %s", target_study_id, exc)
                full_studies.add(target_study_id)
                refreshed = client.export_study(target_study_id)
                snapshots[target_study_id] = refreshed
                _persist_snapshot_state(repo, refreshed, clock(), force_full=True)
                landed = refreshed.find_by_game_url(game.game_url)
                if landed:
                    chapter = landed[0]
                    repo.mark_upload_sent(
                        game_url=game.game_url,
                        study_id=chapter.study_id,
                        chapter_id=chapter.chapter_id,
                        chapter_url=chapter.chapter_url,
                        chapter_name=chapter.name or chapter_name,
                        confirmed_at=clock(),
                    )
                    summary.games_recovered_from_study += 1
                    return
                study_became_full = True
                break
            except LichessTransientError as exc:
                # Response may have been lost AFTER Lichess created the chapter!
                # Record the error on the 'sending' row, wait, then read the study back.
                repo.record_sending_error(
                    game_url=game.game_url,
                    attempt_at=clock(),
                    last_error=str(exc),
                )
                min_wait = MIN_RATE_LIMIT_WAIT_SECONDS if exc.status_code == 429 else 0.0
                backoff = backoff_seconds * (2 ** (attempt - 1))
                delay = max(backoff, exc.retry_after_seconds or 0.0, min_wait)
                logger.warning(
                    "Uncertain/transient Lichess response for %s in study %s (attempt %d/%d): %s. "
                    "Waiting %.1fs then reading study back before retrying.",
                    game.game_url,
                    target_study_id,
                    attempt,
                    total_attempts,
                    exc,
                    delay,
                )
                sleep_fn(delay)

                refreshed = client.export_study(target_study_id)
                snapshots[target_study_id] = refreshed
                _persist_snapshot_state(repo, refreshed, clock())

                landed = refreshed.find_by_game_url(game.game_url)
                if landed:
                    chapter = landed[0]
                    repo.mark_upload_sent(
                        game_url=game.game_url,
                        study_id=chapter.study_id,
                        chapter_id=chapter.chapter_id,
                        chapter_url=chapter.chapter_url,
                        chapter_name=chapter.name or chapter_name,
                        confirmed_at=clock(),
                    )
                    summary.games_recovered_from_study += 1
                    logger.info(
                        "Lost response recovered: %s already arrived as chapter %s in study %s.",
                        game.game_url,
                        chapter.chapter_id,
                        chapter.study_id,
                    )
                    return

                if refreshed.is_full:
                    full_studies.add(target_study_id)
                    study_became_full = True
                    break

                if attempt < total_attempts:
                    continue
                if not isinstance(exc, LichessEmptyImportError):
                    raise
                # The study has room, so this is about the game. Do not let it block the rest.
                repo.mark_upload_status(
                    game_url=game.game_url,
                    upload_status="needs_review",
                    study_id=target_study_id,
                    chapter_name=chapter_name,
                    attempt_at=clock(),
                    last_error=str(exc),
                )
                summary.games_flagged_needs_review += 1
                return
            except LichessPermanentError as exc:
                if exc.status_code == 400:
                    repo.mark_upload_status(
                        game_url=game.game_url,
                        upload_status="needs_review",
                        study_id=target_study_id,
                        chapter_name=chapter_name,
                        attempt_at=clock(),
                        last_error=str(exc),
                    )
                    summary.games_flagged_needs_review += 1
                    logger.error("Lichess rejected %s (HTTP 400): %s", game.game_url, exc)
                    return
                repo.record_sending_error(
                    game_url=game.game_url,
                    attempt_at=clock(),
                    last_error=str(exc),
                )
                raise

            # Step 4: Confirmed created -> persist 'sent' and update cached study snapshot.
            repo.mark_upload_sent(
                game_url=game.game_url,
                study_id=target_study_id,
                chapter_id=created.chapter_id,
                chapter_url=created.chapter_url,
                chapter_name=created.name or chapter_name,
                confirmed_at=clock(),
            )
            created_with_url = LichessChapter(
                study_id=target_study_id,
                chapter_id=created.chapter_id,
                chapter_url=created.chapter_url,
                name=created.name or chapter_name,
                chesscom_urls=(normalize_chesscom_url(game.game_url),),
            )
            snapshot = snapshots[target_study_id]
            updated_snapshot = StudySnapshot(
                study_id=snapshot.study_id,
                study_name=snapshot.study_name,
                chapters=[*snapshot.chapters, created_with_url],
                max_chapters=snapshot.max_chapters,
            )
            snapshots[target_study_id] = updated_snapshot
            _persist_snapshot_state(repo, updated_snapshot, clock())
            summary.games_sent += 1
            logger.info(
                "Uploaded %s to Lichess study %s as chapter %s.",
                game.game_url,
                target_study_id,
                created.chapter_id,
            )
            return

        if not study_became_full:
            return


def reconcile_lichess_studies(
    repo: GameRepository,
    client: LichessClient,
    player_username: str,
    study_ids: tuple[str, ...],
    *,
    persist_study_counts: bool = True,
    known_full_studies: set[str] | None = None,
    fresh_snapshots: dict[str, StudySnapshot] | None = None,
    clock: Callable[[], datetime] = _utc_now,
) -> list[str]:
    """Compare dbo.lichess_uploads against live Lichess studies and return discrepancies.

    Studies in `fresh_snapshots` were read in this run and not changed since, so they are
    not fetched again.
    """
    fresh_snapshots = fresh_snapshots or {}
    discrepancies: list[str] = []
    sent_records = repo.get_sent_uploads(player_username)
    sending_records = repo.get_sending_uploads(player_username)

    all_study_ids: list[str] = list(study_ids)
    for rec in sent_records:
        if rec.lichess_study_id not in all_study_ids:
            all_study_ids.append(rec.lichess_study_id)

    url_occurrences: Counter[str] = Counter()
    chapters_by_study_url: dict[tuple[str, str], list[LichessChapter]] = {}

    for study_id in all_study_ids:
        snapshot = fresh_snapshots.get(study_id) or client.export_study(study_id)
        if persist_study_counts:
            _persist_snapshot_state(
                repo,
                snapshot,
                clock(),
                force_full=bool(known_full_studies and study_id in known_full_studies),
            )
        for chapter in snapshot.chapters:
            for embedded_url in chapter.chesscom_urls:
                url_occurrences[embedded_url] += 1
                chapters_by_study_url.setdefault((study_id, embedded_url), []).append(chapter)

    # 1. Duplicate Chess.com game URLs across chapters in Lichess.
    for url, count in sorted(url_occurrences.items()):
        if count > 1:
            discrepancies.append(
                f"Duplicate chapter in Lichess: {url} appears {count} times across studies."
            )

    # 2. Every DB 'sent' upload must exist in the expected Lichess study with matching chapter ID.
    sent_urls: set[str] = set()
    for rec in sent_records:
        norm_url = normalize_chesscom_url(rec.game_url)
        sent_urls.add(norm_url)
        matching_chapters = chapters_by_study_url.get((rec.lichess_study_id, norm_url), [])
        if not matching_chapters:
            discrepancies.append(
                f"Database marks {rec.game_url} as sent to study {rec.lichess_study_id}, "
                "but no matching chapter was found in Lichess."
            )
        elif not any(ch.chapter_id == rec.lichess_chapter_id for ch in matching_chapters):
            found_ids = ", ".join(ch.chapter_id for ch in matching_chapters)
            discrepancies.append(
                f"Chapter ID mismatch for {rec.game_url} in study {rec.lichess_study_id}: "
                f"database has {rec.lichess_chapter_id}, Lichess has {found_ids}."
            )

    # 3. Every Chess.com game URL found in Lichess should be recorded as 'sent' in DB.
    for url in sorted(url_occurrences):
        if url not in sent_urls:
            discrepancies.append(
                f"Lichess study contains {url}, but dbo.lichess_uploads does not mark it as sent."
            )

    # 4. No upload should remain stuck in 'sending' after a run finishes.
    for stuck in sending_records:
        discrepancies.append(
            f"Upload for {stuck.game_url} is still in 'sending' state "
            f"(study={stuck.lichess_study_id}, attempts={stuck.attempt_count})."
        )

    return discrepancies


def run_publish(
    repo: GameRepository,
    client: LichessClient | None,
    player_username: str,
    study_ids: tuple[str, ...],
    *,
    limit: int = 10,
    game_url: str | None = None,
    dry_run: bool = False,
    max_retries: int = 3,
    backoff_seconds: float = 2.0,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], datetime] = _utc_now,
) -> PublishRunSummary:
    """Publish analyzed lost games with mistakes to Lichess and reconcile DB vs Lichess."""
    normalized_player = player_username.strip().lower()
    if not dry_run and (client is None or not study_ids):
        raise ValueError("Lichess token and at least one study ID are required for publishing.")

    pending = repo.get_games_pending_upload(
        normalized_player,
        limit=limit,
        game_url=game_url,
    )
    summary = PublishRunSummary()

    snapshots: dict[str, StudySnapshot] = {}
    full_studies: set[str] = set()

    if client is not None and study_ids:
        for study_id in study_ids:
            snapshot = client.export_study(study_id)
            snapshots[study_id] = snapshot
            if snapshot.is_full:
                full_studies.add(study_id)
            if not dry_run:
                _persist_snapshot_state(repo, snapshot, clock())

    if dry_run:
        simulated_counts = {sid: snap.chapter_count for sid, snap in snapshots.items()}
        for game in pending:
            chapter_name, _ = build_annotated_pgn(
                raw_pgn=game.pgn,
                game_url=game.game_url,
                player_color=game.player_color,
                mistake_ply=game.mistake_ply,
                mistake_move_number=game.mistake_move_number,
                mistake_san=game.mistake_san,
                best_move_san=game.best_move_san,
                best_move_uci=game.best_move_uci,
                best_line_uci=game.best_line_uci,
                comment_text=game.comment_text,
                opening_name=game.opening_name,
                end_time_utc=game.end_time_utc,
            )
            existing = _find_game_across_snapshots(snapshots, game.game_url)
            if existing:
                summary.dry_run_previews.append(
                    DryRunUploadPreview(
                        game_url=game.game_url,
                        target_study_id=existing[0].study_id,
                        chapter_name=chapter_name,
                        comment_text=game.comment_text,
                        status_note="already in Lichess — would reconcile as sent",
                    )
                )
                continue

            target = None
            for sid in study_ids:
                current_count = simulated_counts.get(sid, 0)
                if current_count < MAX_CHAPTERS_PER_STUDY:
                    target = sid
                    simulated_counts[sid] = current_count + 1
                    break

            note = "would send" if target is not None else "study full (64 chapters)"
            if not study_ids:
                note = "would send (no LICHESS_STUDY_IDS configured yet)"
            summary.dry_run_previews.append(
                DryRunUploadPreview(
                    game_url=game.game_url,
                    target_study_id=target,
                    chapter_name=chapter_name,
                    comment_text=game.comment_text,
                    status_note=note,
                )
            )
        return summary

    assert client is not None
    before_upload = dict(snapshots)
    for game in pending:
        _upload_single_game(
            repo=repo,
            client=client,
            game=game,
            study_ids=study_ids,
            snapshots=snapshots,
            full_studies=full_studies,
            summary=summary,
            max_retries=max_retries,
            backoff_seconds=backoff_seconds,
            sleep_fn=sleep_fn,
            clock=clock,
        )

    summary.discrepancies = reconcile_lichess_studies(
        repo=repo,
        client=client,
        player_username=normalized_player,
        study_ids=study_ids,
        known_full_studies=full_studies,
        # Uploading replaces the snapshot, so an unchanged one means nothing was sent there.
        fresh_snapshots={
            sid: snap for sid, snap in snapshots.items() if snap is before_upload[sid]
        },
        clock=clock,
    )
    return summary
