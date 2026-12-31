"""Offline end-to-end tests for sync orchestration, idempotency, dry-run, and reconciliation."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

import httpx
import pytest

from chess_review.chesscom_client import ChessComClient, ChessComTransientError
from chess_review.models import (
    ArchiveReconciliationRow,
    ArchiveRef,
    ArchiveSyncState,
    ParsedGame,
    PlayerGameCounts,
    ReviewGameRow,
    ReviewReasonCount,
)
from chess_review.sync import run_sync
from tests.fixtures import SAMPLE_DRAW_PGN, SAMPLE_LOSS_PGN, SAMPLE_WIN_PGN, make_game_payload


class InMemoryRepository:
    """Transactional in-memory implementation of GameRepository for offline tests."""

    def __init__(self, *, fail_on_game_url: str | None = None) -> None:
        self.archives: dict[str, ArchiveSyncState] = {}
        self.archive_players: dict[str, str] = {}
        self.archive_ym: dict[str, tuple[int, int]] = {}
        self.games: dict[str, ParsedGame] = {}
        self.sync_runs: list[dict[str, object]] = []
        self.fail_on_game_url = fail_on_game_url
        self.write_calls = 0

    def initialize_schema(self) -> None:
        return None

    def get_archive_sync_map(self, player_username: str) -> dict[str, ArchiveSyncState]:
        return {
            url: state
            for url, state in self.archives.items()
            if self.archive_players.get(url) == player_username
        }

    def get_existing_game_urls(self, player_username: str) -> set[str]:
        return {url for url, game in self.games.items() if game.player_username == player_username}

    def save_archive_and_games(
        self,
        archive: ArchiveRef,
        player_username: str,
        etag: str | None,
        fetched_at: datetime,
        raw_game_count: int,
        games: list[ParsedGame],
    ) -> tuple[int, int]:
        self.write_calls += 1
        staged_games = dict(self.games)
        inserted = 0
        updated = 0
        for game in games:
            if self.fail_on_game_url and game.game_url == self.fail_on_game_url:
                raise RuntimeError("Simulated database failure mid-archive")
            if game.game_url in staged_games:
                updated += 1
            else:
                inserted += 1
            staged_games[game.game_url] = game

        self.archives[archive.archive_url] = ArchiveSyncState(
            archive_url=archive.archive_url,
            etag=etag,
            last_fetched_at=fetched_at,
            last_http_status=200,
            last_seen_game_count=raw_game_count,
        )
        self.archive_players[archive.archive_url] = player_username
        self.archive_ym[archive.archive_url] = (archive.year, archive.month)
        self.games = staged_games
        return inserted, updated

    def record_archive_not_modified(
        self,
        archive: ArchiveRef,
        etag: str | None,
        fetched_at: datetime,
    ) -> None:
        self.write_calls += 1
        existing = self.archives[archive.archive_url]
        self.archives[archive.archive_url] = ArchiveSyncState(
            archive_url=archive.archive_url,
            etag=etag or existing.etag,
            last_fetched_at=fetched_at,
            last_http_status=304,
            last_seen_game_count=existing.last_seen_game_count,
        )

    def start_sync_run(
        self,
        player_username: str,
        started_at: datetime,
        *,
        dry_run: bool,
    ) -> int:
        self.write_calls += 1
        run_id = len(self.sync_runs) + 1
        self.sync_runs.append(
            {
                "run_id": run_id,
                "player_username": player_username,
                "started_at": started_at,
                "dry_run": dry_run,
                "status": "running",
            }
        )
        return run_id

    def finish_sync_run(
        self,
        run_id: int,
        *,
        finished_at: datetime,
        status: str,
        archives_checked: int,
        archives_not_modified: int,
        games_fetched: int,
        games_inserted: int,
        games_updated: int,
        games_analyzed: int,
        games_sent: int,
        games_needs_review: int,
        discrepancy_count: int,
        error_message: str | None = None,
    ) -> None:
        self.write_calls += 1
        self.sync_runs[run_id - 1].update(
            {
                "finished_at": finished_at,
                "status": status,
                "archives_checked": archives_checked,
                "archives_not_modified": archives_not_modified,
                "games_fetched": games_fetched,
                "games_inserted": games_inserted,
                "games_updated": games_updated,
                "games_analyzed": games_analyzed,
                "games_sent": games_sent,
                "games_needs_review": games_needs_review,
                "discrepancy_count": discrepancy_count,
                "error_message": error_message,
            }
        )

    def reconcile_player(self, player_username: str) -> list[ArchiveReconciliationRow]:
        rows: list[ArchiveReconciliationRow] = []
        for url, state in self.archives.items():
            if self.archive_players.get(url) != player_username:
                continue
            year, month = self.archive_ym[url]
            archive_games = [g for g in self.games.values() if g.archive_url == url]
            stored = len(archive_games)
            needs_review = sum(1 for g in archive_games if g.needs_review)
            rows.append(
                ArchiveReconciliationRow(
                    archive_url=url,
                    archive_year=year,
                    archive_month=month,
                    expected_game_count=state.last_seen_game_count,
                    stored_game_count=stored,
                    needs_review_count=needs_review,
                    count_diff=stored - state.last_seen_game_count,
                )
            )
        rows.sort(key=lambda r: (r.archive_year, r.archive_month))
        return rows

    def count_player_games(self, player_username: str) -> PlayerGameCounts:
        player_games = [g for g in self.games.values() if g.player_username == player_username]
        return PlayerGameCounts(
            total_games=len(player_games),
            loss_games=sum(1 for g in player_games if g.outcome == "loss"),
            needs_review_games=sum(1 for g in player_games if g.needs_review),
        )

    def get_review_reason_summary(self, player_username: str) -> list[ReviewReasonCount]:
        reasons = Counter(
            g.review_reason
            for g in self.games.values()
            if g.player_username == player_username and g.needs_review and g.review_reason
        )
        return [
            ReviewReasonCount(review_reason=reason, game_count=count)
            for reason, count in sorted(reasons.items(), key=lambda item: (-item[1], item[0]))
        ]

    def list_games_needing_review(self, player_username: str) -> list[ReviewGameRow]:
        rows: list[ReviewGameRow] = []
        for game in self.games.values():
            if game.player_username != player_username or not game.needs_review:
                continue
            year, month = self.archive_ym[game.archive_url]
            rows.append(
                ReviewGameRow(
                    game_url=game.game_url,
                    archive_year=year,
                    archive_month=month,
                    outcome=game.outcome,
                    rules=game.rules,
                    time_class=game.time_class,
                    ply_count=game.ply_count,
                    review_reason=game.review_reason or "",
                )
            )
        return rows


def _build_mock_transport(
    *,
    extra_feb_games: list[dict[str, object]] | None = None,
    fail_feb: bool = False,
) -> httpx.MockTransport:
    jan_games = [
        make_game_payload(
            url="https://www.chess.com/game/live/100001",
            pgn=SAMPLE_WIN_PGN,
        ),
        make_game_payload(
            url="https://www.chess.com/game/live/100002",
            white_user="carol_rook",
            white_result="win",
            black_user="alice_chess",
            black_result="checkmated",
            pgn=SAMPLE_LOSS_PGN,
        ),
    ]
    feb_games = [
        make_game_payload(
            url="https://www.chess.com/game/live/100003",
            white_user="alice_chess",
            white_result="agreed",
            black_user="dave_bishop",
            black_result="agreed",
            pgn=SAMPLE_DRAW_PGN,
            end_time=1770028800,
        ),
        *(extra_feb_games or []),
    ]

    etags = {
        "/pub/player/alice_chess/games/2026/01": 'W/"jan-v1"',
        "/pub/player/alice_chess/games/2026/02": 'W/"feb-v2"' if extra_feb_games else 'W/"feb-v1"',
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/pub/player/alice_chess/games/archives":
            return httpx.Response(
                200,
                json={
                    "archives": [
                        "https://api.chess.com/pub/player/alice_chess/games/2026/01",
                        "https://api.chess.com/pub/player/alice_chess/games/2026/02",
                    ]
                },
            )
        if path.endswith("/02") and fail_feb:
            return httpx.Response(503)
        if path in etags:
            if request.headers.get("if-none-match") == etags[path]:
                return httpx.Response(304, headers={"ETag": etags[path]})
            games = jan_games if path.endswith("/01") else feb_games
            return httpx.Response(200, json={"games": games}, headers={"ETag": etags[path]})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_two_consecutive_runs_produce_same_game_count_with_etag_304() -> None:
    repo = InMemoryRepository()
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with ChessComClient(transport=_build_mock_transport(), sleep_fn=lambda _: None) as client:
        first = run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)
        second = run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)

    assert first.archives_checked == 2
    assert first.archives_not_modified == 0
    assert first.games_fetched == 3
    assert first.games_inserted == 3
    assert first.games_updated == 0
    assert first.total_games_in_db == 3
    assert first.total_losses_in_db == 1
    assert first.discrepancy_count == 0

    assert second.archives_checked == 2
    assert second.archives_not_modified == 2
    assert second.games_fetched == 0
    assert second.games_inserted == 0
    assert second.total_games_in_db == 3
    assert second.discrepancy_count == 0


def test_two_consecutive_runs_with_200_refetch_are_idempotent() -> None:
    repo = InMemoryRepository()
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with ChessComClient(transport=_build_mock_transport(), sleep_fn=lambda _: None) as client:
        first = run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)
        second = run_sync(
            client,
            repo,
            "alice_chess",
            ignore_etag=True,
            clock=lambda: fixed_time,
        )

    assert first.total_games_in_db == 3
    assert second.games_fetched == 3
    assert second.games_inserted == 0
    assert second.games_updated == 3
    assert second.total_games_in_db == 3
    assert second.discrepancy_count == 0


def test_dry_run_makes_zero_writes_and_reports_only_truly_new_games() -> None:
    repo = InMemoryRepository()
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    # First sync populates 3 existing games.
    with ChessComClient(transport=_build_mock_transport(), sleep_fn=lambda _: None) as client:
        run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)

    writes_before_dry_run = repo.write_calls
    new_game = make_game_payload(
        url="https://www.chess.com/game/live/100004",
        pgn=SAMPLE_WIN_PGN,
        end_time=1770115200,
    )
    updated_transport = _build_mock_transport(extra_feb_games=[new_game])

    with ChessComClient(transport=updated_transport, sleep_fn=lambda _: None) as client:
        summary = run_sync(client, repo, "alice_chess", dry_run=True, clock=lambda: fixed_time)

    assert repo.write_calls == writes_before_dry_run
    assert len(repo.games) == 3
    assert summary.dry_run is True
    assert summary.archives_not_modified == 1  # Jan returned 304
    assert summary.games_fetched == 2  # Feb returned 1 existing + 1 new
    assert len(summary.dry_run_new_games) == 1
    assert summary.dry_run_new_games[0].game_url == "https://www.chess.com/game/live/100004"
    assert summary.dry_run_existing_count == 1
    report = summary.format_report()
    assert "would insert:          1" in report
    assert "already stored:        1" in report
    assert "https://www.chess.com/game/live/100004" in report


def test_partial_run_failure_preserves_completed_archive_and_recovers_cleanly() -> None:
    repo = InMemoryRepository()
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    # Archive 1 succeeds; Archive 2 returns HTTP 503 across all retries.
    with (
        ChessComClient(
            transport=_build_mock_transport(fail_feb=True),
            max_retries=1,
            sleep_fn=lambda _: None,
        ) as failing_client,
        pytest.raises(ChessComTransientError),
    ):
        run_sync(failing_client, repo, "alice_chess", clock=lambda: fixed_time)

    assert len(repo.games) == 2
    assert len(repo.archives) == 1
    assert repo.sync_runs[0]["status"] == "failed"

    # Next run recovers: Archive 1 gets 304, Archive 2 inserts the remaining game.
    with ChessComClient(transport=_build_mock_transport(), sleep_fn=lambda _: None) as client:
        recovered = run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)

    assert recovered.archives_checked == 2
    assert recovered.archives_not_modified == 1
    assert recovered.games_inserted == 1
    assert recovered.total_games_in_db == 3
    assert recovered.discrepancy_count == 0
    assert repo.sync_runs[1]["status"] == "completed"


def test_archive_failure_rolls_back_archive_state_and_records_failed_run() -> None:
    repo = InMemoryRepository(fail_on_game_url="https://www.chess.com/game/live/100002")
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with (
        ChessComClient(transport=_build_mock_transport(), sleep_fn=lambda _: None) as client,
        pytest.raises(RuntimeError, match="Simulated database failure"),
    ):
        run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)

    assert len(repo.games) == 0
    assert len(repo.archives) == 0
    assert repo.sync_runs[0]["status"] == "failed"


def test_reconciliation_detects_count_discrepancy() -> None:
    repo = InMemoryRepository()
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with ChessComClient(transport=_build_mock_transport(), sleep_fn=lambda _: None) as client:
        run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)
        repo.games.pop("https://www.chess.com/game/live/100001")
        second = run_sync(client, repo, "alice_chess", clock=lambda: fixed_time)

    assert second.discrepancy_count == 1
    assert second.discrepancies[0].count_diff == -1
    report = second.format_report()
    assert "discrepancies:         1" in report
    assert "2026-01" in report
