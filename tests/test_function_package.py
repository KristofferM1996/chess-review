"""The Azure package must be complete and must not contain local settings."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from chess_review.sql_loader import SQL_ROOT
from scripts.build_function_zip import build


def test_package_has_all_code_an_executable_engine_and_no_settings(tmp_path: Path) -> None:
    engine = tmp_path / "stockfish"
    engine.write_bytes(b"\x7fELF fake engine")
    packages = tmp_path / "packages"
    (packages / "httpx").mkdir(parents=True)
    (packages / "httpx" / "__init__.py").write_text("")
    with zipfile.ZipFile(build(engine, packages, tmp_path / "package.zip")) as package:
        names = set(package.namelist())
        requirements = package.read("requirements.txt").decode()
        mode = package.getinfo("bin/stockfish").external_attr >> 16

    assert {"function_app.py", "host.json", "constraints.txt", "chess_review/db.py"} <= names
    assert ".python_packages/lib/site-packages/httpx/__init__.py" in names
    sql_files = {f"sql/{path.relative_to(SQL_ROOT).as_posix()}" for path in SQL_ROOT.rglob("*.sql")}
    assert sql_files <= names
    assert "-c constraints.txt" in requirements
    assert mode & 0o111
    assert not [name for name in names if ".env" in name or "__pycache__" in name]


def test_package_refuses_the_windows_engine(tmp_path: Path) -> None:
    engine = tmp_path / "stockfish.exe"
    engine.write_bytes(b"MZ")
    with pytest.raises(SystemExit, match="not a Linux program"):
        build(engine, tmp_path, tmp_path / "package.zip")
