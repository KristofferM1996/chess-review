"""Configuration loading from environment variables and optional local .env file."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from chess_review import USER_AGENT

DEFAULT_ANALYSIS_DEPTH = 12
LICHESS_STUDY_ID_RE = re.compile(r"^[A-Za-z0-9]{8}$")


class ConfigError(ValueError):
    """Raised when required configuration values are missing or invalid."""


@dataclass(frozen=True)
class Settings:
    chesscom_username: str
    sql_connection_string: str | None
    user_agent: str = USER_AGENT
    request_timeout_seconds: float = 30.0
    max_retries: int = 3
    retry_backoff_seconds: float = 1.0
    stockfish_path: Path | None = None
    analysis_depth: int = DEFAULT_ANALYSIS_DEPTH
    blunder_threshold_cp: int = 200
    lichess_token: str | None = None
    lichess_study_ids: tuple[str, ...] = ()


def load_dotenv_file(path: Path) -> dict[str, str]:
    """Parse key=value pairs from a .env file without mutating os.environ."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, raw_value = line.split("=", 1)
        key = key.strip()
        value = raw_value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def _get_env(key: str, file_values: dict[str, str]) -> str | None:
    if key in os.environ and os.environ[key].strip():
        return os.environ[key].strip()
    value = file_values.get(key)
    if value is not None and value.strip():
        return value.strip()
    return None


def _parse_positive_int(raw: str | None, *, default: int, name: str) -> int:
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a positive integer.") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be a positive integer.")
    return value


def _parse_study_ids(raw_list: str | None, raw_single: str | None) -> tuple[str, ...]:
    combined = raw_list or raw_single
    if not combined:
        return ()
    ids: list[str] = []
    for part in combined.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        # Accept either an 8-char study ID or a full https://lichess.org/study/<id> URL.
        if "/study/" in cleaned:
            cleaned = cleaned.split("/study/", 1)[1].strip("/").split("/", 1)[0]
        if not LICHESS_STUDY_ID_RE.fullmatch(cleaned):
            raise ConfigError(
                f"Invalid Lichess study ID {cleaned!r}. Expected an 8-character alphanumeric ID."
            )
        if cleaned not in ids:
            ids.append(cleaned)
    return tuple(ids)


def load_settings(
    env_file: Path | None = None,
    *,
    require_username: bool = True,
    require_db: bool = True,
    require_stockfish: bool = False,
    require_lichess: bool = False,
) -> Settings:
    """Load runtime settings from process environment with fallback to .env."""
    target_env_file = env_file if env_file is not None else Path(".env")
    file_values = load_dotenv_file(target_env_file)

    raw_username = _get_env("CHESSCOM_USERNAME", file_values) or ""
    username = raw_username.strip().lower()
    if require_username and not username:
        raise ConfigError(
            "CHESSCOM_USERNAME is required. Set it in your environment or local .env file."
        )

    connection_string = _get_env("SQL_CONNECTION_STRING", file_values)
    if require_db and not connection_string:
        raise ConfigError(
            "SQL_CONNECTION_STRING is required. Set it in your environment or local .env file."
        )

    raw_stockfish = _get_env("STOCKFISH_PATH", file_values)
    stockfish_path = Path(raw_stockfish) if raw_stockfish else None
    if require_stockfish and stockfish_path is None:
        raise ConfigError(
            "STOCKFISH_PATH is required for --analyze and --export-puzzles. "
            "Set it in your environment or local .env."
        )

    analysis_depth = _parse_positive_int(
        _get_env("ANALYSIS_DEPTH", file_values),
        default=DEFAULT_ANALYSIS_DEPTH,
        name="ANALYSIS_DEPTH",
    )
    blunder_threshold_cp = _parse_positive_int(
        _get_env("BLUNDER_THRESHOLD_CP", file_values),
        default=200,
        name="BLUNDER_THRESHOLD_CP",
    )

    lichess_token = _get_env("LICHESS_TOKEN", file_values)
    lichess_study_ids = _parse_study_ids(
        _get_env("LICHESS_STUDY_IDS", file_values),
        _get_env("LICHESS_STUDY_ID", file_values),
    )
    if require_lichess:
        if not lichess_token:
            raise ConfigError(
                "LICHESS_TOKEN is required for --publish. Create a token with "
                "study:read and study:write and set it in your local .env file."
            )
        if not lichess_study_ids:
            raise ConfigError("LICHESS_STUDY_IDS (or LICHESS_STUDY_ID) is required for --publish.")

    return Settings(
        chesscom_username=username,
        sql_connection_string=connection_string,
        user_agent=USER_AGENT,
        stockfish_path=stockfish_path,
        analysis_depth=analysis_depth,
        blunder_threshold_cp=blunder_threshold_cp,
        lichess_token=lichess_token,
        lichess_study_ids=lichess_study_ids,
    )
