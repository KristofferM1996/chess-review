"""Offline tests for idempotent Lichess publishing, lost-response recovery, and 64-chapter limit."""

from __future__ import annotations

import io
from datetime import datetime
from urllib.parse import parse_qs

import chess.pgn
import httpx
import pytest

from chess_review.lichess_client import (
    MAX_CHAPTERS_PER_STUDY,
    LichessClient,
    LichessTransientError,
    extract_chesscom_urls,
)
from chess_review.models import (
    LichessStudyState,
    PendingUploadGame,
    SendingUploadRecord,
    SentUploadRecord,
)
from chess_review.publisher import reconcile_lichess_studies, run_publish
from tests.fixtures import SAMPLE_LOSS_PGN


class FakePublishRepository:
    """In-memory repository tracking every state transition for publish tests."""

    def __init__(self, pending_games: list[PendingUploadGame]) -> None:
        self.pending_games = list(pending_games)
        self.studies: dict[str, LichessStudyState] = {}
        self.uploads: dict[str, dict[str, object]] = {}
        self.state_history: list[tuple[str, str]] = []
        self.write_calls = 0

    def upsert_lichess_study(self, study: LichessStudyState) -> None:
        self.write_calls += 1
        self.studies[study.study_id] = study

    def get_lichess_studies(self) -> list[LichessStudyState]:
        return list(self.studies.values())

    def get_games_pending_upload(
        self,
        player_username: str,
        *,
        limit: int = 10,
        game_url: str | None = None,
    ) -> list[PendingUploadGame]:
        result = [
            g
            for g in self.pending_games
            if g.player_username == player_username
            and (game_url is None or g.game_url == game_url)
            and self.uploads.get(g.game_url, {}).get("status") != "sent"
        ]
        return result[:limit]

    def mark_upload_sending(
        self,
        *,
        game_url: str,
        study_id: str,
        chapter_name: str,
        attempt_at: datetime,
    ) -> None:
        self.write_calls += 1
        prev = self.uploads.get(game_url, {})
        self.uploads[game_url] = {
            "status": "sending",
            "study_id": study_id,
            "chapter_name": chapter_name,
            "attempt_count": int(prev.get("attempt_count", 0)) + 1,
            "last_attempt_at": attempt_at,
            "last_error": None,
        }
        self.state_history.append((game_url, "sending"))

    def record_sending_error(
        self,
        *,
        game_url: str,
        attempt_at: datetime,
        last_error: str,
    ) -> None:
        self.write_calls += 1
        if game_url in self.uploads and self.uploads[game_url].get("status") == "sending":
            self.uploads[game_url]["last_attempt_at"] = attempt_at
            self.uploads[game_url]["last_error"] = last_error

    def mark_upload_sent(
        self,
        *,
        game_url: str,
        study_id: str,
        chapter_id: str,
        chapter_url: str | None,
        chapter_name: str | None,
        confirmed_at: datetime,
    ) -> None:
        self.write_calls += 1
        prev = self.uploads.get(game_url, {})
        self.uploads[game_url] = {
            "status": "sent",
            "study_id": study_id,
            "chapter_id": chapter_id,
            "chapter_url": chapter_url,
            "chapter_name": chapter_name or prev.get("chapter_name"),
            "attempt_count": int(prev.get("attempt_count", 1)),
            "confirmed_at": confirmed_at,
            "last_error": None,
        }
        self.state_history.append((game_url, "sent"))

    def mark_upload_status(
        self,
        *,
        game_url: str,
        upload_status: str,
        study_id: str | None,
        chapter_name: str | None,
        attempt_at: datetime,
        last_error: str | None,
    ) -> None:
        self.write_calls += 1
        self.uploads[game_url] = {
            "status": upload_status,
            "study_id": study_id,
            "chapter_name": chapter_name,
            "last_attempt_at": attempt_at,
            "last_error": last_error,
        }
        self.state_history.append((game_url, upload_status))

    def get_sent_uploads(self, player_username: str) -> list[SentUploadRecord]:
        return [
            SentUploadRecord(
                game_url=url,
                lichess_study_id=str(data["study_id"]),
                lichess_chapter_id=str(data["chapter_id"]),
                lichess_chapter_url=str(data["chapter_url"]) if data.get("chapter_url") else None,
                chapter_name=str(data["chapter_name"]) if data.get("chapter_name") else None,
                confirmed_at_utc=data.get("confirmed_at"),  # type: ignore[arg-type]
            )
            for url, data in self.uploads.items()
            if data.get("status") == "sent"
        ]

    def get_sending_uploads(self, player_username: str) -> list[SendingUploadRecord]:
        return [
            SendingUploadRecord(
                game_url=url,
                lichess_study_id=str(data["study_id"]) if data.get("study_id") else None,
                attempt_count=int(data.get("attempt_count", 0)),
                last_attempt_at_utc=data.get("last_attempt_at"),  # type: ignore[arg-type]
                last_error=str(data["last_error"]) if data.get("last_error") else None,
            )
            for url, data in self.uploads.items()
            if data.get("status") == "sending"
        ]


class StatefulFakeLichessServer:
    """In-memory Lichess Studies API simulator with configurable failure injection."""

    def __init__(
        self,
        initial_studies: dict[str, list[dict[str, str]]],
        *,
        drop_response_after_create_on_post: int | None = None,
        fail_before_create_on_post: int | None = None,
        always_fail_post: bool = False,
        rate_limit_on_post: int | None = None,
        return_200_empty_for_study: str | None = None,
        empty_response_for_game: str | None = None,
    ) -> None:
        self.studies: dict[str, list[dict[str, str]]] = {
            sid: list(chapters) for sid, chapters in initial_studies.items()
        }
        self.drop_response_after_create_on_post = drop_response_after_create_on_post
        self.fail_before_create_on_post = fail_before_create_on_post
        self.always_fail_post = always_fail_post
        self.rate_limit_on_post = rate_limit_on_post
        self.return_200_empty_for_study = return_200_empty_for_study
        self.empty_response_for_game = empty_response_for_game
        self.post_count = 0
        self.get_count = 0
        self._next_id = 100

    def _export_pgn(self, study_id: str) -> str:
        blocks: list[str] = []
        for ch in self.studies.get(study_id, []):
            comment_prefix = f"{{ Source: {ch['source_url']} }} " if ch["source_url"] else ""
            blocks.append(
                f'[Event "Study Chapter"]\n'
                f'[StudyName "Chess Review"]\n'
                f'[ChapterName "{ch["name"]}"]\n'
                f'[ChapterURL "https://lichess.org/study/{study_id}/{ch["id"]}"]\n'
                f'[Result "1-0"]\n\n'
                f"{comment_prefix}1. e4 c5 1-0"
            )
        return "\n\n\n".join(blocks)

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "GET" and path.endswith(".pgn"):
            self.get_count += 1
            study_id = path.split("/")[-1].removesuffix(".pgn")
            return httpx.Response(200, text=self._export_pgn(study_id))

        if request.method == "POST" and path.endswith("/import-pgn"):
            self.post_count += 1
            study_id = path.split("/")[-2]

            if self.always_fail_post:
                return httpx.Response(502)

            if self.rate_limit_on_post == self.post_count:
                return httpx.Response(429, headers={"Retry-After": "15"})

            if self.fail_before_create_on_post == self.post_count:
                raise httpx.ConnectError("connection dropped before server", request=request)

            if self.return_200_empty_for_study == study_id:
                return httpx.Response(
                    200,
                    json={"chapters": [], "error": "Study has reached 64 chapters"},
                )

            chapters = self.studies.setdefault(study_id, [])
            if len(chapters) >= MAX_CHAPTERS_PER_STUDY:
                return httpx.Response(400, json={"error": "Study is full (64 chapters)"})

            body = parse_qs(request.content.decode("utf-8"))
            pgn = body["pgn"][0]
            name = body.get("name", ["Chapter"])[0]
            # Parse submitted PGN with python-chess just like Lichess does.
            parsed = chess.pgn.read_game(io.StringIO(pgn))
            urls = extract_chesscom_urls(parsed) if parsed is not None else ()
            source_url = urls[0] if urls else ""
            if self.empty_response_for_game and self.empty_response_for_game in source_url:
                return httpx.Response(200, json={"chapters": [], "error": None})

            self._next_id += 1
            chapter_id = f"Ch{self._next_id:06d}"
            chapters.append({"id": chapter_id, "name": name, "source_url": source_url})

            if self.drop_response_after_create_on_post == self.post_count:
                raise httpx.ReadTimeout("connection dropped after chapter created", request=request)

            return httpx.Response(
                200,
                json={
                    "chapters": [{"id": chapter_id, "name": name, "status": "1-0"}],
                    "error": None,
                },
            )

        return httpx.Response(404)


def _make_pending_upload(
    url: str = "https://www.chess.com/game/live/300001",
    *,
    upload_status: str | None = None,
    study_id: str | None = None,
) -> PendingUploadGame:
    return PendingUploadGame(
        game_url=url,
        player_username="alice_chess",
        player_color="black",
        end_time_utc=datetime(2026, 2, 10, 18, 0, 0),
        opening_name="Sicilian Defense",
        eco_code="B20",
        time_class="rapid",
        pgn=SAMPLE_LOSS_PGN,
        mistake_ply=4,
        mistake_move_number=2,
        mistake_san="d6",
        mistake_uci="d7d6",
        best_move_san="Nc6",
        best_move_uci="b8c6",
        best_line_san="2...Nc6 3.d4 cxd4",
        best_line_uci="b8c6 d2d4 c5d4",
        eval_before_cp=-10,
        eval_after_cp=-260,
        cp_loss=250,
        win_chance_drop=21.5,
        eval_before_text="-0.10",
        eval_after_text="-2.60",
        game_phase="opening",
        clock_remaining_seconds=540.0,
        mistake_fen="rnbqkbnr/pp1ppppp/8/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2",
        comment_text="First major mistake (opening): 2...d6 drops eval. Better: 2...Nc6.",
        upload_status=upload_status,
        lichess_study_id=study_id,
        attempt_count=1 if upload_status == "sending" else 0,
    )


def test_lost_response_does_not_create_duplicate_chapter() -> None:
    """Core Milestone 2 guarantee: a dropped response after server creation never duplicates."""
    game = _make_pending_upload("https://www.chess.com/game/live/300001")
    repo = FakePublishRepository([game])
    server = StatefulFakeLichessServer(
        {"Study001": []},
        drop_response_after_create_on_post=1,
    )
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            sleep_fn=lambda _: None,
            clock=lambda: fixed_time,
        )

    assert repo.state_history == [
        ("https://www.chess.com/game/live/300001", "sending"),
        ("https://www.chess.com/game/live/300001", "sent"),
    ]
    assert server.post_count == 1
    assert len(server.studies["Study001"]) == 1
    assert summary.games_recovered_from_study == 1
    assert summary.games_sent == 0
    assert summary.discrepancies == []


def test_crashed_run_sending_state_recovers_without_duplicate() -> None:
    game = _make_pending_upload(
        "https://www.chess.com/game/live/300010",
        upload_status="sending",
        study_id="Study001",
    )
    repo = FakePublishRepository([game])
    repo.uploads[game.game_url] = {
        "status": "sending",
        "study_id": "Study001",
        "attempt_count": 1,
    }
    server = StatefulFakeLichessServer(
        {
            "Study001": [
                {
                    "id": "Ch000777",
                    "name": "Existing chapter",
                    "source_url": "https://www.chess.com/game/live/300010",
                }
            ]
        }
    )

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            sleep_fn=lambda _: None,
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert server.post_count == 0
    assert summary.games_recovered_from_study == 1
    assert summary.discrepancies == []
    assert repo.uploads[game.game_url]["status"] == "sent"
    assert repo.uploads[game.game_url]["chapter_id"] == "Ch000777"


def test_lost_response_when_not_created_retries_safely() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300002")
    repo = FakePublishRepository([game])
    server = StatefulFakeLichessServer(
        {"Study001": []},
        fail_before_create_on_post=1,
    )
    fixed_time = datetime(2026, 3, 1, 12, 0, 0)

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            sleep_fn=lambda _: None,
            clock=lambda: fixed_time,
        )

    assert server.post_count == 2
    assert len(server.studies["Study001"]) == 1
    assert summary.games_sent == 1
    assert summary.discrepancies == []


def test_exhausted_transient_error_keeps_sending_and_records_last_error() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300011")
    repo = FakePublishRepository([game])
    server = StatefulFakeLichessServer({"Study001": []}, always_fail_post=True)

    with (
        LichessClient(
            "lip_fake_token",
            transport=httpx.MockTransport(server.handler),
            sleep_fn=lambda _: None,
        ) as client,
        pytest.raises(LichessTransientError),
    ):
        run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            max_retries=1,
            sleep_fn=lambda _: None,
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert repo.uploads[game.game_url]["status"] == "sending"
    assert "502" in str(repo.uploads[game.game_url]["last_error"])


def test_post_429_waits_at_least_60_seconds_and_checks_study_before_retry() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300003")
    repo = FakePublishRepository([game])
    server = StatefulFakeLichessServer({"Study001": []}, rate_limit_on_post=1)
    sleeps: list[float] = []

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=sleeps.append,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            sleep_fn=sleeps.append,
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert sleeps == [60.0]
    assert server.post_count == 2
    assert len(server.studies["Study001"]) == 1
    assert summary.games_sent == 1
    assert summary.discrepancies == []


def test_full_study_rolls_over_to_second_configured_study() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300004")
    repo = FakePublishRepository([game])
    full_chapters = [
        {
            "id": f"Ex{i:06d}",
            "name": f"Chapter {i}",
            "source_url": f"https://www.chess.com/game/live/999{i:03d}",
        }
        for i in range(MAX_CHAPTERS_PER_STUDY)
    ]
    for ch in full_chapters:
        repo.uploads[ch["source_url"]] = {
            "status": "sent",
            "study_id": "Study001",
            "chapter_id": ch["id"],
            "chapter_url": f"https://lichess.org/study/Study001/{ch['id']}",
            "chapter_name": ch["name"],
            "confirmed_at": datetime(2026, 2, 1, 0, 0, 0),
        }

    server = StatefulFakeLichessServer({"Study001": full_chapters, "Study002": []})

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001", "Study002"),
            limit=1,
            sleep_fn=lambda _: None,
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert repo.studies["Study001"].is_full is True
    assert len(server.studies["Study001"]) == MAX_CHAPTERS_PER_STUDY
    assert len(server.studies["Study002"]) == 1
    assert summary.games_sent == 1
    assert summary.discrepancies == []


def test_200_empty_chapters_rolls_over_to_second_study() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300012")
    repo = FakePublishRepository([game])
    server = StatefulFakeLichessServer(
        {"Study001": [], "Study002": []},
        return_200_empty_for_study="Study001",
    )

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001", "Study002"),
            limit=1,
            sleep_fn=lambda _: None,
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert repo.studies["Study001"].is_full is True
    assert len(server.studies["Study002"]) == 1
    assert summary.games_sent == 1
    assert summary.discrepancies == []


def test_all_studies_full_marks_study_full_without_posting() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300005")
    repo = FakePublishRepository([game])
    full_chapters = [
        {"id": f"Ex{i:06d}", "name": f"Chapter {i}", "source_url": ""}
        for i in range(MAX_CHAPTERS_PER_STUDY)
    ]
    server = StatefulFakeLichessServer({"Study001": full_chapters})

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            sleep_fn=lambda _: None,
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert server.post_count == 0
    assert summary.games_sent == 0
    assert summary.games_skipped_study_full == 1
    assert repo.uploads["https://www.chess.com/game/live/300005"]["status"] == "study_full"


def test_publish_dry_run_makes_zero_writes_and_zero_posts() -> None:
    game = _make_pending_upload("https://www.chess.com/game/live/300006")
    repo = FakePublishRepository([game])
    server = StatefulFakeLichessServer({"Study001": []})

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            limit=1,
            dry_run=True,
        )

    assert repo.write_calls == 0
    assert server.post_count == 0
    assert len(summary.dry_run_previews) == 1
    assert summary.dry_run_previews[0].status_note == "would send"
    assert summary.dry_run_previews[0].target_study_id == "Study001"


def test_reconcile_detects_missing_untracked_stale_id_and_duplicate_chapters() -> None:
    repo = FakePublishRepository([])
    repo.uploads["https://www.chess.com/game/live/400001"] = {
        "status": "sent",
        "study_id": "Study001",
        "chapter_id": "Ch000001",
        "chapter_url": "https://lichess.org/study/Study001/Ch000001",
        "chapter_name": "Missing from Lichess",
        "confirmed_at": datetime(2026, 3, 1, 12, 0, 0),
    }
    repo.uploads["https://www.chess.com/game/live/400002"] = {
        "status": "sent",
        "study_id": "Study001",
        "chapter_id": "Ch000002",
        "chapter_url": "https://lichess.org/study/Study001/Ch000002",
        "chapter_name": "Duplicated on Lichess",
        "confirmed_at": datetime(2026, 3, 1, 12, 0, 0),
    }
    repo.uploads["https://www.chess.com/game/live/400004"] = {
        "status": "sent",
        "study_id": "Study001",
        "chapter_id": "ChOLD001",
        "chapter_url": "https://lichess.org/study/Study001/ChOLD001",
        "chapter_name": "Stale chapter ID",
        "confirmed_at": datetime(2026, 3, 1, 12, 0, 0),
    }
    server = StatefulFakeLichessServer(
        {
            "Study001": [
                {
                    "id": "Ch000002",
                    "name": "Dup 1",
                    "source_url": "https://www.chess.com/game/live/400002",
                },
                {
                    "id": "Ch000003",
                    "name": "Dup 2",
                    "source_url": "https://www.chess.com/game/live/400002",
                },
                {
                    "id": "Ch000004",
                    "name": "Untracked",
                    "source_url": "https://www.chess.com/game/live/400003",
                },
                {
                    "id": "ChNEW999",
                    "name": "Replaced chapter",
                    "source_url": "https://www.chess.com/game/live/400004",
                },
            ]
        }
    )

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        discrepancies = reconcile_lichess_studies(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            clock=lambda: datetime(2026, 3, 1, 12, 0, 0),
        )

    assert any("Duplicate chapter in Lichess" in msg for msg in discrepancies)
    assert any("400001" in msg and "no matching chapter" in msg for msg in discrepancies)
    assert any("400003" in msg and "does not mark it as sent" in msg for msg in discrepancies)
    assert any("Chapter ID mismatch" in msg and "400004" in msg for msg in discrepancies)


def test_unexplained_empty_response_does_not_mark_the_study_full_or_block_other_games() -> None:
    bad = _make_pending_upload("https://www.chess.com/game/live/300091")
    good = _make_pending_upload("https://www.chess.com/game/live/300092")
    repo = FakePublishRepository([bad, good])
    server = StatefulFakeLichessServer({"Study001": []}, empty_response_for_game="300091")

    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        summary = run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
            sleep_fn=lambda _: None,
        )

    assert repo.uploads[bad.game_url]["status"] == "needs_review"
    assert repo.uploads[good.game_url]["status"] == "sent"
    assert summary.games_skipped_study_full == 0
    assert repo.studies["Study001"].is_full is False
    assert repo.studies["Study001"].chapter_count == 1


def test_study_is_read_once_when_nothing_is_uploaded() -> None:
    repo = FakePublishRepository([])
    server = StatefulFakeLichessServer({"Study001": []})
    with LichessClient(
        "lip_fake_token",
        transport=httpx.MockTransport(server.handler),
        sleep_fn=lambda _: None,
    ) as client:
        run_publish(
            repo=repo,  # type: ignore[arg-type]
            client=client,
            player_username="alice_chess",
            study_ids=("Study001",),
        )
    assert server.get_count == 1
