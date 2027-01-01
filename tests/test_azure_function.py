"""Offline tests for the Azure Functions pipeline wrapper and Bicep infrastructure templates."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from azure_function.function_app import (
    DAILY_SCHEDULE_CRON,
    parse_daily_limit,
    run_daily_pipeline,
)
from chess_review.analyzer import PositionEval
from chess_review.chesscom_client import ChessComClient
from chess_review.config import Settings
from chess_review.lichess_client import LichessClient
from chess_review.models import (
    ArchiveReconciliationRow,
    ArchiveRef,
    ArchiveSyncState,
    GameAnalysisResult,
    LichessStudyState,
    ParsedGame,
    PendingAnalysisGame,
    PendingUploadGame,
    PlayerGameCounts,
    ReviewReasonCount,
    SendingUploadRecord,
    SentUploadRecord,
)
from tests.fixtures import SAMPLE_LOSS_PGN, make_game_payload
from tests.test_analyzer import ScriptedEvaluator


class _InMemoryAzurePipelineRepo:
    """Minimal self-contained in-memory repository covering sync -> analyze -> publish."""

    def __init__(self) -> None:
        self.archives: dict[str, ArchiveSyncState] = {}
        self.games: dict[str, ParsedGame] = {}
        self.analyses: dict[str, GameAnalysisResult] = {}
        self.studies: dict[str, LichessStudyState] = {}
        self.uploads: dict[str, dict[str, object]] = {}
        self.runs: list[dict[str, object]] = []

    def get_archive_sync_map(self, player_username: str) -> dict[str, ArchiveSyncState]:
        return dict(self.archives)

    def get_existing_game_urls(self, player_username: str) -> set[str]:
        return set(self.games.keys())

    def save_archive_and_games(
        self,
        archive: ArchiveRef,
        player_username: str,
        etag: str | None,
        fetched_at: datetime,
        raw_game_count: int,
        games: list[ParsedGame],
    ) -> tuple[int, int]:
        self.archives[archive.archive_url] = ArchiveSyncState(
            archive_url=archive.archive_url,
            etag=etag,
            last_fetched_at=fetched_at,
            last_http_status=200,
            last_seen_game_count=raw_game_count,
        )
        inserted = 0
        updated = 0
        for g in games:
            if g.game_url in self.games:
                updated += 1
            else:
                inserted += 1
            self.games[g.game_url] = g
        return inserted, updated

    def record_archive_not_modified(
        self, archive: ArchiveRef, etag: str | None, fetched_at: datetime
    ) -> None:
        prev = self.archives[archive.archive_url]
        self.archives[archive.archive_url] = ArchiveSyncState(
            archive_url=prev.archive_url,
            etag=etag,
            last_fetched_at=fetched_at,
            last_http_status=304,
            last_seen_game_count=prev.last_seen_game_count,
        )

    def start_sync_run(self, player_username: str, started_at: datetime, *, dry_run: bool) -> int:
        self.runs.append({"status": "running", "player": player_username})
        return len(self.runs)

    def finish_sync_run(self, run_id: int, **kwargs: object) -> None:
        self.runs[run_id - 1].update(kwargs)

    def reconcile_player(self, player_username: str) -> list[ArchiveReconciliationRow]:
        rows: list[ArchiveReconciliationRow] = []
        for url, state in self.archives.items():
            stored = sum(1 for g in self.games.values() if g.archive_url == url)
            rows.append(
                ArchiveReconciliationRow(
                    archive_url=url,
                    archive_year=2026,
                    archive_month=2,
                    expected_game_count=state.last_seen_game_count,
                    stored_game_count=stored,
                    needs_review_count=0,
                    count_diff=stored - state.last_seen_game_count,
                )
            )
        return rows

    def count_player_games(self, player_username: str) -> PlayerGameCounts:
        losses = sum(1 for g in self.games.values() if g.outcome == "loss")
        review = sum(1 for g in self.games.values() if g.needs_review)
        return PlayerGameCounts(
            total_games=len(self.games),
            loss_games=losses,
            needs_review_games=review,
        )

    def get_review_reason_summary(self, player_username: str) -> list[ReviewReasonCount]:
        return []

    def get_games_pending_analysis(
        self,
        player_username: str,
        *,
        limit: int = 10,
        game_url: str | None = None,
        stratified: bool = False,
        outcome: str | None = "loss",
        outdated_for: object = None,
    ) -> list[PendingAnalysisGame]:
        result = [
            PendingAnalysisGame(
                game_url=g.game_url,
                player_username=g.player_username,
                player_color=g.player_color,
                end_time_utc=g.end_time_utc,
                opening_name=g.opening_name,
                eco_code=g.eco_code,
                time_class=g.time_class,
                ply_count=g.ply_count,
                pgn=g.pgn,
            )
            for g in self.games.values()
            if g.outcome == "loss" and g.game_url not in self.analyses
        ]
        return result[:limit]

    def save_game_analysis(self, result: GameAnalysisResult) -> None:
        self.analyses[result.game_url] = result

    def upsert_lichess_study(self, study: LichessStudyState) -> None:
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
        pending: list[PendingUploadGame] = []
        for url, analysis in self.analyses.items():
            if analysis.analysis_status != "mistake_found":
                continue
            if self.uploads.get(url, {}).get("status") == "sent":
                continue
            g = self.games[url]
            assert analysis.mistake_ply is not None
            assert analysis.mistake_move_number is not None
            assert analysis.mistake_san is not None
            assert analysis.mistake_uci is not None
            assert analysis.best_move_san is not None
            assert analysis.best_move_uci is not None
            assert analysis.comment_text is not None
            pending.append(
                PendingUploadGame(
                    game_url=url,
                    player_username=g.player_username,
                    player_color=g.player_color,
                    end_time_utc=g.end_time_utc,
                    opening_name=g.opening_name,
                    eco_code=g.eco_code,
                    time_class=g.time_class,
                    pgn=g.pgn,
                    mistake_ply=analysis.mistake_ply,
                    mistake_move_number=analysis.mistake_move_number,
                    mistake_san=analysis.mistake_san,
                    mistake_uci=analysis.mistake_uci,
                    best_move_san=analysis.best_move_san,
                    best_move_uci=analysis.best_move_uci,
                    best_line_san=analysis.best_line_san,
                    best_line_uci=analysis.best_line_uci,
                    eval_before_cp=analysis.eval_before_cp,
                    eval_after_cp=analysis.eval_after_cp,
                    cp_loss=analysis.cp_loss,
                    win_chance_drop=analysis.win_chance_drop,
                    eval_before_text=analysis.eval_before_text,
                    eval_after_text=analysis.eval_after_text,
                    game_phase=analysis.game_phase,
                    clock_remaining_seconds=analysis.clock_remaining_seconds,
                    mistake_fen=analysis.mistake_fen,
                    comment_text=analysis.comment_text,
                    upload_status=None,
                    lichess_study_id=None,
                    attempt_count=0,
                )
            )
        return pending[:limit]

    def mark_upload_sending(
        self, *, game_url: str, study_id: str, chapter_name: str, attempt_at: datetime
    ) -> None:
        self.uploads[game_url] = {
            "status": "sending",
            "study_id": study_id,
            "chapter_name": chapter_name,
        }

    def record_sending_error(self, *, game_url: str, attempt_at: datetime, last_error: str) -> None:
        if game_url in self.uploads:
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
        self.uploads[game_url] = {
            "status": "sent",
            "study_id": study_id,
            "chapter_id": chapter_id,
            "chapter_url": chapter_url,
        }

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
        self.uploads[game_url] = {"status": upload_status, "study_id": study_id}

    def get_sent_uploads(self, player_username: str) -> list[SentUploadRecord]:
        return [
            SentUploadRecord(
                game_url=url,
                lichess_study_id=str(data["study_id"]),
                lichess_chapter_id=str(data["chapter_id"]),
                lichess_chapter_url=str(data.get("chapter_url") or ""),
                chapter_name=str(data.get("chapter_name") or ""),
                confirmed_at_utc=None,
            )
            for url, data in self.uploads.items()
            if data.get("status") == "sent"
        ]

    def get_sending_uploads(self, player_username: str) -> list[SendingUploadRecord]:
        return [
            SendingUploadRecord(
                game_url=url,
                lichess_study_id=str(data["study_id"]),
                attempt_count=1,
                last_attempt_at_utc=None,
                last_error=None,
            )
            for url, data in self.uploads.items()
            if data.get("status") == "sending"
        ]


def test_parse_daily_limit_validates_positive_integers() -> None:
    assert parse_daily_limit(None, default=10) == 10
    assert parse_daily_limit("  ", default=10) == 10
    assert parse_daily_limit("5") == 5
    with pytest.raises(ValueError, match="positive integer"):
        parse_daily_limit("0")


def test_run_daily_pipeline_runs_sync_analyze_publish_and_reconcile_offline() -> None:
    archive_url = "https://api.chess.com/pub/player/alice_chess/games/2026/02"
    game_url = "https://www.chess.com/game/live/900101"
    payload = make_game_payload(
        url=game_url,
        white_user="carol_rook",
        white_rating=1450,
        white_result="win",
        black_user="alice_chess",
        black_rating=1410,
        black_result="resigned",
        pgn=SAMPLE_LOSS_PGN,
        time_class="rapid",
        rated=True,
        end_time=int(datetime(2026, 2, 10, 18, 0, 0).timestamp()),
    )

    def chesscom_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/games/archives"):
            return httpx.Response(200, json={"archives": [archive_url]})
        if str(request.url) == archive_url:
            return httpx.Response(200, headers={"ETag": 'W/"feb"'}, json={"games": [payload]})
        return httpx.Response(404)

    stored_chapters: list[str] = []

    def lichess_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/api/study/AbCd1234.pgn":
            return httpx.Response(200, text="\n\n".join(stored_chapters))
        if request.method == "POST" and request.url.path == "/api/study/AbCd1234/import-pgn":
            stored_chapters.append(
                f'[Event "Chess Review: Test"]\n'
                f'[ChapterURL "https://lichess.org/study/AbCd1234/ch000001"]\n'
                f'[Link "{game_url}"]\n\n1. e4 e5 *\n'
            )
            return httpx.Response(
                200,
                json={"chapters": [{"id": "ch000001", "name": "Test chapter"}]},
            )
        return httpx.Response(404)

    repo = _InMemoryAzurePipelineRepo()
    settings = Settings(
        chesscom_username="alice_chess",
        sql_connection_string=None,
        analysis_depth=12,
        blunder_threshold_cp=200,
        lichess_token="lip_fake_test_token",
        lichess_study_ids=("AbCd1234",),
    )

    @contextmanager
    def fake_evaluator_factory():
        yield ScriptedEvaluator(
            {
                0: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="e2e4"),
                1: PositionEval(score_white_cp=20, mate_white=None, best_move_uci="e7e5"),
                2: PositionEval(score_white_cp=15, mate_white=None, best_move_uci="g1f3"),
                3: PositionEval(score_white_cp=10, mate_white=None, best_move_uci="b8c6"),
                4: PositionEval(score_white_cp=360, mate_white=None, best_move_uci="f1b5"),
            }
        )

    with (
        ChessComClient(transport=httpx.MockTransport(chesscom_handler)) as chess_client,
        LichessClient(
            token="lip_fake_test_token",
            transport=httpx.MockTransport(lichess_handler),
        ) as lichess_client,
    ):
        summary = run_daily_pipeline(
            settings=settings,
            repo=repo,
            chesscom_client=chess_client,
            evaluator_factory=fake_evaluator_factory,
            lichess_client=lichess_client,
            daily_limit=5,
        )

    assert DAILY_SCHEDULE_CRON == "0 0 4 * * *"
    assert summary.games_fetched == 1
    assert summary.games_inserted == 1
    assert summary.games_analyzed == 1
    assert summary.mistakes_found == 1
    assert summary.games_sent == 1
    assert summary.discrepancy_count == 0
    assert repo.runs[-1]["status"] == "completed"

    # Nothing new to analyze: Stockfish must not be started.
    def must_not_start():
        raise AssertionError("Stockfish was started without any games to analyze")

    with (
        ChessComClient(transport=httpx.MockTransport(chesscom_handler)) as chess_client,
        LichessClient(
            token="lip_fake_test_token", transport=httpx.MockTransport(lichess_handler)
        ) as lichess_client,
    ):
        second = run_daily_pipeline(
            settings=settings,
            repo=repo,
            chesscom_client=chess_client,
            evaluator_factory=must_not_start,
            lichess_client=lichess_client,
        )
        assert second.games_analyzed == 0

        # A run with discrepancies must not be stored as completed.
        repo.uploads.clear()
        repo.analyses[game_url] = replace(
            repo.analyses[game_url], analysis_status="no_major_mistake"
        )
        third = run_daily_pipeline(
            settings=settings,
            repo=repo,
            chesscom_client=chess_client,
            evaluator_factory=must_not_start,
            lichess_client=lichess_client,
        )
    assert third.discrepancy_count == 1
    assert repo.runs[-1]["status"] == "failed"
    assert "1 discrepancies" in str(repo.runs[-1]["error_message"])


def test_bicep_templates_enforce_free_tier_autopause_passwordless_sql_and_privacy() -> None:
    root = Path(__file__).resolve().parent.parent
    main_bicep = (root / "infra" / "main.bicep").read_text(encoding="utf-8")
    budget_bicep = (root / "infra" / "budget.bicep").read_text(encoding="utf-8")
    arch_doc = (root / "docs" / "azure-architecture.md").read_text(encoding="utf-8")
    grant_sql = (root / "infra" / "sql_grant_managed_identity.sql").read_text(encoding="utf-8")

    # Cost guardrails: Azure SQL Free Offer + AutoPause (never BillOverUsage).
    assert "useFreeLimit: true" in main_bicep
    assert "freeLimitExhaustionBehavior: 'AutoPause'" in main_bicep
    assert "BillOverUsage" not in main_bicep

    # Zero-secret / passwordless security requirements.
    assert "azureADOnlyAuthentication: true" in main_bicep
    assert "enableRbacAuthorization: true" in main_bicep
    assert "allowBlobPublicAccess: false" in main_bicep
    assert "allowSharedKeyAccess: false" in main_bicep
    assert "listKeys()" not in main_bicep
    assert "Authentication=ActiveDirectoryMsi;" in main_bicep
    assert "@Microsoft.KeyVault(SecretUri=" in main_bicep
    assert "administratorLoginPassword" not in main_bicep

    # Budget alert and teardown command present and honest.
    assert "Microsoft.Consumption/budgets" in budget_bicep
    assert "do NOT automatically stop spending" in budget_bicep
    assert "az group delete" in arch_doc
    assert "FROM EXTERNAL PROVIDER" in grant_sql

    # No personal info or local paths in infrastructure files.
    for text in (main_bicep, budget_bicep, arch_doc, grant_sql):
        lowered = text.lower()
        assert "c:\\users\\" not in lowered
        assert "lip_" not in lowered


def test_azure_sql_msi_token_helpers_and_wakeup_detection() -> None:
    from chess_review.db import (
        _encode_access_token_struct,
        _is_transient_azure_sql_wakeup_error,
        _strip_authentication_attribute,
        _uses_active_directory_msi,
    )

    conn = (
        "Server=tcp:sql-example.database.windows.net,1433;"
        "Database=ChessReview;Encrypt=yes;TrustServerCertificate=no;"
        "Authentication=ActiveDirectoryMsi;"
    )
    assert _uses_active_directory_msi(conn) is True
    stripped = _strip_authentication_attribute(conn)
    assert "Authentication" not in stripped
    assert "Database=ChessReview" in stripped

    encoded = _encode_access_token_struct("abc")
    assert len(encoded) == 4 + len("abc".encode("utf-16-le"))

    assert _is_transient_azure_sql_wakeup_error(RuntimeError("Error 40613 database paused")) is True
    assert (
        _is_transient_azure_sql_wakeup_error(
            RuntimeError("DDBC Error: [Microsoft]TCP Provider: Timeout error [258].")
        )
        is True
    )
    assert _is_transient_azure_sql_wakeup_error(RuntimeError("Syntax error")) is False


def test_acquire_app_service_msi_token_retries_transient_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from chess_review.db import _acquire_app_service_msi_token

    calls = 0

    def fake_get(url: str, *, params: dict[str, str], headers: dict[str, str], timeout: float):
        nonlocal calls
        calls += 1
        req = httpx.Request("GET", url, params=params, headers=headers)
        if calls == 1:
            return httpx.Response(503, request=req, text="Service Unavailable")
        return httpx.Response(200, request=req, json={"access_token": "tok_test_123"})

    monkeypatch.setattr(httpx, "get", fake_get)
    token = _acquire_app_service_msi_token(
        identity_endpoint="http://127.0.0.1:42356/msi/token",
        identity_header="hdr",
        max_attempts=3,
        retry_wait_seconds=0.0,
    )
    assert token == "tok_test_123"
    assert calls == 2
