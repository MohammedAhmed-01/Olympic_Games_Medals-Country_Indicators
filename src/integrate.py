"""Checked merges and main integration of medals, countries and indicators (R2, T2.4, T2.6-T2.8)."""

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT, get
from .logging_setup import get_logger


LOGGER = get_logger("integrate")

EXPECTED_CARDINALITIES = ("one_to_one", "many_to_one")
MERGE_LOG: list[dict[str, Any]] = []


class MergeCardinalityError(ValueError):
    """Raised when a merge does not have the expected key cardinality."""


class MissingDependencyError(FileNotFoundError):
    """Raised when upstream files needed by the integration stage do not exist."""


def clear_merge_log() -> None:
    MERGE_LOG.clear()


def merge_checked(left: pd.DataFrame, right: pd.DataFrame, on: str | list[str],
                  expected: str, name: str) -> pd.DataFrame:
    """Left-merge ``left`` with ``right`` after validating key cardinality.

    ``expected`` is ``one_to_one`` or ``many_to_one`` (many left rows per unique right key).
    Rows with a missing key never match (pandas would otherwise join NaN to NaN). The row count
    of ``left`` is always preserved. A structured entry is appended to ``MERGE_LOG`` and logged.
    """
    if expected not in EXPECTED_CARDINALITIES:
        raise ValueError(f"{name}: unsupported cardinality {expected!r}; use one of {EXPECTED_CARDINALITIES}")
    keys = [on] if isinstance(on, str) else list(on)
    for side, frame in (("left", left), ("right", right)):
        absent = [key for key in keys if key not in frame.columns]
        if absent:
            raise KeyError(f"{name}: merge key(s) {absent} missing from {side} table")

    duplicated_right = right.loc[right.duplicated(keys, keep=False), keys].drop_duplicates()
    if len(duplicated_right):
        sample = duplicated_right.head(5).to_dict("records")
        raise MergeCardinalityError(
            f"{name}: expected {expected} but right side has duplicate keys {keys} "
            f"({len(duplicated_right)} distinct keys, e.g. {sample})"
        )
    left_complete = left.dropna(subset=keys)
    if expected == "one_to_one":
        duplicated_left = left_complete.loc[left_complete.duplicated(keys, keep=False), keys].drop_duplicates()
        if len(duplicated_left):
            raise MergeCardinalityError(
                f"{name}: expected one_to_one but left side has duplicate keys {keys} "
                f"({len(duplicated_left)} distinct keys, e.g. {duplicated_left.head(5).to_dict('records')})"
            )

    right_usable = right.dropna(subset=keys)
    merged = left.merge(right_usable, how="left", on=keys, suffixes=("", "_right"), indicator=True)
    if len(merged) != len(left):
        raise MergeCardinalityError(f"{name}: row count changed from {len(left)} to {len(merged)}")
    matched = int((merged["_merge"] == "both").sum())
    left_only = len(left) - matched
    right_keys_seen = left_complete[keys].drop_duplicates()
    right_check = right.merge(right_keys_seen, how="left", on=keys, indicator=True)
    right_only = int((right_check["_merge"] == "left_only").sum())
    merged = merged.drop(columns="_merge")

    entry = {
        "name": name, "keys": keys, "expected": expected,
        "left_rows": len(left), "right_rows": len(right), "matched_rows": matched,
        "left_only_rows": left_only, "right_only_rows": right_only, "rows_after": len(merged),
    }
    MERGE_LOG.append(entry)
    LOGGER.info(
        "merge %s keys=%s expected=%s left=%d right=%d matched=%d left_only=%d right_only=%d after=%d",
        name, keys, expected, entry["left_rows"], entry["right_rows"], matched, left_only,
        right_only, entry["rows_after"],
    )
    return merged


def save_merge_log(path: Path) -> None:
    """Persist the structured merge log as JSON for the report and Figure 3."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(MERGE_LOG, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Main integration
# ---------------------------------------------------------------------------

COUNTRY_COLUMNS = ["cca2", "cioc", "name_common", "name_official", "region", "subregion"]


def input_paths() -> dict[str, Path]:
    interim = PROJECT_ROOT / str(get("paths", "interim"))
    return {
        "medals_stacked": interim / "medals_stacked.csv",
        "countries_api": interim / "countries_api.csv",
        "indicators_long": interim / "indicators_long.csv",
        "games_index": interim / "games_index.csv",
    }


def output_dirs(sample_n: int | None) -> dict[str, Path]:
    """Sample runs write below ``sample/`` subfolders so production outputs are never replaced."""
    final = PROJECT_ROOT / str(get("paths", "final"))
    reports = PROJECT_ROOT / str(get("paths", "reports"))
    if sample_n is not None:
        final, reports = final / "sample", reports / "sample"
    figures = PROJECT_ROOT / str(get("paths", "figures"))
    if sample_n is not None:
        figures = reports / "figures"
    return {"final": final, "reports": reports, "figures": figures}


def check_inputs(paths: dict[str, Path]) -> None:
    missing = {name: path for name, path in paths.items() if not path.exists()}
    if missing:
        lines = "\n".join(f"  - {name}: {path.relative_to(PROJECT_ROOT).as_posix()}" for name, path in missing.items())
        raise MissingDependencyError(
            "Integration cannot run; missing upstream input file(s):\n" + lines +
            "\nRun the upstream stages first (R1 games_index, R2 --download ingest, "
            "R3/R4 medals_stacked + team_mapping, R1/R3 indicators_long)."
        )


def _require_columns(frame: pd.DataFrame, columns: list[str], name: str) -> None:
    absent = [column for column in columns if column not in frame.columns]
    if absent:
        raise KeyError(f"{name} is missing required column(s): {absent}")


def attach_held_year(medals: pd.DataFrame, games_index: pd.DataFrame) -> pd.DataFrame:
    """Ensure ``held_year`` exists (Tokyo 2020 was held in 2021) without touching row counts."""
    medals = medals.copy()
    _require_columns(games_index, ["games_year", "held_year"], "games_index")
    lookup = games_index.drop_duplicates("games_year").set_index("games_year")["held_year"]
    if "held_year" not in medals.columns:
        medals["held_year"] = medals["games_year"].map(lookup)
    unmapped = medals.loc[medals["held_year"].isna(), "games_year"].unique()
    if len(unmapped):
        raise ValueError(f"games_year values without held_year in games_index: {sorted(unmapped)}")
    medals["held_year"] = pd.to_numeric(medals["held_year"]).astype("Int64")
    return medals


def apply_team_mapping(medals: pd.DataFrame) -> pd.DataFrame:
    """If medals carry no country_code yet, attach R4's team_mapping.csv (many teams-rows to one mapping row)."""
    if "country_code" in medals.columns:
        return medals
    mapping_path = PROJECT_ROOT / str(get("paths", "interim")) / "team_mapping.csv"
    if not mapping_path.exists():
        raise MissingDependencyError(
            "medals_stacked.csv has no country_code column and data/interim/team_mapping.csv (R4) does not exist"
        )
    mapping = pd.read_csv(mapping_path)
    _require_columns(mapping, ["team_original", "country_code", "mapping_type"], "team_mapping")
    _require_columns(medals, ["team_original"], "medals_stacked")
    return merge_checked(medals, mapping[["team_original", "country_code", "mapping_type"]],
                         on="team_original", expected="many_to_one", name="medals_x_team_mapping")


def integrate(medals: pd.DataFrame, countries: pd.DataFrame, indicators: pd.DataFrame,
              games_index: pd.DataFrame) -> pd.DataFrame:
    """Two checked left merges: medals->countries (country_code=cca3), then ->indicators (held_year=year)."""
    _require_columns(medals, ["games_year", "country_code"], "medals_stacked")
    _require_columns(countries, ["cca3"] + COUNTRY_COLUMNS, "countries_api")
    _require_columns(indicators, ["country_code", "year"], "indicators_long")
    medals = attach_held_year(medals, games_index)

    medal_columns = list(medals.columns)
    country_ref = countries[["cca3", "name_common", "region", "subregion"]].rename(
        columns={"cca3": "country_code"}
    )
    step1 = merge_checked(medals, country_ref, on="country_code", expected="many_to_one",
                          name="medals_stacked_x_countries_api")

    indicator_ref = indicators[["country_code", "year", "population", "gdp_usd"]].rename(
        columns={"year": "held_year"}
    ).copy()
    indicator_ref["held_year"] = pd.to_numeric(indicator_ref["held_year"]).astype("Int64")
    step2 = merge_checked(step1, indicator_ref, on=["country_code", "held_year"], expected="many_to_one",
                          name="medals_countries_x_indicators_long")
    if len(step2) != len(medals):
        raise MergeCardinalityError("Integration changed the number of medal rows")
    output_columns = medal_columns + [
        column for column in ["name_common", "region", "subregion", "population", "gdp_usd"]
        if column not in medal_columns
    ]
    return step2[output_columns]


def teams_without_country(final: pd.DataFrame) -> pd.DataFrame:
    """Teams with mapping_type == no_current_country and the Games years they competed in."""
    _require_columns(final, ["team_original", "mapping_type", "games_year"], "integrated medals")
    part = final.loc[final["mapping_type"] == "no_current_country"]
    grouped = part.groupby("team_original")["games_year"].agg(
        lambda years: ", ".join(str(int(y)) for y in sorted(set(years)))
    )
    counts = part.groupby("team_original")["games_year"].nunique()
    return pd.DataFrame({
        "team_original": grouped.index, "years_competed": grouped.to_numpy(),
        "games_count": counts.reindex(grouped.index).to_numpy(),
    }).reset_index(drop=True)


def egypt_case_study(final: pd.DataFrame, country_code: str = "EGY") -> pd.DataFrame:
    """One row per (Games, team label) mapped to Egypt, including United Arab Republic if R4 maps it."""
    needed = ["games_year", "team_original", "gold", "silver", "bronze", "population", "gdp_usd"]
    _require_columns(final, ["country_code"] + needed, "integrated medals")
    part = final.loc[final["country_code"] == country_code].copy()
    for column in ["gold", "silver", "bronze"]:
        part[column] = pd.to_numeric(part[column])
    grouped = part.groupby(["games_year", "team_original"], as_index=False).agg(
        gold=("gold", "sum"), silver=("silver", "sum"), bronze=("bronze", "sum"),
        population=("population", "first"), gdp_usd=("gdp_usd", "first"),
    )
    grouped["total_calc"] = grouped["gold"] + grouped["silver"] + grouped["bronze"]
    return grouped[["games_year", "team_original", "gold", "silver", "bronze",
                    "total_calc", "population", "gdp_usd"]].sort_values(["games_year", "team_original"])


def unmatched_country_info(final: pd.DataFrame) -> pd.DataFrame:
    """Medal rows without country metadata, grouped by country_code/team (for the report)."""
    unmatched = final.loc[final["name_common"].isna()]
    cols = [c for c in ["country_code", "team_original", "mapping_type"] if c in final.columns]
    if unmatched.empty:
        return pd.DataFrame(columns=cols + ["rows"])
    grouped = unmatched.groupby(cols, dropna=False).size().reset_index(name="rows")
    return grouped.sort_values("rows", ascending=False).reset_index(drop=True)


def integrate_stage(offline: bool = False, download: bool = False,
                    sample_n: int | None = None, **_: Any) -> None:
    """Pipeline entry: read upstream files, integrate, write outputs, report and Figure 3."""
    from .integration_report import write_figure_3, write_integration_report

    paths = input_paths()
    check_inputs(paths)
    out = output_dirs(sample_n)
    medals = pd.read_csv(paths["medals_stacked"])
    if sample_n is not None:
        medals = medals.iloc[:sample_n].copy()
        LOGGER.info("Sample mode: using first %d medal rows; outputs go to %s", sample_n, out["final"])
    countries = pd.read_csv(paths["countries_api"], keep_default_na=True)
    indicators = pd.read_csv(paths["indicators_long"])
    games_index = pd.read_csv(paths["games_index"])
    from .fetch_restcountries import unresolved_codes

    clear_merge_log()
    medals = apply_team_mapping(medals)
    if "country_code" in medals.columns:
        LOGGER.info("country_code values not in REST Countries cca3: %s",
                    unresolved_codes(medals["country_code"], countries) or "none")
    final = integrate(medals, countries, indicators, games_index)
    out["final"].mkdir(parents=True, exist_ok=True)
    out["reports"].mkdir(parents=True, exist_ok=True)
    final.to_csv(out["final"] / "medals_by_games_team.csv", index=False, encoding="utf-8")

    if "mapping_type" in final.columns:
        teams_without_country(final).to_csv(
            out["reports"] / "teams_without_country.csv", index=False, encoding="utf-8"
        )
    else:
        LOGGER.warning("mapping_type column missing from medals_stacked; teams_without_country.csv skipped (needs R4)")
    try:
        egypt_case_study(final).to_csv(out["final"] / "egypt_case_study.csv", index=False, encoding="utf-8")
    except KeyError as error:
        LOGGER.warning("Egypt case study skipped: %s", error)

    unmatched = unmatched_country_info(final)
    interim = PROJECT_ROOT / str(get("paths", "interim"))
    if sample_n is not None:
        interim = interim / "sample"
    save_merge_log(interim / "merge_log.json")
    write_integration_report(MERGE_LOG, unmatched, out["reports"] / "integration_report.md")
    write_figure_3(MERGE_LOG, out["figures"] / "figure_3_merge_counts.png")
    LOGGER.info("Integration complete: %d rows written to %s", len(final), out["final"] / "medals_by_games_team.csv")
