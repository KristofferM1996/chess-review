"""Sequential HTTP client for Lichess Studies (read + import only, never delete)."""

from __future__ import annotations

import io
import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import chess.pgn
import httpx

from chess_review import USER_AGENT
from chess_review.models import LichessChapter, StudySnapshot

logger = logging.getLogger(__name__)

LICHESS_BASE_URL = "https://lichess.org"
MAX_CHAPTERS_PER_STUDY = 64
MIN_RATE_LIMIT_WAIT_SECONDS = 60.0

CHESSCOM_GAME_URL_RE = re.compile(
    r"https?://(?:www\.)?chess\.com/game/(?P<kind>live|daily)/(?P<game_id>\d+)",
    re.IGNORECASE,
)
CHAPTER_URL_ID_RE = re.compile(r"/study/(?P<study>[A-Za-z0-9]{8})/(?P<chapter>[A-Za-z0-9]{8})/?$")


class LichessError(Exception):
    """Base error for Lichess API failures."""


class LichessPermanentError(LichessError):
    """Raised on non-retryable 4xx responses (400, 401, 403, 404) or invalid payloads."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LichessTransientError(LichessError):
    """Raised on transient failures (connection drops, 429, 5xx)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class LichessEmptyImportError(LichessTransientError):
    """Lichess answered 200 OK, but created no chapter and gave no reason.

    It can happen when the study is full, so the study must be read again to find out.
    """


class LichessStudyFullError(LichessError):
    """Raised when a study cannot accept more chapters (64-chapter Lichess limit)."""

    def __init__(self, study_id: str, message: str) -> None:
        super().__init__(message)
        self.study_id = study_id


def _retry_after_seconds(
    response: httpx.Response,
    now_fn: Callable[[], datetime],
) -> float | None:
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


def normalize_chesscom_url(url: str) -> str:
    """Canonicalize Chess.com game URLs across http/https, www, and trailing slash variants."""
    cleaned = url.strip().rstrip("/")
    match = CHESSCOM_GAME_URL_RE.search(cleaned)
    if match:
        kind = match.group("kind").lower()
        game_id = match.group("game_id")
        return f"https://www.chess.com/game/{kind}/{game_id}"
    return cleaned.lower()


def extract_chesscom_urls(game: chess.pgn.Game) -> tuple[str, ...]:
    """Extract all canonical Chess.com game URLs from headers and comments of a chapter."""
    found: list[str] = []
    seen: set[str] = set()

    def _collect(text: str | None) -> None:
        if not text:
            return
        for match in CHESSCOM_GAME_URL_RE.finditer(text):
            normalized = normalize_chesscom_url(match.group(0))
            if normalized not in seen:
                seen.add(normalized)
                found.append(normalized)

    for tag in ("Link", "Site", "Source", "ChessComUrl", "ChapterName", "Event"):
        _collect(game.headers.get(tag))

    _collect(game.comment)
    for node in game.mainline():
        _collect(node.comment)

    return tuple(found)


def parse_study_pgn(study_id: str, pgn_text: str) -> StudySnapshot:
    """Parse a multi-chapter study PGN exported from GET /api/study/{studyId}.pgn."""
    chapters: list[LichessChapter] = []
    study_name: str | None = None
    stream = io.StringIO(pgn_text)

    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        if not game.headers and not game.comment and game.end() is game:
            continue

        if study_name is None:
            raw_study_name = game.headers.get("StudyName", "").strip()
            if raw_study_name:
                study_name = raw_study_name[:200]

        chapter_url = game.headers.get("ChapterURL", "").strip() or None
        chapter_id = ""
        if chapter_url:
            match = CHAPTER_URL_ID_RE.search(chapter_url)
            if match:
                chapter_id = match.group("chapter")
        if not chapter_id:
            chapter_id = f"idx-{len(chapters) + 1}"

        chapter_name = game.headers.get("ChapterName", "").strip() or None
        urls = extract_chesscom_urls(game)
        chapters.append(
            LichessChapter(
                study_id=study_id,
                chapter_id=chapter_id,
                chapter_url=chapter_url,
                name=chapter_name,
                chesscom_urls=urls,
            )
        )

    return StudySnapshot(
        study_id=study_id,
        study_name=study_name,
        chapters=chapters,
        max_chapters=MAX_CHAPTERS_PER_STUDY,
    )


def _looks_like_study_full(message: str) -> bool:
    lowered = message.lower()
    return (
        "64" in lowered or "full" in lowered or "chapter limit" in lowered or "too many" in lowered
    )


class LichessClient:
    """Sequential Lichess Study client.

    Supports reading studies (requires `study:read`) and importing PGN chapters
    (requires `study:write`). Never deletes chapters or studies.
    """

    def __init__(
        self,
        token: str,
        *,
        user_agent: str = USER_AGENT,
        timeout_seconds: float = 30.0,
        max_retries: int = 3,
        backoff_seconds: float = 2.0,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        cleaned_token = token.strip()
        if not cleaned_token:
            raise ValueError("Lichess token must not be empty.")
        if not user_agent or not user_agent.strip():
            raise ValueError("user_agent must be a non-empty string.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        if max_retries < 0:
            raise ValueError("max_retries must be zero or greater.")
        if backoff_seconds < 0:
            raise ValueError("backoff_seconds must be zero or greater.")

        self._token = cleaned_token
        self._max_retries = max_retries
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep_fn
        self._now = now_fn
        self._client = httpx.Client(
            headers={
                "User-Agent": user_agent.strip(),
                "Authorization": f"Bearer {cleaned_token}",
            },
            timeout=timeout_seconds,
            follow_redirects=True,
            transport=transport,
        )

    def _sanitize(self, message: str) -> str:
        return message.replace(self._token, "***")

    def __enter__(self) -> LichessClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _get_with_retries(
        self,
        url: str,
        *,
        params: dict[str, str] | None = None,
    ) -> httpx.Response:
        total_attempts = self._max_retries + 1
        last_error: Exception | None = None

        for attempt in range(1, total_attempts + 1):
            try:
                response = self._client.get(url, params=params)
            except (httpx.TransportError, httpx.StreamError) as exc:
                safe_exc = self._sanitize(str(exc))
                last_error = exc
                if attempt < total_attempts:
                    delay = self._backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "Connection error reading Lichess %s (attempt %d/%d): %s. "
                        "Retrying in %.1fs.",
                        url,
                        attempt,
                        total_attempts,
                        safe_exc,
                        delay,
                    )
                    self._sleep(delay)
                    continue
                raise LichessTransientError(
                    f"Connection error reading Lichess {url} after {total_attempts} attempts: "
                    f"{safe_exc}"
                ) from exc

            status = response.status_code
            if status == 200:
                return response

            if status == 429 or 500 <= status <= 599:
                retry_after = (
                    _retry_after_seconds(response, self._now) if status in {429, 503} else None
                )
                min_wait = MIN_RATE_LIMIT_WAIT_SECONDS if status == 429 else 0.0
                backoff = self._backoff_seconds * (2 ** (attempt - 1))
                delay = max(backoff, retry_after or 0.0, min_wait)
                last_error = LichessTransientError(
                    f"HTTP {status} from Lichess for {url}",
                    status_code=status,
                    retry_after_seconds=delay,
                )
                if attempt < total_attempts:
                    logger.warning(
                        "Transient HTTP %d from Lichess %s (attempt %d/%d). Waiting %.1fs.",
                        status,
                        url,
                        attempt,
                        total_attempts,
                        delay,
                    )
                    self._sleep(delay)
                    continue
                raise last_error

            raise LichessPermanentError(
                f"Non-retryable HTTP {status} from Lichess for {url}.",
                status_code=status,
            )

        raise LichessTransientError(
            f"Failed to read Lichess {url}: {self._sanitize(str(last_error))}"
        )

    def export_study(self, study_id: str) -> StudySnapshot:
        """Read all chapters of a study via GET /api/study/{studyId}.pgn (`study:read`)."""
        cleaned_id = study_id.strip()
        url = f"{LICHESS_BASE_URL}/api/study/{cleaned_id}.pgn"
        response = self._get_with_retries(
            url,
            params={"comments": "true", "clocks": "true", "variations": "true"},
        )
        return parse_study_pgn(cleaned_id, response.text)

    def import_chapter(
        self,
        study_id: str,
        *,
        pgn: str,
        name: str,
        orientation: str,
    ) -> LichessChapter:
        """Send one POST /api/study/{studyId}/import-pgn without blind POST retries.

        On connection errors, 429, or 5xx, raises LichessTransientError so the caller
        can read the study back and verify whether the chapter arrived before retrying.
        """
        cleaned_id = study_id.strip()
        url = f"{LICHESS_BASE_URL}/api/study/{cleaned_id}/import-pgn"
        form_data = {
            "pgn": pgn,
            "name": name[:100],
            "orientation": orientation,
        }

        try:
            response = self._client.post(url, data=form_data)
        except (httpx.TransportError, httpx.StreamError) as exc:
            raise LichessTransientError(
                f"Connection error importing chapter into study {cleaned_id}: "
                f"{self._sanitize(str(exc))}"
            ) from exc

        status = response.status_code
        if status == 429:
            retry_after = _retry_after_seconds(response, self._now)
            wait = max(MIN_RATE_LIMIT_WAIT_SECONDS, retry_after or 0.0)
            raise LichessTransientError(
                f"Lichess rate limit (HTTP 429) importing into study {cleaned_id}.",
                status_code=429,
                retry_after_seconds=wait,
            )

        if 500 <= status <= 599:
            retry_after = _retry_after_seconds(response, self._now) if status == 503 else None
            raise LichessTransientError(
                f"Lichess server error (HTTP {status}) importing into study {cleaned_id}.",
                status_code=status,
                retry_after_seconds=retry_after,
            )

        if status == 400:
            error_text = self._sanitize(_extract_error_message(response))
            if _looks_like_study_full(error_text):
                raise LichessStudyFullError(
                    cleaned_id,
                    f"Study {cleaned_id} is full: {error_text}",
                )
            raise LichessPermanentError(
                f"Lichess rejected PGN import (HTTP 400) for study {cleaned_id}: {error_text}",
                status_code=400,
            )

        if status != 200:
            raise LichessPermanentError(
                f"Non-retryable HTTP {status} from Lichess importing into study {cleaned_id}.",
                status_code=status,
            )

        try:
            payload: Any = response.json()
        except ValueError as exc:
            raise LichessPermanentError(
                f"Invalid JSON response from Lichess import-pgn for study {cleaned_id}.",
                status_code=200,
            ) from exc

        chapters_raw = payload.get("chapters") if isinstance(payload, dict) else None
        error_msg = payload.get("error") if isinstance(payload, dict) else None

        if isinstance(chapters_raw, list) and len(chapters_raw) > 0:
            first = chapters_raw[0]
            if not isinstance(first, dict) or not first.get("id"):
                raise LichessPermanentError(
                    f"Unexpected chapter entry from Lichess import-pgn for study {cleaned_id}.",
                    status_code=200,
                )
            chapter_id = str(first["id"])
            chapter_name = str(first.get("name") or name)
            return LichessChapter(
                study_id=cleaned_id,
                chapter_id=chapter_id,
                chapter_url=f"{LICHESS_BASE_URL}/study/{cleaned_id}/{chapter_id}",
                name=chapter_name,
            )

        if isinstance(error_msg, str) and error_msg.strip():
            safe_error = self._sanitize(error_msg.strip())
            if _looks_like_study_full(safe_error):
                raise LichessStudyFullError(
                    cleaned_id,
                    f"Study {cleaned_id} is full: {safe_error}",
                )
            raise LichessPermanentError(
                f"Lichess import-pgn failed for study {cleaned_id}: {safe_error}",
                status_code=200,
            )

        raise LichessEmptyImportError(
            f"Lichess returned 200 OK without a chapter for study {cleaned_id}.",
            status_code=200,
        )


def _extract_error_message(response: httpx.Response) -> str:
    try:
        data = response.json()
        if isinstance(data, dict) and data.get("error"):
            return str(data["error"])
    except ValueError:
        pass
    return response.text.strip()[:300] or f"HTTP {response.status_code}"
