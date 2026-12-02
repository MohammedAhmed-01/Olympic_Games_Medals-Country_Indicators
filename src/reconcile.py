"""Reconcile raw, final and rejected records across available project sources."""

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT, get
from .logging_setup import get_logger


LOGGER = get_logger("reconcile")
ROW_COUNT_COLUMNS = ["source", "raw", "final", "rejected", "difference"]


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


def _csv_count(path: Path) -> int:
    return len(pd.read_csv(path))


def _rejected_count(path: Path) -> int:
    return _csv_count(path) if path.exists() else 0


def _checked_row(source: str, raw: int, final: int, rejected: int) -> dict[str, Any]:
    difference = raw - final - rejected
    if difference != 0:
        raise ValueError(
            f"Row-count reconciliation failed for {source}: "
            f"raw {raw} != final {final} + rejected {rejected} (difference {difference})"
        )
    return {
        "source": source,
        "raw": raw,
        "final": final,
        "rejected": rejected,
        "difference": difference,
    }


def build_row_counts() -> pd.DataFrame:
    """Write per-source counts, explicitly marking unavailable downstream outputs pending."""
    raw_dir = PROJECT_ROOT / str(get("paths", "raw"))
    interim_dir = PROJECT_ROOT / str(get("paths", "interim"))
    rejected_dir = PROJECT_ROOT / str(get("paths", "rejected"))
    rows: list[dict[str, Any]] = []

    worldbank_sources = [
        ("wb_population", "SP.POP.TOTL.zip", "wb_population_raw.csv",
         str(get("worldbank", "population_indicator"))),
        ("wb_gdp", "NY.GDP.MKTP.CD.zip", "wb_gdp_raw.csv",
         str(get("worldbank", "gdp_indicator"))),
    ]
    for source, archive_name, output_name, indicator in worldbank_sources:
        raw_path = raw_dir / archive_name
        final_path = interim_dir / output_name
        rejected_path = rejected_dir / f"{source}_rejected.csv"
        if not raw_path.exists():
            LOGGER.warning("Row-count reconciliation pending and skipped for %s: raw archive is missing", source)
            continue
        rejected = _rejected_count(rejected_path)
        raw = _worldbank_raw_count(raw_path, indicator)
        if not final_path.exists():
            LOGGER.warning("Row-count reconciliation pending and skipped for %s: final output is missing", source)
            continue
        rows.append(_checked_row(source, raw, _csv_count(final_path), rejected))

    countries_raw = raw_dir / "restcountries_all.json"
    countries_final = interim_dir / "countries_api.csv"
    countries_rejected = _rejected_count(rejected_dir / "countries_api_rejected.csv")
    if countries_raw.exists():
        payload = json.loads(countries_raw.read_text(encoding="utf-8"))
        raw = len(payload)
        if countries_final.exists():
            rows.append(_checked_row(
                "countries_api", raw, _csv_count(countries_final), countries_rejected
            ))
        else:
            LOGGER.warning("Row-count reconciliation pending and skipped for countries_api: final output is missing")
    else:
        LOGGER.warning("Row-count reconciliation pending and skipped for countries_api: raw response is missing")

    parsed_dir = interim_dir / "medals_parsed"
    parsed_files = sorted(parsed_dir.glob("games_*.csv")) if parsed_dir.exists() else []
    medals_rejected = _rejected_count(rejected_dir / "scrape_failures.csv")
    medals_final = interim_dir / "medals_clean.csv"
    if parsed_files:
        raw = sum(_csv_count(path) for path in parsed_files)
        if medals_final.exists():
            rows.append(_checked_row(
                "medals_parsed", raw, _csv_count(medals_final), medals_rejected
            ))
        else:
            LOGGER.warning("Row-count reconciliation pending and skipped for medals_parsed: cleaned output is missing")
    else:
        LOGGER.warning("Row-count reconciliation pending and skipped for medals_parsed: parsed input is missing")

    result = pd.DataFrame(rows, columns=ROW_COUNT_COLUMNS)
    report_path = PROJECT_ROOT / str(get("paths", "reports")) / "row_counts.csv"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(report_path, index=False, encoding="utf-8")
    LOGGER.info("Wrote row-count reconciliation: %s (%d sources)", report_path, len(result))
    return result


def validate_all(**kwargs: Any) -> None:
    """Reconcile available source rows, then run all registered validation checks."""
    build_row_counts()
    from .validate import validate_stage

    validate_stage(**kwargs)
