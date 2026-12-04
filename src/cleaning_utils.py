"""Cleaning utilities placeholder for R4."""
from __future__ import annotations
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import pandas as pd
from .config import PROJECT_ROOT, get
from .logging_setup import get_logger

LOGGER = get_logger("cleaning")

CHANGELOG_COLUMNS = [
    "step", "column", "rule", "rows_affected", "before", "after", "timestamp_utc",
]
REJECT_REASON = "reject_reason"


def changelog_path() -> Path:
    
    return PROJECT_ROOT / str(get("paths", "reports")) / "cleaning_changelog.csv"


def rejected_path(source: str, rejected_dir: Path | None = None) -> Path:
   
    folder = rejected_dir or PROJECT_ROOT / str(get("paths", "rejected"))
    return Path(folder) / f"{source}_rejected.csv"


def reset_changelog(path: Path | None = None) -> Path:
    
    target = Path(path) if path else changelog_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(columns=CHANGELOG_COLUMNS).to_csv(target, index=False, encoding="utf-8")
    return target


def reset_rejected(source: str, rejected_dir: Path | None = None) -> None:
    
    target = rejected_path(source, rejected_dir)
    if target.exists():
        target.unlink()


def log_step(step: str, column: str, rule: str, rows_affected: int,
             before: Any, after: Any, path: Path | None = None) -> None:
    
    target = Path(path) if path else changelog_path()
    if not target.exists():
        reset_changelog(target)
    row = pd.DataFrame([{
        "step": step,
        "column": column,
        "rule": rule,
        "rows_affected": int(rows_affected),
        "before": before,
        "after": after,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }], columns=CHANGELOG_COLUMNS)
    row.to_csv(target, mode="a", header=False, index=False, encoding="utf-8")
    LOGGER.info("changelog step=%s column=%s rule=%s rows=%d before=%s after=%s",
                step, column, rule, rows_affected, before, after)


def reject_rows(df: pd.DataFrame, reason: str, source: str,
                rejected_dir: Path | None = None) -> int:
    
    if not reason or not str(reason).strip():
        raise ValueError("reject_rows needs a non-empty reason")
    if df.empty:
        return 0
    target = rejected_path(source, rejected_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    out = df.copy()
    out[REJECT_REASON] = reason
    if target.exists():
        existing = pd.read_csv(target, nrows=0)
        out = out.reindex(columns=list(existing.columns))
    out.to_csv(target, mode="a", header=not target.exists(), index=False, encoding="utf-8")
    LOGGER.info("rejected %d rows from %s: %s", len(out), source, reason)
    return len(out)


def normalize_text(value: Any) -> Any:

    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return pd.NA
    text = unicodedata.normalize("NFC", str(value)).replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return pd.NA if text == "" else text


def normalize_text_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    out = df.copy()
    for column in columns:
        if column in out.columns:
            out[column] = out[column].map(normalize_text).astype("object")
    return out


def validate_required_columns(df: pd.DataFrame, required_columns: list[str]) -> None:
    missing = [column for column in required_columns if column not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def missing_share(df: pd.DataFrame, columns: list[str] | None = None) -> pd.Series:
    cols = columns if columns is not None else list(df.columns)
    return (df[cols].isna().mean() * 100).round(2)


def quality_report(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "column": df.columns,
        "missing_values": [int(df[c].isna().sum()) for c in df.columns],
        "missing_percent": [round(float(df[c].isna().mean() * 100), 2) for c in df.columns],
        "data_type": [str(df[c].dtype) for c in df.columns],
        "unique_values": [int(df[c].nunique(dropna=True)) for c in df.columns],
    })





