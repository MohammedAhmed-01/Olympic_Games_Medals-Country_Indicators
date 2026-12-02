"""Verify that a clean offline copy can run and match the README final-table contract."""

from __future__ import annotations

import csv
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTRACT_RE = re.compile(r"<!-- final-table-contract\s*(.*?)\s*-->", re.DOTALL)


def _ignore(directory: str, names: list[str]) -> set[str]:
    return {
        name for name in names
        if name in {".git", ".venv", "__pycache__", ".pytest_cache"}
    }


def _read_contract(readme: Path) -> dict[str, str]:
    match = CONTRACT_RE.search(readme.read_text(encoding="utf-8"))
    if not match:
        raise ValueError("README is missing the final-table-contract comment block")
    values = {}
    for line in match.group(1).splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    required = {"path", "rows", "columns"}
    if not required.issubset(values):
        raise ValueError(f"README final-table-contract needs {sorted(required)}")
    return values


def _python_in(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def _compare_final_table(project: Path, contract: dict[str, str]) -> None:
    if contract["rows"].casefold() == "pending" or contract["columns"].casefold() == "pending":
        raise ValueError("README final-table-contract is pending; final-table comparison is unavailable")
    final_path = project / contract["path"]
    if not final_path.is_file():
        raise FileNotFoundError(f"Final table is missing: {final_path}")
    with final_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle)
        columns = next(reader, None)
        rows = sum(1 for _ in reader)
    expected_columns = contract["columns"].split(",")
    if rows != int(contract["rows"]) or columns != expected_columns:
        raise ValueError(
            f"Final-table mismatch: rows {rows} (README {contract['rows']}), "
            f"columns {columns} (README {expected_columns})"
        )


def run() -> int:
    """Create an isolated copy, run the offline pipeline and verify its outputs."""
    try:
        with tempfile.TemporaryDirectory(prefix="project7-fresh-copy-") as temporary:
            project = Path(temporary) / "project"
            shutil.copytree(ROOT, project, ignore=_ignore)
            venv = project / ".venv"
            subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
            python = _python_in(venv)
            subprocess.run(
                [str(python), "-m", "pip", "install", "-r", "requirements.txt"],
                cwd=project,
                check=True,
            )
            subprocess.run(
                [str(python), "-m", "src.pipeline", "--offline"],
                cwd=project,
                check=True,
            )
            subprocess.run(
                [
                    str(python),
                    "-c",
                    "from src.manifest import verify_manifest; verify_manifest()",
                ],
                cwd=project,
                check=True,
            )
            _compare_final_table(project, _read_contract(project / "README.md"))
        print("PASS: fresh-copy offline run, manifest and README final-table contract verified")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"FAIL: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(run())
