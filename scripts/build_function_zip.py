"""Build the package that is deployed to Azure Functions.

    python scripts/build_function_zip.py path/to/stockfish-linux-x86-64-universal

The result is chess-review-function.zip in the project folder.
"""

from __future__ import annotations

import argparse
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "chess-review-function.zip"
EXECUTABLE = 0o100755 << 16
REGULAR_FILE = 0o100644 << 16


def package_files() -> dict[str, Path]:
    """Names in the package, and the files they come from. Only code, never settings."""
    function = ROOT / "azure_function"
    files = {name: function / name for name in ("function_app.py", "host.json")}
    files["constraints.txt"] = ROOT / "constraints.txt"
    for folder, pattern in (("chess_review", "*.py"), ("sql", "*.sql")):
        for path in sorted((ROOT / folder).rglob(pattern)):
            files[path.relative_to(ROOT).as_posix()] = path
    return files


def build(stockfish: Path, output: Path = OUTPUT) -> Path:
    with stockfish.open("rb") as binary:
        if binary.read(4) != b"\x7fELF":
            raise SystemExit(f"{stockfish} is not a Linux program. Azure needs the Linux version.")

    requirements = (ROOT / "azure_function" / "requirements.txt").read_text(encoding="utf-8")
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as package:

        def add(name: str, content: bytes, mode: int = REGULAR_FILE) -> None:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix, so Linux reads the file mode.
            info.external_attr = mode
            package.writestr(info, content)

        for name, path in package_files().items():
            add(name, path.read_bytes())
        # In the package, constraints.txt is in the same folder.
        add(
            "requirements.txt",
            requirements.replace("../constraints.txt", "constraints.txt").encode(),
        )
        add("bin/stockfish", stockfish.read_bytes(), EXECUTABLE)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the package for Azure Functions.")
    parser.add_argument("stockfish", type=Path, help="Path to the Linux version of Stockfish")
    output = build(parser.parse_args().stockfish)
    print(f"Created {output} ({output.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
