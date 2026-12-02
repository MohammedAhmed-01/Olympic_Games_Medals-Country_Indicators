"""Compact quality profiling for ingested and parsed project datasets."""

import re
from pathlib import Path
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT, get
from .logging_setup import get_logger


LOGGER = get_logger("profiling")
COUNT_COLUMNS = ["gold", "silver", "bronze", "total_raw"]
NUMERIC_TEXT_RE = re.compile(r"\d+(?:,\d{3})*")


def _year_columns(df: pd.DataFrame) -> list[str]:
    return [str(column) for column in df.columns if str(column).isdigit()]


def _first_last_populated_year(df: pd.DataFrame) -> tuple[int | None, int | None]:
    years = _year_columns(df)
    populated = [
        int(year) for year in years
        if pd.to_numeric(df[year], errors="coerce").notna().any()
    ]
    return (min(populated), max(populated)) if populated else (None, None)


def _top_missing_lines(df: pd.DataFrame, limit: int = 5) -> list[str]:
    missing = df.isna().sum().sort_values(ascending=False, kind="stable").head(limit)
    lines = ["| Column | Missing | Missing share |", "|---|---:|---:|"]
    for column, count in missing.items():
        share = count / len(df) if len(df) else 0.0
        lines.append(f"| {column} | {int(count)} | {share:.1%} |")
    return lines


def profile_dataframe(
    df: pd.DataFrame,
    name: str,
    reports_dir: Path | None = None,
) -> dict[str, Any]:
    """Return basic profile facts and save histograms for numeric columns."""
    numeric = df.select_dtypes(include="number")
    ranges: dict[str, dict[str, float | int | None]] = {}
    for column in numeric.columns:
        series = numeric[column].dropna()
        ranges[str(column)] = (
            {"min": None, "median": None, "max": None}
            if series.empty
            else {
                "min": float(series.min()),
                "median": float(series.median()),
                "max": float(series.max()),
            }
        )
    result = {
        "name": name,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "duplicate_count": int(df.duplicated().sum()),
        "numeric_ranges": ranges,
    }
    output_dir = reports_dir or (PROJECT_ROOT / str(get("paths", "reports")))
    plot_dir = output_dir / "figures"
    plot_dir.mkdir(parents=True, exist_ok=True)
    for column in numeric.columns[:6]:
        series = numeric[column].dropna()
        if not series.empty:
            ax = series.plot(kind="hist", bins=20, title=f"{name}: {column}")
            ax.figure.tight_layout()
            ax.figure.savefig(plot_dir / f"{name}_{column}_hist.png")
            ax.figure.clf()
    LOGGER.info("Profiled %s: %d rows, %d columns", name, len(df), len(df.columns))
    return result


def _read_parsed_files(parsed_dir: Path) -> pd.DataFrame | None:
    files = sorted(parsed_dir.glob("games_*.csv")) if parsed_dir.exists() else []
    if not files:
        return None
    return pd.concat([pd.read_csv(path, dtype=str) for path in files], ignore_index=True)


def _write_worldbank_sections(
    lines: list[str],
    dataset: str,
    frame: pd.DataFrame | None,
    reports_dir: Path,
) -> None:
    lines.extend([f"## {dataset}", ""])
    if frame is None:
        lines.extend(["- Profile unavailable: input file is pending.", ""])
        return
    profile_dataframe(frame, dataset, reports_dir)
    first, last = _first_last_populated_year(frame)
    lines.extend([
        f"- Shape: {len(frame)} rows x {len(frame.columns)} columns",
        f"- Duplicate rows: {int(frame.duplicated().sum())}",
        f"- Populated year coverage: {first if first is not None else 'n/a'}"
        f" to {last if last is not None else 'n/a'}",
        "",
        "### Columns with highest missing share",
        "",
        *_top_missing_lines(frame),
        "",
    ])


def _write_countries_section(
    lines: list[str],
    frame: pd.DataFrame | None,
    reports_dir: Path,
) -> None:
    lines.extend(["## countries_api", ""])
    if frame is None:
        lines.extend(["- Profile unavailable: input file is pending.", ""])
        return
    profile_dataframe(frame, "countries_api", reports_dir)
    lines.extend([
        f"- Shape: {len(frame)} rows x {len(frame.columns)} columns",
        f"- Duplicate rows: {int(frame.duplicated().sum())}",
        "",
        "### Columns with highest missing share",
        "",
        *_top_missing_lines(frame),
        "",
    ])


def _write_medals_section(
    lines: list[str],
    frame: pd.DataFrame | None,
    reports_dir: Path,
) -> None:
    lines.extend(["## medals_parsed", ""])
    if frame is None:
        lines.extend(["- Profile unavailable: parsed files are pending.", ""])
        return
    profile_dataframe(frame, "medals_parsed", reports_dir)
    year_values = pd.to_numeric(frame.get("games_year"), errors="coerce").dropna()
    first_year = int(year_values.min()) if not year_values.empty else "n/a"
    last_year = int(year_values.max()) if not year_values.empty else "n/a"
    noc_missing = int(frame["noc_code"].isna().sum()) if "noc_code" in frame else len(frame)
    noc_share = noc_missing / len(frame) if len(frame) else 0.0
    duplicates = (
        int(frame.duplicated(["games_year", "team_raw"]).sum())
        if {"games_year", "team_raw"}.issubset(frame.columns)
        else 0
    )
    lines.extend([
        f"- Shape: {len(frame)} rows x {len(frame.columns)} columns",
        f"- Games-year coverage: {first_year} to {last_year}",
        f"- Duplicate `(games_year, team_raw)` rows: {duplicates}",
        f"- Missing `noc_code`: {noc_missing}/{len(frame)} ({noc_share:.1%})",
        "",
        "### Columns with highest missing share",
        "",
        *_top_missing_lines(frame),
        "",
        "### Numeric-looking checks for text medal counts",
        "",
        "| Column | Populated | Numeric-looking | Other text |",
        "|---|---:|---:|---:|",
    ])
    for column in COUNT_COLUMNS:
        if column not in frame:
            lines.append(f"| {column} | 0 | 0 | 0 |")
            continue
        values = frame[column].dropna().astype(str).str.strip()
        numeric_looking = int(values.str.fullmatch(NUMERIC_TEXT_RE).sum())
        lines.append(
            f"| {column} | {len(values)} | {numeric_looking} | {len(values) - numeric_looking} |"
        )
    lines.append("")


def run_profiling(sample_n: int | None = None) -> Path:
    """Profile available datasets and write a compact data-quality report."""
    interim = PROJECT_ROOT / str(get("paths", "interim"))
    reports_dir = PROJECT_ROOT / str(get("paths", "reports"))
    if sample_n is not None:
        reports_dir = reports_dir / "sample"
        population_path = interim / f"wb_population_raw_sample.csv"
        gdp_path = interim / f"wb_gdp_raw_sample.csv"
        countries_path = interim / "countries_api_sample.csv"
        parsed_dir = interim / "medals_parsed" / "sample"
    else:
        population_path = interim / "wb_population_raw.csv"
        gdp_path = interim / "wb_gdp_raw.csv"
        countries_path = interim / "countries_api.csv"
        parsed_dir = interim / "medals_parsed"
    reports_dir.mkdir(parents=True, exist_ok=True)

    population = pd.read_csv(population_path) if population_path.exists() else None
    gdp = pd.read_csv(gdp_path) if gdp_path.exists() else None
    countries = pd.read_csv(countries_path) if countries_path.exists() else None
    parsed = _read_parsed_files(parsed_dir)

    lines = ["# Data Quality Report", ""]
    _write_worldbank_sections(lines, "wb_population", population, reports_dir)
    _write_worldbank_sections(lines, "wb_gdp", gdp, reports_dir)
    _write_countries_section(lines, countries, reports_dir)
    _write_medals_section(lines, parsed, reports_dir)
    output = reports_dir / "data_quality_report.md"
    output.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("Wrote data quality report: %s", output)
    return output


def main() -> None:
    """Run profiling for the production datasets."""
    run_profiling()


if __name__ == "__main__":
    main()
