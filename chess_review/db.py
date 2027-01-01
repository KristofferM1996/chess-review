"""SQL Server / Azure SQL repository backed by external T-SQL files."""

from __future__ import annotations

import logging
import os
import re
import struct
import time
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from chess_review.models import (
    AnalysisSettings,
    ArchiveReconciliationRow,
    ArchiveRef,
    ArchiveSyncState,
    GameAnalysisResult,
    LastRun,
    LichessStudyState,
    ParsedGame,
    PendingAnalysisGame,
    PendingUploadGame,
    PlayerGameCounts,
    PracticePuzzleCandidate,
    ReviewGameRow,
    ReviewReasonCount,
    SendingUploadRecord,
    SentUploadRecord,
    StatusOverview,
)
from chess_review.sql_loader import (
    list_report_sql_files,
    list_sql_files,
    load_report_sql,
    load_sql,
)

SENSITIVE_CONN_KEYS = frozenset({"password", "pwd", "accesstoken", "secret"})
SQL_COPT_SS_ACCESS_TOKEN = 1256
AZURE_SQL_RESOURCE = "https://database.windows.net/"
logger = logging.getLogger(__name__)


class GameRepository(Protocol):
    """Persistence contract shared by SqlServerRepository and offline test fakes."""

    def initialize_schema(self) -> None: ...

    def initialize_report_views(self) -> None: ...

    def get_archive_sync_map(self, player_username: str) -> dict[str, ArchiveSyncState]: ...

    def get_existing_game_urls(self, player_username: str) -> set[str]: ...

    def save_archive_and_games(
        self,
        archive: ArchiveRef,
        player_username: str,
        etag: str | None,
        fetched_at: datetime,
        raw_game_count: int,
        games: list[ParsedGame],
    ) -> tuple[int, int]: ...

    def record_archive_not_modified(
        self,
        archive: ArchiveRef,
        etag: str | None,
        fetched_at: datetime,
    ) -> None: ...

    def start_sync_run(
        self,
        player_username: str,
        started_at: datetime,
        *,
        dry_run: bool,
    ) -> int: ...

    def finish_sync_run(
        self,
        run_id: int,
        *,
        finished_at: datetime,
        status: str,
        archives_checked: int,
        archives_not_modified: int,
        games_fetched: int,
        games_inserted: int,
        games_updated: int,
        games_analyzed: int,
        games_sent: int,
        games_needs_review: int,
        discrepancy_count: int,
        error_message: str | None = None,
    ) -> None: ...

    def reconcile_player(self, player_username: str) -> list[ArchiveReconciliationRow]: ...

    def count_player_games(self, player_username: str) -> PlayerGameCounts: ...

    def get_review_reason_summary(self, player_username: str) -> list[ReviewReasonCount]: ...

    def list_games_needing_review(self, player_username: str) -> list[ReviewGameRow]: ...

    def get_status_overview(self, player_username: str) -> StatusOverview: ...

    def get_last_run(self, player_username: str) -> LastRun | None: ...

    def extend_analysis_sample(
        self, player_username: str, sample_size: int, selected_at: datetime
    ) -> None: ...

    def get_games_pending_analysis(
        self,
        player_username: str,
        *,
        limit: int = 10,
        game_url: str | None = None,
        stratified: bool = False,
        outcome: str | None = "loss",
        outdated_for: AnalysisSettings | None = None,
    ) -> list[PendingAnalysisGame]: ...

    def save_game_analysis(self, result: GameAnalysisResult) -> None: ...

    def upsert_lichess_study(self, study: LichessStudyState) -> None: ...

    def get_lichess_studies(self) -> list[LichessStudyState]: ...

    def get_games_pending_upload(
        self,
        player_username: str,
        *,
        limit: int = 10,
        game_url: str | None = None,
    ) -> list[PendingUploadGame]: ...

    def mark_upload_sending(
        self,
        *,
        game_url: str,
        study_id: str,
        chapter_name: str,
        attempt_at: datetime,
    ) -> None: ...

    def record_sending_error(
        self,
        *,
        game_url: str,
        attempt_at: datetime,
        last_error: str,
    ) -> None: ...

    def mark_upload_sent(
        self,
        *,
        game_url: str,
        study_id: str,
        chapter_id: str,
        chapter_url: str | None,
        chapter_name: str | None,
        confirmed_at: datetime,
    ) -> None: ...

    def mark_upload_status(
        self,
        *,
        game_url: str,
        upload_status: str,
        study_id: str | None,
        chapter_name: str | None,
        attempt_at: datetime,
        last_error: str | None,
    ) -> None: ...

    def get_sent_uploads(self, player_username: str) -> list[SentUploadRecord]: ...

    def get_sending_uploads(self, player_username: str) -> list[SendingUploadRecord]: ...

    def get_practice_puzzle_candidates(
        self, player_username: str
    ) -> list[PracticePuzzleCandidate]: ...


# A value in braces can hold a semicolon, and "}}" inside the braces means "}".
_CONN_PART_RE = re.compile(r"\s*([^=;]+?)\s*=\s*(\{(?:[^}]|\}\})*\}|[^;]*)\s*(?:;|$)")


def _parse_connection_parts(connection_string: str) -> list[tuple[str, str]]:
    return [(key, value.strip()) for key, value in _CONN_PART_RE.findall(connection_string)]


def redact_connection_string(connection_string: str) -> str:
    """Mask credential fields while keeping server and database visible for diagnostics."""
    safe_parts: list[str] = []
    for key, value in _parse_connection_parts(connection_string):
        if key.lower() in SENSITIVE_CONN_KEYS:
            safe_parts.append(f"{key}=***")
        else:
            safe_parts.append(f"{key}={value}")
    return ";".join(safe_parts)


def _extract_database_name(connection_string: str) -> str | None:
    for key, value in _parse_connection_parts(connection_string):
        if key.lower() in {"database", "initial catalog"}:
            return value
    return None


def _replace_database_name(connection_string: str, database_name: str) -> str:
    replaced: list[str] = []
    found = False
    for key, value in _parse_connection_parts(connection_string):
        if key.lower() in {"database", "initial catalog"}:
            replaced.append(f"{key}={database_name}")
            found = True
        else:
            replaced.append(f"{key}={value}")
    if not found:
        replaced.append(f"Database={database_name}")
    return ";".join(replaced)


def is_localdb_connection(connection_string: str) -> bool:
    return "(localdb)" in connection_string.lower()


def _validate_database_identifier(database_name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_]+", database_name):
        raise ValueError(
            f"Unsupported database name for automatic LocalDB creation: {database_name!r}"
        )
    return database_name


def ensure_localdb_database(connection_string: str) -> None:
    """Create the target database on LocalDB if it does not already exist."""
    if not is_localdb_connection(connection_string):
        return
    database_name = _extract_database_name(connection_string)
    if not database_name or database_name.lower() == "master":
        return
    safe_name = _validate_database_identifier(database_name)
    master_conn_str = _replace_database_name(connection_string, "master")

    import mssql_python

    conn = mssql_python.connect(master_conn_str, autocommit=True)
    try:
        cursor = conn.cursor()
        cursor.execute(f"IF DB_ID(N'{safe_name}') IS NULL CREATE DATABASE [{safe_name}];")
    finally:
        conn.close()


def _uses_active_directory_msi(connection_string: str) -> bool:
    for key, value in _parse_connection_parts(connection_string):
        if key.lower() == "authentication" and value.lower() == "activedirectorymsi":
            return True
    return False


def _strip_authentication_attribute(connection_string: str) -> str:
    kept = [
        f"{key}={value}"
        for key, value in _parse_connection_parts(connection_string)
        if key.lower() != "authentication"
    ]
    return ";".join(kept) + ";"


def _encode_access_token_struct(access_token: str) -> bytes:
    token_bytes = access_token.encode("utf-16-le")
    return struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)


def _acquire_app_service_msi_token(
    *,
    identity_endpoint: str,
    identity_header: str,
    resource: str = AZURE_SQL_RESOURCE,
    timeout_seconds: float = 15.0,
    max_attempts: int = 3,
    retry_wait_seconds: float = 2.0,
) -> str:
    """Acquire an Entra ID token from the Azure Functions Managed Identity endpoint."""
    attempts = max(1, max_attempts)
    for attempt in range(1, attempts + 1):
        try:
            response = httpx.get(
                identity_endpoint,
                params={"api-version": "2019-08-01", "resource": resource},
                headers={"X-IDENTITY-HEADER": identity_header},
                timeout=timeout_seconds,
            )
            if response.status_code in {429, 500, 502, 503, 504} and attempt < attempts:
                logger.warning(
                    "Transient HTTP %d from Managed Identity endpoint (attempt %d/%d). Retrying.",
                    response.status_code,
                    attempt,
                    attempts,
                )
                time.sleep(retry_wait_seconds * attempt)
                continue
            response.raise_for_status()
            payload = response.json()
            token = payload.get("access_token")
            if not isinstance(token, str) or not token.strip():
                raise RuntimeError(
                    "Managed Identity endpoint response did not include an access_token."
                )
            return token
        except httpx.TransportError as exc:
            if attempt < attempts:
                logger.warning(
                    "Transient error contacting Managed Identity endpoint (attempt %d/%d): %s.",
                    attempt,
                    attempts,
                    exc,
                )
                time.sleep(retry_wait_seconds * attempt)
                continue
            raise
    raise RuntimeError("Unreachable Managed Identity token loop exit.")


def _is_transient_azure_sql_wakeup_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    markers = (
        "40613",
        "40197",
        "40501",
        "not currently available",
        "login timeout",
        "timeout error [258]",
        "tcp provider: timeout",
        "timeout expired",
        "hyt00",
    )
    return any(marker in msg for marker in markers)


class SqlServerRepository:
    """T-SQL repository targeting SQL Server LocalDB and Azure SQL Database."""

    def __init__(self, connection: Any) -> None:
        self._conn = connection
        self._conn.autocommit = False

    @classmethod
    def connect(
        cls,
        connection_string: str,
        *,
        create_localdb_if_missing: bool = False,
        max_wakeup_attempts: int = 5,
        wakeup_wait_seconds: float = 15.0,
    ) -> SqlServerRepository:
        if create_localdb_if_missing:
            ensure_localdb_database(connection_string)
        import mssql_python

        effective_conn_str = connection_string
        connect_kwargs: dict[str, Any] = {"autocommit": False}

        identity_endpoint = os.environ.get("IDENTITY_ENDPOINT")
        identity_header = os.environ.get("IDENTITY_HEADER")
        if _uses_active_directory_msi(connection_string) and identity_endpoint and identity_header:
            token = _acquire_app_service_msi_token(
                identity_endpoint=identity_endpoint,
                identity_header=identity_header,
            )
            effective_conn_str = _strip_authentication_attribute(connection_string)
            connect_kwargs["attrs_before"] = {
                SQL_COPT_SS_ACCESS_TOKEN: _encode_access_token_struct(token)
            }

        attempts = 1 if is_localdb_connection(connection_string) else max(1, max_wakeup_attempts)
        for attempt in range(1, attempts + 1):
            try:
                conn = mssql_python.connect(effective_conn_str, **connect_kwargs)
                return cls(conn)
            except Exception as exc:
                if attempt < attempts and _is_transient_azure_sql_wakeup_error(exc):
                    logger.warning(
                        "Azure SQL appears paused/resuming (attempt %d/%d): %s. "
                        "Waiting %.0fs before retry.",
                        attempt,
                        attempts,
                        exc,
                        wakeup_wait_seconds,
                    )
                    time.sleep(wakeup_wait_seconds)
                    continue
                raise
        raise RuntimeError("Unreachable Azure SQL connect loop exit.")

    def __enter__(self) -> SqlServerRepository:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._conn.close()

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        """Run a read-only query that is used in one place only."""
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, params)
            return [tuple(row) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def initialize_schema(self) -> None:
        """Apply new T-SQL schema migrations once, and all views every time, atomically."""
        schema_files = list_sql_files("schema")
        view_files = list_sql_files("views")
        record_migration_sql = load_sql("queries/record_schema_migration.sql")
        now_utc = datetime.now(UTC).replace(tzinfo=None)
        now_utc = now_utc.replace(microsecond=(now_utc.microsecond // 1000) * 1000)

        cursor = self._conn.cursor()
        try:
            cursor.execute("SELECT OBJECT_ID(N'dbo.schema_migrations', N'U');")
            applied: set[str] = set()
            if cursor.fetchone()[0] is not None:
                cursor.execute(load_sql("queries/get_applied_migrations.sql"))
                applied = {str(row[0]) for row in cursor.fetchall()}
            for schema_file in schema_files:
                if schema_file in applied:
                    continue
                cursor.execute(load_sql(schema_file))
                cursor.execute(record_migration_sql, (schema_file, now_utc))
            for view_file in view_files:
                cursor.execute(load_sql(view_file))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def initialize_report_views(self) -> None:
        """Apply all ordered T-SQL views under power-bi/sql/ in one transaction."""
        report_files = list_report_sql_files()
        if not report_files:
            return
        cursor = self._conn.cursor()
        try:
            for report_file in report_files:
                cursor.execute(load_report_sql(report_file))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def get_archive_sync_map(self, player_username: str) -> dict[str, ArchiveSyncState]:
        sql = load_sql("queries/get_archive_sync.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        result: dict[str, ArchiveSyncState] = {}
        for row in rows:
            state = ArchiveSyncState(
                archive_url=str(row[0]),
                etag=row[1],
                last_fetched_at=row[2],
                last_http_status=int(row[3]),
                last_seen_game_count=int(row[4]),
            )
            result[state.archive_url] = state
        return result

    def get_existing_game_urls(self, player_username: str) -> set[str]:
        sql = load_sql("queries/get_existing_game_urls.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()
        return {str(row[0]) for row in rows}

    def save_archive_and_games(
        self,
        archive: ArchiveRef,
        player_username: str,
        etag: str | None,
        fetched_at: datetime,
        raw_game_count: int,
        games: list[ParsedGame],
    ) -> tuple[int, int]:
        """Store archive sync state (including last_fetched_at) and games in one transaction."""
        upsert_archive_sql = load_sql("queries/upsert_archive_sync.sql")
        upsert_game_sql = load_sql("queries/upsert_game.sql")
        inserted = 0
        updated = 0

        cursor = self._conn.cursor()
        try:
            cursor.execute(
                upsert_archive_sql,
                (
                    archive.archive_url,
                    player_username,
                    archive.year,
                    archive.month,
                    etag,
                    fetched_at,
                    200,
                    raw_game_count,
                ),
            )
            for game in games:
                cursor.execute(
                    upsert_game_sql,
                    (
                        game.game_url,
                        game.chesscom_uuid,
                        game.archive_url,
                        game.player_username,
                        game.player_color,
                        game.player_rating,
                        game.opponent_username,
                        game.opponent_rating,
                        game.player_result_code,
                        game.opponent_result_code,
                        game.outcome,
                        game.rules,
                        game.time_class,
                        game.time_control,
                        game.rated,
                        game.end_time_utc,
                        game.eco_code,
                        game.opening_url,
                        game.opening_name,
                        game.ply_count,
                        game.pgn,
                        game.needs_review,
                        game.review_reason,
                        fetched_at,
                        game.start_time_utc,
                    ),
                )
                action_row = cursor.fetchone()
                action = str(action_row[0]).upper() if action_row else ""
                if action == "INSERT":
                    inserted += 1
                else:
                    updated += 1
            self._conn.commit()
            return inserted, updated
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def record_archive_not_modified(
        self,
        archive: ArchiveRef,
        etag: str | None,
        fetched_at: datetime,
    ) -> None:
        sql = load_sql("queries/touch_archive_not_modified.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (etag, fetched_at, archive.archive_url))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def start_sync_run(
        self,
        player_username: str,
        started_at: datetime,
        *,
        dry_run: bool,
    ) -> int:
        sql = load_sql("queries/start_sync_run.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username, started_at, dry_run))
            row = cursor.fetchone()
            self._conn.commit()
            return int(row[0])
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def finish_sync_run(
        self,
        run_id: int,
        *,
        finished_at: datetime,
        status: str,
        archives_checked: int,
        archives_not_modified: int,
        games_fetched: int,
        games_inserted: int,
        games_updated: int,
        games_analyzed: int,
        games_sent: int,
        games_needs_review: int,
        discrepancy_count: int,
        error_message: str | None = None,
    ) -> None:
        sql = load_sql("queries/finish_sync_run.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(
                sql,
                (
                    finished_at,
                    status,
                    archives_checked,
                    archives_not_modified,
                    games_fetched,
                    games_inserted,
                    games_updated,
                    games_analyzed,
                    games_sent,
                    games_needs_review,
                    discrepancy_count,
                    error_message[:1000] if error_message else None,
                    run_id,
                ),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def reconcile_player(self, player_username: str) -> list[ArchiveReconciliationRow]:
        sql = load_sql("queries/reconcile_player.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            ArchiveReconciliationRow(
                archive_url=str(row[0]),
                archive_year=int(row[1]),
                archive_month=int(row[2]),
                expected_game_count=int(row[3]),
                stored_game_count=int(row[4]),
                needs_review_count=int(row[5]),
                count_diff=int(row[6]),
            )
            for row in rows
        ]

    def count_player_games(self, player_username: str) -> PlayerGameCounts:
        sql = load_sql("queries/count_player_games.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            row = cursor.fetchone()
        finally:
            cursor.close()

        if row is None:
            return PlayerGameCounts(total_games=0, loss_games=0, needs_review_games=0)
        return PlayerGameCounts(
            total_games=int(row[0]),
            loss_games=int(row[1]),
            needs_review_games=int(row[2]),
        )

    def get_review_reason_summary(self, player_username: str) -> list[ReviewReasonCount]:
        sql = load_sql("queries/get_review_reason_summary.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            ReviewReasonCount(review_reason=str(row[0]), game_count=int(row[1])) for row in rows
        ]

    def list_games_needing_review(self, player_username: str) -> list[ReviewGameRow]:
        sql = load_sql("queries/list_games_needing_review.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            ReviewGameRow(
                game_url=str(row[0]),
                archive_year=int(row[1]),
                archive_month=int(row[2]),
                outcome=str(row[3]),
                rules=str(row[4]) if row[4] is not None else None,
                time_class=str(row[5]) if row[5] is not None else None,
                ply_count=int(row[6]) if row[6] is not None else None,
                review_reason=str(row[7]),
            )
            for row in rows
        ]

    def get_status_overview(self, player_username: str) -> StatusOverview:
        sql = load_sql("queries/get_status_overview.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username, player_username, player_username))
            row = cursor.fetchone()
        finally:
            cursor.close()

        if row is None:
            return StatusOverview(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
        return StatusOverview(
            total_games=int(row[0]),
            total_losses=int(row[1]),
            games_needs_review=int(row[2]),
            analyzed_games=int(row[3]),
            mistakes_found=int(row[4]),
            no_major_mistake=int(row[5]),
            pending_analysis=int(row[6]),
            uploads_sent=int(row[7]),
            uploads_sending=int(row[8]),
            uploads_study_full=int(row[9]),
            uploads_needs_review=int(row[10]),
            pending_upload=int(row[11]),
            analyses_needs_review=int(row[12]),
        )

    def get_last_run(self, player_username: str) -> LastRun | None:
        cursor = self._conn.cursor()
        try:
            cursor.execute(load_sql("queries/get_last_run.sql"), (player_username,))
            row = cursor.fetchone()
        finally:
            cursor.close()
        return LastRun(*row) if row is not None else None

    def extend_analysis_sample(
        self, player_username: str, sample_size: int, selected_at: datetime
    ) -> None:
        sql = load_sql("queries/extend_analysis_sample.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username, sample_size, selected_at))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def get_games_pending_analysis(
        self,
        player_username: str,
        *,
        limit: int = 10,
        game_url: str | None = None,
        stratified: bool = False,
        outcome: str | None = "loss",
        outdated_for: AnalysisSettings | None = None,
    ) -> list[PendingAnalysisGame]:
        cursor = self._conn.cursor()
        try:
            if outdated_for is not None:
                sql = load_sql("queries/get_games_with_outdated_analysis.sql")
                cursor.execute(
                    sql,
                    (
                        limit,
                        player_username,
                        game_url,
                        outcome,
                        outdated_for.engine_name,
                        outdated_for.depth,
                        outdated_for.blunder_threshold_cp,
                        outdated_for.version,
                    ),
                )
            elif stratified and game_url is None:
                sql = load_sql("queries/get_games_pending_analysis_stratified.sql")
                cursor.execute(sql, (player_username, limit))
            else:
                sql = load_sql("queries/get_games_pending_analysis.sql")
                cursor.execute(sql, (limit, player_username, game_url, outcome))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            PendingAnalysisGame(
                game_url=str(row[0]),
                player_username=str(row[1]),
                player_color=str(row[2]),
                end_time_utc=row[3],
                opening_name=str(row[4]) if row[4] is not None else None,
                eco_code=str(row[5]) if row[5] is not None else None,
                time_class=str(row[6]) if row[6] is not None else None,
                ply_count=int(row[7]) if row[7] is not None else None,
                pgn=str(row[8]),
            )
            for row in rows
        ]

    def save_game_analysis(self, result: GameAnalysisResult) -> None:
        sql = load_sql("queries/upsert_game_analysis.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(
                sql,
                (
                    result.game_url,
                    result.analysis_status,
                    result.engine_name,
                    result.analysis_depth,
                    result.blunder_threshold_cp,
                    result.mistake_ply,
                    result.mistake_move_number,
                    result.mistake_san,
                    result.mistake_uci,
                    result.best_move_san,
                    result.best_move_uci,
                    result.best_line_san,
                    result.best_line_uci,
                    result.eval_before_cp,
                    result.eval_after_cp,
                    result.cp_loss,
                    result.win_chance_drop,
                    result.eval_before_text,
                    result.eval_after_text,
                    result.game_phase,
                    result.clock_remaining_seconds,
                    result.mistake_fen,
                    result.comment_text,
                    result.analysis_note,
                    result.analyzed_at_utc,
                    result.analysis_version,
                ),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def upsert_lichess_study(self, study: LichessStudyState) -> None:
        sql = load_sql("queries/upsert_lichess_study.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(
                sql,
                (
                    study.study_id,
                    study.study_name,
                    study.chapter_count,
                    study.max_chapters,
                    study.is_full,
                    study.last_checked_at_utc,
                ),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def get_lichess_studies(self) -> list[LichessStudyState]:
        sql = load_sql("queries/get_lichess_studies.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql)
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            LichessStudyState(
                study_id=str(row[0]),
                study_name=str(row[1]) if row[1] is not None else None,
                chapter_count=int(row[2]),
                max_chapters=int(row[3]),
                is_full=bool(row[4]),
                last_checked_at_utc=row[5],
            )
            for row in rows
        ]

    def get_games_pending_upload(
        self,
        player_username: str,
        *,
        limit: int = 10,
        game_url: str | None = None,
    ) -> list[PendingUploadGame]:
        sql = load_sql("queries/get_games_pending_upload.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (limit, player_username, game_url, game_url))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            PendingUploadGame(
                game_url=str(row[0]),
                player_username=str(row[1]),
                player_color=str(row[2]),
                end_time_utc=row[3],
                opening_name=str(row[4]) if row[4] is not None else None,
                eco_code=str(row[5]) if row[5] is not None else None,
                time_class=str(row[6]) if row[6] is not None else None,
                pgn=str(row[7]),
                mistake_ply=int(row[8]),
                mistake_move_number=int(row[9]),
                mistake_san=str(row[10]),
                mistake_uci=str(row[11]),
                best_move_san=str(row[12]),
                best_move_uci=str(row[13]),
                best_line_san=str(row[14]) if row[14] is not None else None,
                best_line_uci=str(row[15]) if row[15] is not None else None,
                eval_before_cp=int(row[16]) if row[16] is not None else None,
                eval_after_cp=int(row[17]) if row[17] is not None else None,
                cp_loss=int(row[18]) if row[18] is not None else None,
                win_chance_drop=float(row[19]) if row[19] is not None else None,
                eval_before_text=str(row[20]) if row[20] is not None else None,
                eval_after_text=str(row[21]) if row[21] is not None else None,
                game_phase=str(row[22]) if row[22] is not None else None,
                clock_remaining_seconds=float(row[23]) if row[23] is not None else None,
                mistake_fen=str(row[24]) if row[24] is not None else None,
                comment_text=str(row[25]),
                upload_status=str(row[26]) if row[26] is not None else None,
                lichess_study_id=str(row[27]) if row[27] is not None else None,
                attempt_count=int(row[28]),
            )
            for row in rows
        ]

    def mark_upload_sending(
        self,
        *,
        game_url: str,
        study_id: str,
        chapter_name: str,
        attempt_at: datetime,
    ) -> None:
        sql = load_sql("queries/mark_upload_sending.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (game_url, study_id, chapter_name[:120], attempt_at))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def record_sending_error(
        self,
        *,
        game_url: str,
        attempt_at: datetime,
        last_error: str,
    ) -> None:
        sql = load_sql("queries/record_sending_error.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (attempt_at, last_error[:1000], game_url))
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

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
        sql = load_sql("queries/mark_upload_sent.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(
                sql,
                (
                    game_url,
                    study_id,
                    chapter_id,
                    chapter_url,
                    chapter_name[:120] if chapter_name else None,
                    confirmed_at,
                ),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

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
        sql = load_sql("queries/mark_upload_status.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(
                sql,
                (
                    game_url,
                    upload_status,
                    study_id,
                    chapter_name[:120] if chapter_name else None,
                    attempt_at,
                    last_error[:1000] if last_error else None,
                ),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        finally:
            cursor.close()

    def get_sent_uploads(self, player_username: str) -> list[SentUploadRecord]:
        sql = load_sql("queries/get_sent_uploads.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            SentUploadRecord(
                game_url=str(row[0]),
                lichess_study_id=str(row[1]),
                lichess_chapter_id=str(row[2]),
                lichess_chapter_url=str(row[3]) if row[3] is not None else None,
                chapter_name=str(row[4]) if row[4] is not None else None,
                confirmed_at_utc=row[5],
            )
            for row in rows
        ]

    def get_sending_uploads(self, player_username: str) -> list[SendingUploadRecord]:
        sql = load_sql("queries/get_sending_uploads.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            SendingUploadRecord(
                game_url=str(row[0]),
                lichess_study_id=str(row[1]) if row[1] is not None else None,
                attempt_count=int(row[2]),
                last_attempt_at_utc=row[3],
                last_error=str(row[4]) if row[4] is not None else None,
            )
            for row in rows
        ]

    def get_practice_puzzle_candidates(self, player_username: str) -> list[PracticePuzzleCandidate]:
        sql = load_sql("queries/export_practice_puzzles.sql")
        cursor = self._conn.cursor()
        try:
            cursor.execute(sql, (player_username,))
            rows = cursor.fetchall()
        finally:
            cursor.close()

        return [
            PracticePuzzleCandidate(
                game_url=str(row[0]),
                player_color=str(row[1]),
                time_class=str(row[2]) if row[2] is not None else None,
                opening_family=str(row[3]),
                game_phase=str(row[4]) if row[4] is not None else None,
                mistake_ply=int(row[5]),
                mistake_move_number=int(row[6]),
                mistake_san=str(row[7]),
                mistake_uci=str(row[8]),
                best_move_san=str(row[9]),
                best_move_uci=str(row[10]),
                best_line_san=str(row[11]) if row[11] is not None else None,
                best_line_uci=str(row[12]) if row[12] is not None else None,
                eval_before_text=str(row[13]) if row[13] is not None else None,
                eval_after_text=str(row[14]) if row[14] is not None else None,
                cp_loss=int(row[15]) if row[15] is not None else None,
                win_chance_drop=float(row[16]) if row[16] is not None else None,
                clock_remaining_seconds=float(row[17]) if row[17] is not None else None,
                mistake_fen=str(row[18]),
                pgn=str(row[19]) if row[19] is not None else None,
            )
            for row in rows
        ]
