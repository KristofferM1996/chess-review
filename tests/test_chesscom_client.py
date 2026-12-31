"""Offline tests for the sequential Chess.com HTTP client."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from chess_review import USER_AGENT
from chess_review.chesscom_client import (
    ChessComClient,
    ChessComPermanentError,
    ChessComTransientError,
    parse_archive_url,
)


def test_user_agent_contains_project_name_and_no_email() -> None:
    assert "chess-review" in USER_AGENT.lower()
    assert "@" not in USER_AGENT


def test_list_archives_sends_user_agent_and_sorts_chronologically() -> None:
    captured_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(dict(request.headers))
        assert request.url.path == "/pub/player/alice_chess/games/archives"
        return httpx.Response(
            200,
            json={
                "archives": [
                    "https://api.chess.com/pub/player/alice_chess/games/2026/02",
                    "https://api.chess.com/pub/player/alice_chess/games/2026/01",
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    with ChessComClient(transport=transport, sleep_fn=lambda _: None) as client:
        archives = client.list_archives("Alice_Chess")

    assert [a.label for a in archives] == ["2026-01", "2026-02"]
    assert captured_headers[0]["user-agent"] == USER_AGENT


def test_fetch_archive_uses_if_none_match_and_handles_304() -> None:
    seen_if_none_match: list[str | None] = []
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")

    def handler(request: httpx.Request) -> httpx.Response:
        seen_if_none_match.append(request.headers.get("if-none-match"))
        return httpx.Response(304, headers={"ETag": 'W/"etag-v1"'})

    transport = httpx.MockTransport(handler)
    with ChessComClient(transport=transport, sleep_fn=lambda _: None) as client:
        result = client.fetch_archive(archive, etag='W/"etag-v1"')

    assert seen_if_none_match == ['W/"etag-v1"']
    assert result.is_not_modified is True
    assert result.status_code == 304
    assert result.etag == 'W/"etag-v1"'
    assert result.raw_games == []


def test_retries_on_429_respects_retry_after_seconds_and_succeeds() -> None:
    attempts = 0
    sleeps: list[float] = []
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json={"games": []}, headers={"ETag": 'W/"ok"'})

    transport = httpx.MockTransport(handler)
    with ChessComClient(
        transport=transport,
        max_retries=3,
        backoff_seconds=1.0,
        sleep_fn=sleeps.append,
    ) as client:
        result = client.fetch_archive(archive)

    assert attempts == 2
    assert sleeps == [5.0]
    assert result.status_code == 200
    assert result.etag == 'W/"ok"'


def test_retries_on_503_respects_http_date_retry_after() -> None:
    attempts = 0
    sleeps: list[float] = []
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")
    fixed_now = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(
                503,
                headers={"Retry-After": "Sun, 01 Mar 2026 12:00:12 GMT"},
            )
        return httpx.Response(200, json={"games": []})

    transport = httpx.MockTransport(handler)
    with ChessComClient(
        transport=transport,
        max_retries=2,
        backoff_seconds=1.0,
        sleep_fn=sleeps.append,
        now_fn=lambda: fixed_now,
    ) as client:
        result = client.fetch_archive(archive)

    assert attempts == 2
    assert sleeps == [12.0]
    assert result.status_code == 200


def test_retries_on_5xx_and_transport_errors() -> None:
    attempts = 0
    sleeps: list[float] = []
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectError("connection reset", request=request)
        if attempts == 2:
            return httpx.Response(503)
        return httpx.Response(200, json={"games": []})

    transport = httpx.MockTransport(handler)
    with ChessComClient(
        transport=transport,
        max_retries=3,
        backoff_seconds=1.0,
        sleep_fn=sleeps.append,
    ) as client:
        result = client.fetch_archive(archive)

    assert attempts == 3
    assert sleeps == [1.0, 2.0]
    assert result.status_code == 200


def test_exhausted_transient_errors_raise_transient_error() -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(502)

    transport = httpx.MockTransport(handler)
    with (
        ChessComClient(
            transport=transport,
            max_retries=2,
            backoff_seconds=0.5,
            sleep_fn=sleeps.append,
        ) as client,
        pytest.raises(ChessComTransientError),
    ):
        client.list_archives("alice_chess")

    assert attempts == 3
    assert sleeps == [0.5, 1.0]


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 410])
def test_permanent_4xx_errors_are_not_retried(status_code: int) -> None:
    attempts = 0
    sleeps: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code)

    transport = httpx.MockTransport(handler)
    with (
        ChessComClient(
            transport=transport,
            max_retries=3,
            backoff_seconds=1.0,
            sleep_fn=sleeps.append,
        ) as client,
        pytest.raises(ChessComPermanentError),
    ):
        client.list_archives("alice_chess")

    assert attempts == 1
    assert sleeps == []


def test_non_dict_game_entry_raises_permanent_error_instead_of_dropping() -> None:
    archive = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"games": ["unexpected-string-item"]})

    transport = httpx.MockTransport(handler)
    with (
        ChessComClient(transport=transport, sleep_fn=lambda _: None) as client,
        pytest.raises(ChessComPermanentError, match="list of game objects"),
    ):
        client.fetch_archive(archive)


def test_parse_archive_url_rejects_invalid_month() -> None:
    with pytest.raises(ChessComPermanentError):
        parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/13")
