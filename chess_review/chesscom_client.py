"""Sequential HTTP client for the Chess.com Published Data API."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from chess_review import USER_AGENT
from chess_review.models import ArchiveFetchResult, ArchiveRef

logger = logging.getLogger(__name__)

CHESSCOM_BASE_URL = "https://api.chess.com/pub"
ARCHIVE_URL_PATTERN = re.compile(r"/games/(?P<year>\d{4})/(?P<month>\d{2})/?$")


class ChessComError(Exception):
    """Base error for Chess.com API failures."""


class ChessComPermanentError(ChessComError):
    """Raised on non-retryable client errors (4xx except 429) or invalid payloads."""


class ChessComTransientError(ChessComError):
    """Raised when transient failures persist across all retry attempts."""


def parse_archive_url(url: str) -> ArchiveRef:
    """Extract normalized archive URL and (year, month) from a Chess.com archive URL."""
    cleaned = url.strip().rstrip("/")
    match = ARCHIVE_URL_PATTERN.search(cleaned)
    if not match:
        raise ChessComPermanentError(f"Unexpected Chess.com archive URL format: {url!r}")
    year = int(match.group("year"))
    month = int(match.group("month"))
    if not (1 <= month <= 12):
        raise ChessComPermanentError(f"Invalid archive month in URL: {url!r}")
    return ArchiveRef(archive_url=cleaned.lower(), year=year, month=month)


def _retry_after_seconds(
    response: httpx.Response,
    now_fn: Callable[[], datetime],
) -> float | None:
    """Parse RFC 9110 Retry-After header (delta-seconds or HTTP-date)."""
    raw_value = response.headers.get("Retry-After")
    if not raw_value:
        return None
    stripped = raw_value.strip()
    try:
        return max(0.0, float(stripped))
    except ValueError:
        pass

    try:
        retry_dt = parsedate_to_datetime(stripped)
    except (TypeError, ValueError):
        return None

    if retry_dt.tzinfo is None:
        retry_dt = retry_dt.replace(tzinfo=UTC)
    now_dt = now_fn()
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)
    return max(0.0, (retry_dt - now_dt).total_seconds())


class ChessComClient:
    """Sequential Chess.com PubAPI client with ETag caching and transient-only retries."""

    def __init__(
        self,
        *,
        user_agent: str = USER_AGENT,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        if not user_agent or not user_agent.strip():
            raise ValueError("user_agent must be a non-empty string.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        if max_retries < 0:
            raise ValueError("max_retries must be zero or greater.")
        if backoff_seconds < 0:
            raise ValueError("backoff_seconds must be zero or greater.")

        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep_fn
        self._now = now_fn
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent.strip(),
                "Accept": "application/json",
            },
            timeout=timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )

    def __enter__(self) -> ChessComClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _get_with_retries(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        total_attempts = self._max_retries + 1
        last_error: Exception | None = None

        for attempt in range(1, total_attempts + 1):
            try:
                response = self._client.get(url, headers=headers)
            except (httpx.TransportError, httpx.StreamError) as exc:
                last_error = exc
                if attempt < total_attempts:
                    delay = self._backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "Connection error fetching %s (attempt %d/%d): %s. Retrying in %.1fs.",
                        url,
                        attempt,
                        total_attempts,
                        exc,
                        delay,
                    )
                    self._sleep(delay)
                    continue
                raise ChessComTransientError(
                    f"Connection error fetching {url} after {total_attempts} attempts: {exc}"
                ) from exc

            status = response.status_code
            if status in {200, 304}:
                return response

            if status == 429 or 500 <= status <= 599:
                last_error = ChessComTransientError(f"HTTP {status} from {url}")
                if attempt < total_attempts:
                    backoff = self._backoff_seconds * (2 ** (attempt - 1))
                    retry_after = (
                        _retry_after_seconds(response, self._now) if status in {429, 503} else None
                    )
                    delay = max(backoff, retry_after or 0.0)
                    logger.warning(
                        "Transient HTTP %d from %s (attempt %d/%d). Retrying in %.1fs.",
                        status,
                        url,
                        attempt,
                        total_attempts,
                        delay,
                    )
                    self._sleep(delay)
                    continue
                raise ChessComTransientError(
                    f"HTTP {status} from {url} after {total_attempts} attempts."
                )

            raise ChessComPermanentError(f"Non-retryable HTTP {status} from Chess.com for {url}.")

        raise ChessComTransientError(f"Failed to fetch {url}: {last_error}")

    def list_archives(self, username: str) -> list[ArchiveRef]:
        """Fetch and return a player's monthly archive URLs in chronological order."""
        normalized = username.strip().lower()
        if not normalized:
            raise ValueError("username must not be empty.")
        url = f"{CHESSCOM_BASE_URL}/player/{normalized}/games/archives"
        response = self._get_with_retries(url)

        try:
            payload = response.json()
        except ValueError as exc:
            raise ChessComPermanentError(f"Invalid JSON from {url}") from exc

        archives_raw = payload.get("archives") if isinstance(payload, dict) else None
        if not isinstance(archives_raw, list) or not all(
            isinstance(item, str) for item in archives_raw
        ):
            raise ChessComPermanentError(f"Expected list of archive URL strings from {url}")

        archives = [parse_archive_url(item) for item in archives_raw]
        archives.sort(key=lambda item: (item.year, item.month))
        return archives

    def fetch_archive(
        self,
        archive: ArchiveRef,
        *,
        etag: str | None = None,
    ) -> ArchiveFetchResult:
        """Fetch one monthly game archive, sending If-None-Match when an ETag is cached."""
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag

        response = self._get_with_retries(archive.archive_url, headers=headers or None)
        response_etag = response.headers.get("ETag")

        if response.status_code == 304:
            return ArchiveFetchResult(
                archive=archive,
                status_code=304,
                etag=response_etag or etag,
                raw_games=[],
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise ChessComPermanentError(f"Invalid JSON from {archive.archive_url}") from exc

        games_raw: Any = payload.get("games") if isinstance(payload, dict) else None
        if not isinstance(games_raw, list) or not all(isinstance(g, dict) for g in games_raw):
            raise ChessComPermanentError(
                f"Expected list of game objects from {archive.archive_url}"
            )

        return ArchiveFetchResult(
            archive=archive,
            status_code=200,
            etag=response_etag,
            raw_games=list(games_raw),
        )
