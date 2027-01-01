"""Parse and validate Chess.com game payloads without guessing on unclear data."""

from __future__ import annotations

import hashlib
import io
import json
import re
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from urllib.parse import unquote

import chess.pgn

from chess_review.models import ArchiveRef, ParsedGame

WIN_RESULTS = frozenset({"win"})
LOSS_RESULTS = frozenset(
    {
        "checkmated",
        "timeout",
        "resigned",
        "lose",
        "abandoned",
        "kingofthehill",
        "threecheck",
        "bughousepartnerlose",
    }
)
DRAW_RESULTS = frozenset(
    {
        "agreed",
        "repetition",
        "stalemate",
        "insufficient",
        "50move",
        "timevsinsufficient",
    }
)

MOVE_SUFFIX_PATTERN = re.compile(r"\s+\d+\.{1,3}\S*.*$")
DUPLICATE_URL_REASON = "Duplicate game_url in Chess.com archive payload"


def _clean_str(value: Any, *, max_length: int | None = None) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if max_length is not None:
        return cleaned[:max_length]
    return cleaned


def _clean_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    return None


def _parse_end_time_utc(value: Any) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value, tz=UTC).replace(microsecond=0, tzinfo=None)
    except (OverflowError, OSError, ValueError):
        return None


def _parse_start_time_utc(pgn_headers: dict[str, str]) -> datetime | None:
    raw = f"{pgn_headers.get('UTCDate', '')} {pgn_headers.get('UTCTime', '')}"
    try:
        return datetime.strptime(raw, "%Y.%m.%d %H:%M:%S")
    except ValueError:
        return None


def _strip_move_suffix(opening_name: str) -> str:
    stripped = MOVE_SUFFIX_PATTERN.sub("", opening_name).strip()
    return stripped if stripped else opening_name


def _extract_opening_name(opening_url: str | None, pgn_headers: dict[str, str]) -> str | None:
    header_opening = _clean_str(pgn_headers.get("Opening"), max_length=200)
    if header_opening:
        return _strip_move_suffix(header_opening)[:200]
    if not opening_url:
        return None
    marker = "/openings/"
    if marker in opening_url:
        slug = opening_url.split(marker, 1)[1].strip("/")
        if slug:
            readable = unquote(slug).replace("-", " ")
            return _strip_move_suffix(readable)[:200]
    return None


def _classify_outcome(
    player_result: str | None,
    opponent_result: str | None,
    reasons: list[str],
) -> str:
    if not player_result:
        reasons.append("Missing player result code")
        return "unclear"

    if player_result in WIN_RESULTS:
        if opponent_result not in LOSS_RESULTS:
            reasons.append(
                f"Contradictory result codes: player={player_result!r}, "
                f"opponent={opponent_result!r}"
            )
            return "unclear"
        return "win"

    if player_result in LOSS_RESULTS:
        if opponent_result not in WIN_RESULTS:
            reasons.append(
                f"Contradictory result codes: player={player_result!r}, "
                f"opponent={opponent_result!r}"
            )
            return "unclear"
        return "loss"

    if player_result in DRAW_RESULTS:
        if opponent_result not in DRAW_RESULTS:
            reasons.append(
                f"Contradictory result codes: player={player_result!r}, "
                f"opponent={opponent_result!r}"
            )
            return "unclear"
        return "draw"

    reasons.append(f"Unrecognized player result code: {player_result!r}")
    return "unclear"


def _expected_pgn_result(player_color: str, outcome: str) -> str | None:
    if outcome == "draw":
        return "1/2-1/2"
    if outcome == "win":
        return "1-0" if player_color == "white" else "0-1"
    if outcome == "loss":
        return "0-1" if player_color == "white" else "1-0"
    return None


def _synthetic_missing_url(raw_game: dict[str, Any], archive: ArchiveRef) -> str:
    canonical = json.dumps(raw_game, sort_keys=True, default=str).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()[:16]
    return f"unclear://missing-url/{archive.year:04d}-{archive.month:02d}/{digest}"


def parse_game(
    raw_game: dict[str, Any],
    *,
    player_username: str,
    archive: ArchiveRef,
) -> ParsedGame:
    """Parse one raw Chess.com game dict into a validated ParsedGame.

    Unclear or inconsistent games are preserved with needs_review=True and an explicit
    review_reason rather than guessing missing or conflicting values.
    """
    normalized_player = player_username.strip().lower()
    reasons: list[str] = []

    game_url = _clean_str(raw_game.get("url"), max_length=300)
    if not game_url:
        game_url = _synthetic_missing_url(raw_game, archive)
        reasons.append("Missing game URL")

    chesscom_uuid = _clean_str(raw_game.get("uuid"), max_length=64)
    rules = _clean_str(raw_game.get("rules"), max_length=40)
    if not rules:
        reasons.append("Missing game rules")
    elif rules.lower() != "chess":
        reasons.append(f"Non-standard chess variant: {rules}")

    time_class = _clean_str(raw_game.get("time_class"), max_length=20)
    time_control = _clean_str(raw_game.get("time_control"), max_length=40)
    raw_rated = raw_game.get("rated")
    rated = raw_rated if isinstance(raw_rated, bool) else None

    end_time_utc = _parse_end_time_utc(raw_game.get("end_time"))
    if end_time_utc is None:
        reasons.append("Missing or invalid end_time")

    raw_white, raw_black = raw_game.get("white"), raw_game.get("black")
    white = raw_white if isinstance(raw_white, dict) else {}
    black = raw_black if isinstance(raw_black, dict) else {}
    white_user = _clean_str(white.get("username"), max_length=100)
    black_user = _clean_str(black.get("username"), max_length=100)

    is_white = white_user is not None and white_user.lower() == normalized_player
    is_black = black_user is not None and black_user.lower() == normalized_player

    player_color: str | None = None
    player_rating: int | None = None
    opponent_username: str | None = None
    opponent_rating: int | None = None
    player_result_code: str | None = None
    opponent_result_code: str | None = None
    outcome = "unclear"

    if is_white and is_black:
        reasons.append("Configured player appears as both white and black")
    elif is_white:
        player_color = "white"
        player_rating = _clean_int(white.get("rating"))
        opponent_username = black_user
        opponent_rating = _clean_int(black.get("rating"))
        player_result_code = _clean_str(white.get("result"), max_length=40)
        opponent_result_code = _clean_str(black.get("result"), max_length=40)
        outcome = _classify_outcome(player_result_code, opponent_result_code, reasons)
    elif is_black:
        player_color = "black"
        player_rating = _clean_int(black.get("rating"))
        opponent_username = white_user
        opponent_rating = _clean_int(white.get("rating"))
        player_result_code = _clean_str(black.get("result"), max_length=40)
        opponent_result_code = _clean_str(white.get("result"), max_length=40)
        outcome = _classify_outcome(player_result_code, opponent_result_code, reasons)
    else:
        reasons.append("Configured player not found in white or black side")

    pgn_text = _clean_str(raw_game.get("pgn"))
    pgn_headers: dict[str, str] = {}
    ply_count: int | None = None

    if not pgn_text:
        reasons.append("Missing PGN")
    else:
        try:
            parsed_pgn = chess.pgn.read_game(io.StringIO(pgn_text))
        except Exception as exc:
            parsed_pgn = None
            reasons.append(f"PGN parser error: {exc}")

        if parsed_pgn is None:
            if not any(r.startswith("PGN parser error") for r in reasons):
                reasons.append("PGN could not be parsed")
        else:
            pgn_headers = dict(parsed_pgn.headers)
            if parsed_pgn.errors:
                reasons.append(f"Invalid PGN: {parsed_pgn.errors[0]}")
            else:
                ply_count = sum(1 for _ in parsed_pgn.mainline_moves())
                if ply_count == 0:
                    reasons.append("PGN contains no moves")

            if player_color is not None and outcome in {"win", "loss", "draw"}:
                expected = _expected_pgn_result(player_color, outcome)
                pgn_result = _clean_str(pgn_headers.get("Result"))
                if expected is not None and pgn_result != expected:
                    reasons.append(
                        f"PGN Result header {pgn_result!r} disagrees with API outcome {outcome!r}"
                    )
                    outcome = "unclear"

    eco_code = _clean_str(pgn_headers.get("ECO"), max_length=10)
    opening_url = _clean_str(raw_game.get("eco"), max_length=400) or _clean_str(
        pgn_headers.get("ECOUrl"), max_length=400
    )
    opening_name = _extract_opening_name(opening_url, pgn_headers)

    needs_review = len(reasons) > 0
    review_reason = "; ".join(reasons)[:1000] if needs_review else None

    return ParsedGame(
        game_url=game_url,
        chesscom_uuid=chesscom_uuid,
        archive_url=archive.archive_url,
        player_username=normalized_player,
        player_color=player_color,
        player_rating=player_rating,
        opponent_username=opponent_username,
        opponent_rating=opponent_rating,
        player_result_code=player_result_code,
        opponent_result_code=opponent_result_code,
        outcome=outcome,
        rules=rules.lower() if rules else None,
        time_class=time_class.lower() if time_class else None,
        time_control=time_control,
        rated=rated,
        end_time_utc=end_time_utc,
        eco_code=eco_code,
        opening_url=opening_url,
        opening_name=opening_name,
        ply_count=ply_count,
        pgn=pgn_text,
        needs_review=needs_review,
        review_reason=review_reason,
        start_time_utc=_parse_start_time_utc(pgn_headers),
    )


def parse_archive_games(
    raw_games: list[dict[str, Any]],
    *,
    player_username: str,
    archive: ArchiveRef,
) -> list[ParsedGame]:
    """Parse all games in a monthly archive and flag duplicate game URLs for review."""
    parsed = [
        parse_game(raw_game, player_username=player_username, archive=archive)
        for raw_game in raw_games
    ]
    url_counts = Counter(game.game_url for game in parsed)

    deduplicated: list[ParsedGame] = []
    seen_urls: set[str] = set()
    for game in parsed:
        if game.game_url in seen_urls:
            continue
        seen_urls.add(game.game_url)
        if url_counts[game.game_url] > 1:
            combined_reason = (
                f"{game.review_reason}; {DUPLICATE_URL_REASON}"
                if game.review_reason
                else DUPLICATE_URL_REASON
            )
            deduplicated.append(
                replace(
                    game,
                    outcome="unclear",
                    needs_review=True,
                    review_reason=combined_reason[:1000],
                )
            )
        else:
            deduplicated.append(game)
    return deduplicated
