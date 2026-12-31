"""Offline tests for configuration loading and CLI exit codes."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from chess_review import cli
from chess_review.chesscom_client import ChessComClient
from chess_review.config import ConfigError, load_dotenv_file, load_settings
from chess_review.models import (
    LichessStudyState,
    ReviewGameRow,
    ReviewReasonCount,
    StatusOverview,
)
from tests.fixtures import SAMPLE_WIN_PGN, make_game_payload


def test_load_dotenv_parses_comments_and_quotes(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# Comment line\n"
        'CHESSCOM_USERNAME="Alice_Chess"\n'
        "SQL_CONNECTION_STRING='Server=(localdb)\\MSSQLLocalDB;Database=ChessReview'\n",
        encoding="utf-8",
    )
    parsed = load_dotenv_file(env_file)
    assert parsed["CHESSCOM_USERNAME"] == "Alice_Chess"
    assert parsed["SQL_CONNECTION_STRING"] == r"Server=(localdb)\MSSQLLocalDB;Database=ChessReview"


def test_process_env_takes_precedence_over_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CHESSCOM_USERNAME=file_user\nSQL_CONNECTION_STRING=file_conn\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CHESSCOM_USERNAME", "Env_User")
    monkeypatch.delenv("SQL_CONNECTION_STRING", raising=False)

    settings = load_settings(env_file=env_file)
    assert settings.chesscom_username == "env_user"
    assert settings.sql_connection_string == "file_conn"


def test_missing_username_raises_config_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CHESSCOM_USERNAME", raising=False)
    monkeypatch.delenv("SQL_CONNECTION_STRING", raising=False)

    with pytest.raises(ConfigError, match="CHESSCOM_USERNAME"):
        load_settings(env_file=tmp_path / "missing.env")


def test_cli_dry_run_without_db_succeeds_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CHESSCOM_USERNAME=alice_chess\n", encoding="utf-8")
    monkeypatch.delenv("CHESSCOM_USERNAME", raising=False)
    monkeypatch.delenv("SQL_CONNECTION_STRING", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/games/archives"):
            return httpx.Response(
                200,
                json={"archives": ["https://api.chess.com/pub/player/alice_chess/games/2026/01"]},
            )
        return httpx.Response(
            200,
            json={"games": [make_game_payload(pgn=SAMPLE_WIN_PGN)]},
        )

    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        cli,
        "ChessComClient",
        lambda **kwargs: ChessComClient(transport=transport, sleep_fn=lambda _: None),
    )

    exit_code = cli.main(["--dry-run", "--env-file", str(env_file)])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "dry run" in out.lower()
    assert "fetched:               1" in out
    assert "would insert:          1" in out


def test_format_review_report_outputs_breakdown_and_urls() -> None:
    reasons = [ReviewReasonCount(review_reason="PGN contains no moves", game_count=1)]
    games = [
        ReviewGameRow(
            game_url="https://www.chess.com/game/live/100099",
            archive_year=2026,
            archive_month=1,
            outcome="win",
            rules="chess",
            time_class="rapid",
            ply_count=0,
            review_reason="PGN contains no moves",
        )
    ]
    report = cli.format_review_report(reasons, games)
    assert "Games needing review: 1" in report
    assert "1x PGN contains no moves" in report
    assert "https://www.chess.com/game/live/100099" in report


def test_load_settings_parses_lichess_study_urls_and_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CHESSCOM_USERNAME=alice_chess\n"
        "SQL_CONNECTION_STRING=Server=(localdb)\\MSSQLLocalDB;Database=ChessReview\n"
        "LICHESS_TOKEN=lip_dummy_token\n"
        "LICHESS_STUDY_IDS=https://lichess.org/study/AbCd1234/ChAp0001, EfGh5678\n"
        "ANALYSIS_DEPTH=12\n"
        "BLUNDER_THRESHOLD_CP=250\n",
        encoding="utf-8",
    )
    for var in (
        "CHESSCOM_USERNAME",
        "SQL_CONNECTION_STRING",
        "LICHESS_TOKEN",
        "LICHESS_STUDY_IDS",
        "LICHESS_STUDY_ID",
        "ANALYSIS_DEPTH",
        "BLUNDER_THRESHOLD_CP",
    ):
        monkeypatch.delenv(var, raising=False)

    settings = load_settings(env_file=env_file, require_lichess=True)
    assert settings.lichess_study_ids == ("AbCd1234", "EfGh5678")
    assert settings.analysis_depth == 12
    assert settings.blunder_threshold_cp == 250


def test_load_settings_rejects_invalid_lichess_study_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "CHESSCOM_USERNAME=alice_chess\n"
        "SQL_CONNECTION_STRING=conn\n"
        "LICHESS_TOKEN=lip_dummy\n"
        "LICHESS_STUDY_IDS=too_short\n",
        encoding="utf-8",
    )
    for var in ("CHESSCOM_USERNAME", "SQL_CONNECTION_STRING", "LICHESS_TOKEN", "LICHESS_STUDY_IDS"):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ConfigError, match="Invalid Lichess study ID"):
        load_settings(env_file=env_file, require_lichess=True)


def test_format_status_report_shows_counts_and_full_study() -> None:
    overview = StatusOverview(
        total_games=100,
        total_losses=45,
        games_needs_review=1,
        analyzed_games=10,
        mistakes_found=8,
        no_major_mistake=2,
        pending_analysis=34,
        uploads_sent=7,
        uploads_sending=0,
        uploads_study_full=1,
        uploads_needs_review=0,
        pending_upload=1,
    )
    studies = [
        LichessStudyState(
            study_id="Study001",
            study_name="Chess Review #1",
            chapter_count=64,
            max_chapters=64,
            is_full=True,
            last_checked_at_utc=None,
        )
    ]
    report = cli.format_status_report(overview, studies)
    assert "total games:           100" in report
    assert "mistakes found:      8" in report
    assert "Study001 (Chess Review #1): 64/64 chapters [FULL]" in report


def test_cli_rejects_non_positive_limit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CHESSCOM_USERNAME=alice_chess\n", encoding="utf-8")
    monkeypatch.delenv("CHESSCOM_USERNAME", raising=False)

    code = cli.main(["--dry-run", "--limit", "0", "--env-file", str(env_file)])
    assert code == 1
    assert "--limit must be a positive integer" in capsys.readouterr().err
