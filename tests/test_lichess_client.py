"""Offline tests for the sequential Lichess Study client."""

from __future__ import annotations

import httpx
import pytest

from chess_review import USER_AGENT
from chess_review.lichess_client import (
    LichessClient,
    LichessEmptyImportError,
    LichessPermanentError,
    LichessStudyFullError,
    LichessTransientError,
    normalize_chesscom_url,
    parse_study_pgn,
)

SAMPLE_STUDY_EXPORT_PGN = """[Event "Chess Review: Game 1"]
[StudyName "Chess Review"]
[ChapterName "2026-01-15 | Italian Game | 12.Nf3?"]
[ChapterURL "https://lichess.org/study/AbCd1234/ChAp0001"]
[Site "Chess.com"]
[Link "https://www.chess.com/game/live/100001"]
[Result "0-1"]

{ Source: https://www.chess.com/game/live/100001 | First major mistake } 1. e4 e5 2. Nf3 Nc6 0-1


[Event "Chess Review: Game 2"]
[StudyName "Chess Review"]
[ChapterName "2026-01-16 | Sicilian Defense | 8...Bg4?"]
[ChapterURL "https://lichess.org/study/AbCd1234/ChAp0002"]
[Result "1-0"]

{ Source: http://chess.com/game/live/100002/ } 1. e4 c5 1-0
"""


def test_lichess_client_exposes_no_delete_method() -> None:
    public_methods = [name for name in dir(LichessClient) if not name.startswith("_")]
    assert not any("delete" in name.lower() or "remove" in name.lower() for name in public_methods)


def test_normalize_chesscom_url_canonicalizes_scheme_www_and_trailing_slash() -> None:
    assert (
        normalize_chesscom_url("http://chess.com/game/live/123456/")
        == "https://www.chess.com/game/live/123456"
    )
    assert (
        normalize_chesscom_url("HTTPS://WWW.CHESS.COM/GAME/DAILY/98765")
        == "https://www.chess.com/game/daily/98765"
    )


def test_parse_study_pgn_extracts_chapters_and_canonical_chesscom_urls() -> None:
    snapshot = parse_study_pgn("AbCd1234", SAMPLE_STUDY_EXPORT_PGN)

    assert snapshot.study_id == "AbCd1234"
    assert snapshot.study_name == "Chess Review"
    assert snapshot.chapter_count == 2
    assert snapshot.is_full is False
    assert snapshot.chapters[0].chapter_id == "ChAp0001"
    assert snapshot.chapters[0].chesscom_urls == ("https://www.chess.com/game/live/100001",)
    assert snapshot.chapters[1].chapter_id == "ChAp0002"
    assert snapshot.chapters[1].chesscom_urls == ("https://www.chess.com/game/live/100002",)
    assert len(snapshot.find_by_game_url("https://www.chess.com/game/live/100002")) == 1


def test_export_study_sends_bearer_token_and_waits_at_least_60s_on_429() -> None:
    attempts = 0
    sleeps: list[float] = []
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        seen_headers.append(dict(request.headers))
        assert request.url.path == "/api/study/AbCd1234.pgn"
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "10"})
        return httpx.Response(200, text=SAMPLE_STUDY_EXPORT_PGN)

    transport = httpx.MockTransport(handler)
    with LichessClient("lip_fake_token", transport=transport, sleep_fn=sleeps.append) as client:
        snapshot = client.export_study("AbCd1234")

    assert attempts == 2
    assert sleeps == [60.0]
    assert seen_headers[0]["authorization"] == "Bearer lip_fake_token"
    assert seen_headers[0]["user-agent"] == USER_AGENT
    assert snapshot.chapter_count == 2


def test_token_is_redacted_from_error_messages() -> None:
    secret = "lip_super_secret_token_999"

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed with {secret}", request=request)

    transport = httpx.MockTransport(handler)
    with (
        LichessClient(
            secret, max_retries=0, transport=transport, sleep_fn=lambda _: None
        ) as client,
        pytest.raises(LichessTransientError) as exc_info,
    ):
        client.export_study("AbCd1234")

    assert secret not in str(exc_info.value)
    assert "***" in str(exc_info.value)


def test_import_chapter_does_not_blindly_retry_on_connection_error() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("response lost", request=request)

    transport = httpx.MockTransport(handler)
    with (
        LichessClient("lip_fake_token", transport=transport, sleep_fn=lambda _: None) as client,
        pytest.raises(LichessTransientError),
    ):
        client.import_chapter(
            "AbCd1234",
            pgn='[Result "0-1"]\n\n1. e4 e5 0-1',
            name="Test chapter",
            orientation="white",
        )

    assert attempts == 1


@pytest.mark.parametrize(
    ("status_code", "json_body"),
    [
        (200, {"chapters": [], "error": "Study has reached 64 chapters"}),
        (400, {"error": "Study is full (max 64 chapters)"}),
    ],
)
def test_import_chapter_detects_full_study_responses(
    status_code: int,
    json_body: dict[str, object],
) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=json_body)

    transport = httpx.MockTransport(handler)
    with (
        LichessClient("lip_fake_token", transport=transport, sleep_fn=lambda _: None) as client,
        pytest.raises(LichessStudyFullError),
    ):
        client.import_chapter(
            "AbCd1234",
            pgn='[Result "0-1"]\n\n1. e4 e5 0-1',
            name="Chapter 65",
            orientation="white",
        )


def test_empty_import_response_without_a_reason_is_not_reported_as_a_full_study() -> None:
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, json={"chapters": [], "error": None})
    )
    with (
        LichessClient("lip_fake_token", transport=transport, sleep_fn=lambda _: None) as client,
        pytest.raises(LichessEmptyImportError),
    ):
        client.import_chapter(
            "AbCd1234", pgn='[Result "0-1"]\n\n1. e4 e5 0-1', name="Test", orientation="white"
        )


@pytest.mark.parametrize("status_code", [401, 403, 404])
def test_permanent_auth_or_not_found_errors_are_not_retried(status_code: int) -> None:
    attempts = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, json={"error": "forbidden"})

    transport = httpx.MockTransport(handler)
    with (
        LichessClient("lip_fake_token", transport=transport, sleep_fn=lambda _: None) as client,
        pytest.raises(LichessPermanentError),
    ):
        client.export_study("AbCd1234")

    assert attempts == 1
