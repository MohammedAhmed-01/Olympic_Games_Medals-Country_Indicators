"""Data profiling for World Bank and later project datasets."""

from pathlib import Path
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT
from .logging_setup import get_logger


LOGGER = get_logger("profiling")


def _first_populated_year(df: pd.DataFrame) -> int | None:
    """Return the earliest numeric year column containing any data."""
    for column in df.columns:
        if str(column).isdigit() and pd.to_numeric(df[column], errors="coerce").notna().any():
            return int(column)
    return None


def profile_dataframe(df: pd.DataFrame, name: str) -> dict[str, Any]:
    """Profile a dataframe and save an HTML/Markdown-compatible report section."""
    numeric = df.select_dtypes(include="number")
    ranges: dict[str, dict[str, float | int | None]] = {}
    for column in numeric.columns:
        series = numeric[column].dropna()
        if series.empty:
            ranges[str(column)] = {"min": None, "median": None, "max": None}
        else:
            ranges[str(column)] = {
                "min": float(series.min()),
                "median": float(series.median()),
                "max": float(series.max()),
            }
    result = {
        "name": name,
        "rows": int(len(df)),
        "columns": int(len(df.columns)),
        "dtypes": {str(key): str(value) for key, value in df.dtypes.items()},
        "missing_share": {str(key): float(value) for key, value in df.isna().mean().items()},
        "duplicate_count": int(df.duplicated().sum()),
        "numeric_ranges": ranges,
    }
    reports_dir = PROJECT_ROOT / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    plot_dir = reports_dir / "figures"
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


def write_worldbank_quality_report(population: pd.DataFrame, gdp: pd.DataFrame) -> None:
    """Write before-cleaning World Bank quality report."""
    pop_profile = profile_dataframe(population, "wb_population")
    gdp_profile = profile_dataframe(gdp, "wb_gdp")
    games = pd.read_csv(PROJECT_ROOT / "data" / "interim" / "games_index.csv")
    held_games = games.loc[games["status"] == "held", "games_year"].astype(int)
    first_populated = _first_populated_year(population)
    first_gdp = _first_populated_year(gdp)
    pre_population_games = int(held_games.lt(first_populated).sum()) if first_populated else 0
    pre_gdp_games = int(held_games.lt(first_gdp).sum()) if first_gdp else 0
    latest_year_columns = [
        column for column in population.columns
        if str(column).isdigit()
    ][-3:]
    latest_year_stats = []
    for column in latest_year_columns:
        population_count = int(pd.to_numeric(population[column], errors="coerce").notna().sum())
        gdp_count = int(pd.to_numeric(gdp[column], errors="coerce").notna().sum())
        latest_year_stats.append(
            f"- {column}: population {population_count}/{len(population)} populated "
            f"(completely empty: {'yes' if population_count == 0 else 'no'}); "
            f"GDP {gdp_count}/{len(gdp)} populated "
            f"(completely empty: {'yes' if gdp_count == 0 else 'no'})"
        )
    lines = [
        "# Data Quality Report",
        "",
        "## before cleaning",
        "",
        f"- Population shape: {pop_profile['rows']} rows x {pop_profile['columns']} columns",
        f"- Population duplicate rows: {pop_profile['duplicate_count']}",
        f"- GDP shape: {gdp_profile['rows']} rows x {gdp_profile['columns']} columns",
        f"- GDP duplicate rows: {gdp_profile['duplicate_count']}",
        f"- First populated population year observed: {first_populated}",
        f"- Held Games before the first populated population year: {pre_population_games}",
        f"- First populated GDP year observed: {first_gdp}",
        f"- Held Games before the first populated GDP year: {pre_gdp_games}",
        "",
        "No Games years before 1960 have World Bank population observations because the bulk series begins at 1960.",
        "",
        "### Last three year columns (retained)",
        "",
        *latest_year_stats,
        "",
        "### Population profile",
        "",
        f"- Dtypes: {pop_profile['dtypes']}",
        f"- Missing share: {pop_profile['missing_share']}",
        f"- Numeric ranges: {pop_profile['numeric_ranges']}",
        "",
        "### GDP profile",
        "",
        f"- Dtypes: {gdp_profile['dtypes']}",
        f"- Missing share: {gdp_profile['missing_share']}",
        f"- Numeric ranges: {gdp_profile['numeric_ranges']}",
        "",
    ]
    countries_path = PROJECT_ROOT / "data" / "interim" / "countries_api.csv"
    if countries_path.exists():
        countries_profile = profile_dataframe(
            pd.read_csv(countries_path), "countries_api"
        )
        lines += [
            "## countries_api", "",
            f"- Shape: {countries_profile['rows']} rows x {countries_profile['columns']} columns",
            f"- Duplicate rows: {countries_profile['duplicate_count']}",
            f"- Dtypes: {countries_profile['dtypes']}",
            f"- Missing share: {countries_profile['missing_share']}",
            "",
        ]
    else:
        LOGGER.warning("countries_api profile skipped: data/interim/countries_api.csv is missing")
        lines += ["## countries_api", "", "- Profile unavailable: input file is pending.", ""]

    parsed_dir = PROJECT_ROOT / "data" / "interim" / "medals_parsed"
    parsed_files = sorted(parsed_dir.glob("games_*.csv")) if parsed_dir.exists() else []
    if parsed_files:
        parsed = pd.concat(
            [pd.read_csv(path, dtype={"gold": str, "silver": str, "bronze": str, "total": str})
             for path in parsed_files],
            ignore_index=True,
        )
        parsed_profile = profile_dataframe(parsed, "medals_parsed")
        lines += [
            "## medals_parsed", "",
            f"- Shape: {parsed_profile['rows']} rows x {parsed_profile['columns']} columns",
            f"- Duplicate rows: {parsed_profile['duplicate_count']}",
            f"- Dtypes: {parsed_profile['dtypes']}",
            f"- Missing share: {parsed_profile['missing_share']}",
            "",
        ]
    else:
        LOGGER.warning("medals_parsed profile skipped: no per-Games parsed CSV files are present")
        lines += ["## medals_parsed", "", "- Profile unavailable: parsed files are pending.", ""]
    (PROJECT_ROOT / "reports" / "data_quality_report.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )


def main() -> None:
    """Profile available datasets and write the quality report."""
    interim = PROJECT_ROOT / "data" / "interim"
    population_path = interim / "wb_population_raw.csv"
    gdp_path = interim / "wb_gdp_raw.csv"
    if population_path.exists() and gdp_path.exists():
        write_worldbank_quality_report(
            pd.read_csv(population_path), pd.read_csv(gdp_path)
        )
        return
    LOGGER.warning("World Bank quality report skipped: one or both interim inputs are missing")
    countries_path = interim / "countries_api.csv"
    countries_lines = ["# Data Quality Report", ""]
    if countries_path.exists():
        profile = profile_dataframe(pd.read_csv(countries_path), "countries_api")
        countries_lines += [
            "## countries_api", "",
            f"- Shape: {profile['rows']} rows x {profile['columns']} columns",
            f"- Duplicate rows: {profile['duplicate_count']}", "",
        ]
    else:
        countries_lines += ["## countries_api", "", "- Profile unavailable: input file is pending.", ""]
    parsed_dir = interim / "medals_parsed"
    parsed_files = sorted(parsed_dir.glob("games_*.csv")) if parsed_dir.exists() else []
    if parsed_files:
        parsed = pd.concat([pd.read_csv(path) for path in parsed_files], ignore_index=True)
        profile = profile_dataframe(parsed, "medals_parsed")
        countries_lines += [
            "## medals_parsed", "",
            f"- Shape: {profile['rows']} rows x {profile['columns']} columns",
            f"- Duplicate rows: {profile['duplicate_count']}", "",
        ]
    else:
        countries_lines += ["## medals_parsed", "", "- Profile unavailable: parsed files are pending.", ""]
    (PROJECT_ROOT / "reports" / "data_quality_report.md").write_text(
        "\n".join(countries_lines), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
