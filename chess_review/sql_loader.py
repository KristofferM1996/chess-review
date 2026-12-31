"""Loader for T-SQL files stored under sql/ and power-bi/sql/."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SQL_ROOT = REPO_ROOT / "sql"
REPORT_SQL_ROOT = REPO_ROOT / "power-bi" / "sql"


@lru_cache(maxsize=64)
def load_sql(relative_path: str) -> str:
    """Read and cache a UTF-8 .sql file relative to the sql/ directory."""
    sql_path = (SQL_ROOT / relative_path).resolve()
    if not sql_path.is_file():
        raise FileNotFoundError(f"SQL file not found: {sql_path}")
    content = sql_path.read_text(encoding="utf-8").strip()
    if not content:
        raise ValueError(f"SQL file is empty: {sql_path}")
    return content


def list_sql_files(subdir: str) -> list[str]:
    """Return sorted relative POSIX paths of all .sql files in sql/<subdir>."""
    target_dir = (SQL_ROOT / subdir).resolve()
    if not target_dir.is_dir():
        raise FileNotFoundError(f"SQL directory not found: {target_dir}")
    return sorted(
        path.relative_to(SQL_ROOT).as_posix() for path in target_dir.glob("*.sql") if path.is_file()
    )


def list_report_sql_files() -> list[Path]:
    """Return sorted .sql files under power-bi/sql/ (empty list if directory is absent)."""
    if not REPORT_SQL_ROOT.is_dir():
        return []
    return sorted(path for path in REPORT_SQL_ROOT.glob("*.sql") if path.is_file())


def load_report_sql(path: Path) -> str:
    """Read a UTF-8 .sql file from power-bi/sql/."""
    content = path.read_text(encoding="utf-8").strip()
    if not content:
        raise ValueError(f"Report SQL file is empty: {path}")
    return content
