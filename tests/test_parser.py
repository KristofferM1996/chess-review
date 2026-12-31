"""Offline tests for parsing and validating Chess.com game payloads."""

from __future__ import annotations

import pytest

from chess_review.chesscom_client import parse_archive_url
from chess_review.parser import DUPLICATE_URL_REASON, parse_archive_games, parse_game
from tests.fixtures import SAMPLE_DRAW_PGN, SAMPLE_LOSS_PGN, SAMPLE_WIN_PGN, make_game_payload

ARCHIVE_JAN = parse_archive_url("https://api.chess.com/pub/player/alice_chess/games/2026/01")


def test_parse_valid_win_as_white() -> None:
    raw = make_game_payload(pgn=SAMPLE_WIN_PGN)
    parsed = parse_game(raw, player_username="Alice_Chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is False
    assert parsed.review_reason is None
    assert parsed.player_username == "alice_chess"
    assert parsed.player_color == "white"
    assert parsed.opponent_username == "bob_knight"
    assert parsed.outcome == "win"
    assert parsed.eco_code == "C50"
    assert parsed.opening_name == "Italian Game"
    assert parsed.ply_count == 8
    assert parsed.end_time_utc is not None


def test_parse_valid_loss_as_black() -> None:
    raw = make_game_payload(
        url="https://www.chess.com/game/live/100002",
        white_user="carol_rook",
        white_result="win",
        black_user="alice_chess",
        black_result="checkmated",
        pgn=SAMPLE_LOSS_PGN,
        eco="https://www.chess.com/openings/Sicilian-Defense",
    )
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is False
    assert parsed.player_color == "black"
    assert parsed.opponent_username == "carol_rook"
    assert parsed.outcome == "loss"
    assert parsed.eco_code == "B20"
    assert parsed.opening_name == "Sicilian Defense"
    assert parsed.ply_count == 6


def test_opening_name_strips_move_sequence_suffix_while_preserving_url() -> None:
    opening_url = (
        "https://www.chess.com/openings/"
        "Queens-Pawn-Opening-Zukertort-Chigorin-Variation-3.Bf4-Nf6-4.e3"
    )
    raw = make_game_payload(pgn=SAMPLE_WIN_PGN, eco=opening_url)
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.opening_url == opening_url
    assert parsed.opening_name == "Queens Pawn Opening Zukertort Chigorin Variation"


def test_parse_valid_draw() -> None:
    raw = make_game_payload(
        url="https://www.chess.com/game/live/100003",
        white_user="alice_chess",
        white_result="agreed",
        black_user="dave_bishop",
        black_result="agreed",
        pgn=SAMPLE_DRAW_PGN,
        eco="https://www.chess.com/openings/Queens-Pawn-Opening",
    )
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is False
    assert parsed.outcome == "draw"
    assert parsed.ply_count == 4


def test_missing_url_generates_deterministic_key_and_flags_review() -> None:
    raw = make_game_payload()
    raw.pop("url")

    first = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)
    second = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert first.needs_review is True
    assert first.review_reason is not None
    assert "Missing game URL" in first.review_reason
    assert first.game_url.startswith("unclear://missing-url/2026-01/")
    assert first.game_url == second.game_url


def test_player_missing_from_game_is_flagged_unclear() -> None:
    raw = make_game_payload(white_user="carol_rook", black_user="bob_knight")
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.outcome == "unclear"
    assert parsed.player_color is None
    assert parsed.review_reason is not None
    assert "not found" in parsed.review_reason


def test_contradictory_white_and_black_results_do_not_guess() -> None:
    raw = make_game_payload(white_result="win", black_result="agreed")
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.outcome == "unclear"
    assert parsed.review_reason is not None
    assert "Contradictory result codes" in parsed.review_reason


def test_unknown_result_code_does_not_guess() -> None:
    raw = make_game_payload(white_result="aborted", black_result="aborted")
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.outcome == "unclear"
    assert parsed.review_reason is not None
    assert "Unrecognized player result code" in parsed.review_reason


def test_pgn_result_mismatching_api_outcome_flags_unclear() -> None:
    mismatch_pgn = SAMPLE_WIN_PGN.replace('[Result "1-0"]', '[Result "0-1"]')
    raw = make_game_payload(pgn=mismatch_pgn)
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.outcome == "unclear"
    assert parsed.review_reason is not None
    assert "disagrees with API outcome" in parsed.review_reason


@pytest.mark.parametrize(
    ("bad_pgn", "expected_fragment"),
    [
        ("", "Missing PGN"),
        ('[Event "Live"]\n[Result "1-0"]\n\n1. e4 e5 2. Qh8 1-0', "Invalid PGN"),
        ('[Event "Live"]\n[Result "1-0"]\n\n1-0', "PGN contains no moves"),
        ("not a valid pgn at all", "PGN contains no moves"),
    ],
)
def test_bad_or_empty_pgn_flags_review(bad_pgn: str, expected_fragment: str) -> None:
    raw = make_game_payload(pgn=bad_pgn)
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.review_reason is not None
    assert expected_fragment in parsed.review_reason


def test_non_standard_variant_is_flagged_for_review() -> None:
    raw = make_game_payload(rules="chess960")
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.rules == "chess960"
    assert parsed.review_reason is not None
    assert "Non-standard chess variant" in parsed.review_reason


def test_missing_end_time_is_flagged_for_review() -> None:
    raw = make_game_payload()
    raw["end_time"] = None
    parsed = parse_game(raw, player_username="alice_chess", archive=ARCHIVE_JAN)

    assert parsed.needs_review is True
    assert parsed.end_time_utc is None
    assert parsed.review_reason is not None
    assert "Missing or invalid end_time" in parsed.review_reason


def test_duplicate_game_url_in_same_archive_is_flagged_for_review() -> None:
    first = make_game_payload(url="https://www.chess.com/game/live/100001", pgn=SAMPLE_WIN_PGN)
    duplicate = make_game_payload(url="https://www.chess.com/game/live/100001", pgn=SAMPLE_WIN_PGN)

    parsed_list = parse_archive_games(
        [first, duplicate],
        player_username="alice_chess",
        archive=ARCHIVE_JAN,
    )

    assert len(parsed_list) == 1
    assert parsed_list[0].needs_review is True
    assert parsed_list[0].outcome == "unclear"
    assert parsed_list[0].review_reason is not None
    assert DUPLICATE_URL_REASON in parsed_list[0].review_reason
