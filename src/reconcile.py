"""Reconcile available ingestion row counts before running validation."""

import io
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT, get
from .logging_setup import get_logger


LOGGER = get_logger("reconcile")
ROW_COUNT_COLUMNS = ["source", "raw", "final", "rejected"]


def _worldbank_raw_count(zip_path: Path, indicator: str) -> int:
    """Count source records after the same CSV header handling as ingestion."""
    skiprows = int(get("worldbank", "skiprows"))
    with zipfile.ZipFile(zip_path) as archive:
        members = [
            member for member in archive.namelist()
            if Path(member).name.startswith(f"API_{indicator}_")
            and Path(member).suffix.lower() == ".csv"
        ]
        if not members:
            raise FileNotFoundError(f"No source CSV for {indicator} in {zip_path}")
        frame = pd.read_csv(io.BytesIO(archive.read(members[0])), skiprows=skiprows)
    return len(frame)


def _row_count(path: Path) -> int:
    return len(pd.read_csv(path))


def build_row_counts() -> pd.DataFrame:
    """Write counts only for sources with both raw and ingested rows available."""
    raw_dir = PROJECT_ROOT / "data" / "raw"
    interim_dir = PROJECT_ROOT / "data" / "interim"
    rejected_dir = PROJECT_ROOT / "data" / "rejected"
    sources: list[tuple[str, str, str]] = [
        ("population", "SP.POP.TOTL.zip", "wb_population_raw.csv"),
        ("gdp", "NY.GDP.MKTP.CD.zip", "wb_gdp_raw.csv"),
    ]
    rows: list[dict[str, Any]] = []
    for source, archive_name, output_name in sources:
        raw_path = raw_dir / archive_name
        final_path = interim_dir / output_name
        if not raw_path.exists() or not final_path.exists():
            LOGGER.warning(
                "Row-count reconciliation skipped for %s: raw archive or ingested table is missing",
                source,
            )
            continue
        indicator = (
            str(get("worldbank", "population_indicator"))
            if source == "population"
            else str(get("worldbank", "gdp_indicator"))
        )
        raw_count = _worldbank_raw_count(raw_path, indicator)
        final_count = _row_count(final_path)
        rejected_path = rejected_dir / f"{source}_rejected.csv"
        rejected_count = _row_count(rejected_path) if rejected_path.exists() else 0
        rows.append({
            "source": source,
            "raw": raw_count,
            "final": final_count,
            "rejected": rejected_count,
        })

    pending = [
        ("countries_api", raw_dir / "restcountries_all.json", interim_dir / "countries_api.csv"),
        ("medals_clean", interim_dir / "medals_parsed", interim_dir / "medals_clean.csv"),
        ("indicators_long", interim_dir / "indicators_long.csv", interim_dir / "indicators_long.csv"),
    ]
    for source, raw_path, final_path in pending:
        if not raw_path.exists() or not final_path.exists():
            LOGGER.warning("Row-count reconciliation skipped for %s: upstream/downstream output is pending", source)

    result = pd.DataFrame(rows, columns=ROW_COUNT_COLUMNS)
    report_path = PROJECT_ROOT / "reports" / "row_counts.csv"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(report_path, index=False, encoding="utf-8")
    LOGGER.info("Wrote row-count reconciliation: %s (%d sources)", report_path, len(result))
    return result


def validate_all(**kwargs: Any) -> None:
    """Reconcile available source rows, then run all registered validation checks."""
    build_row_counts()
    from .validate import validate_stage

    validate_stage(**kwargs)
