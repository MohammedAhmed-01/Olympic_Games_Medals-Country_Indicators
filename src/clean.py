"""Cleaning pipeline placeholder for R4."""

from __future__ import annotations
from pathlib import Path
from typing import Any
import pandas as pd
from .cleaning_utils import (
    log_step, missing_share, normalize_text, reject_rows, reset_changelog,
    reset_rejected, validate_required_columns,
)
from .config import PROJECT_ROOT, get
from .logging_setup import get_logger
from .team_mapping import apply_team_mapping, load_parsed_medals, team_mapping_stage

LOGGER = get_logger("clean")
PARSED_COLUMNS = [
    "games_year", "rank_raw", "team_raw", "team_text_clean", "noc_code",
    "gold", "silver", "bronze", "total_raw", "host_flag", "source_layout",
]
CLEAN_COLUMNS = [
    "games_year", "team_original", "team_clean", "country_code", "mapping_type",
    "rank_raw", "gold", "silver", "bronze", "total_raw", "host_flag",
]
WB_SOURCES = {
    "wb_population": "wb_population_raw.csv",
    "wb_gdp": "wb_gdp_raw.csv",
}
WB_ID_COLUMNS = ["Country Name", "Country Code", "Indicator Name", "Indicator Code"]
MEDALS_SOURCE = "medals_clean"


class CleaningError(RuntimeError):
   
def _p(*parts: str) -> Path:
    return PROJECT_ROOT.joinpath(*parts)


def load_wb_metadata(path: Path | None = None) -> pd.DataFrame:
    target = Path(path) if path else _p(str(get("paths", "interim")), "wb_country_metadata.csv")
    return pd.read_csv(target, encoding="utf-8-sig")


def aggregate_codes(metadata: pd.DataFrame, wb_codes: list[str], api_codes: set[str]) -> set[str]:
  
    empty_region = set(metadata.loc[metadata["Region"].isna(), "Country Code"])
    reviewed = set(get("cleaning", "reviewed_aggregate_codes"))
    found = (empty_region | reviewed) & set(wb_codes)
    return {code for code in found if code not in api_codes}


def clean_worldbank(raw: pd.DataFrame, source: str, aggregates: set[str],
                    overrides: dict[str, str], rejected_dir: Path | None = None
                    ) -> pd.DataFrame:
  
    validate_required_columns(raw, WB_ID_COLUMNS)
    df = raw.copy()
    year_cols = [c for c in df.columns if c not in WB_ID_COLUMNS]
    df["Country Code"] = df["Country Code"].map(normalize_text).astype("object").str.upper()
    n_raw = len(df)

    if df["Country Code"].isna().any():
        bad = df[df["Country Code"].isna()]
        reject_rows(bad, "missing_country_code", source, rejected_dir)
        df = df.drop(bad.index)
        log_step(source, "Country Code", "MV-5 missing country code rejected", len(bad), n_raw, len(df))

    is_agg = df["Country Code"].isin(aggregates)
    before = len(df)
    reject_rows(df[is_agg], "aggregate", source, rejected_dir)
    df = df[~is_agg].copy()
    log_step(source, "Country Code", "MV-5 regional aggregates removed (reason: aggregate)",
             int(is_agg.sum()), before, len(df))

    if df["Country Code"].duplicated().any():
        raise CleaningError(f"{source}: duplicated country codes after cleaning")

    renamed = df["Country Code"].isin(overrides)
    if renamed.any():
        df["Country Code"] = df["Country Code"].replace(overrides)
        log_step(source, "Country Code", "standardise to ISO alpha-3 used by REST Countries "
                 + ";".join(f"{k}->{v}" for k, v in overrides.items()),
                 int(renamed.sum()), "WB code", "API cca3")

    for col in year_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    values = df[year_cols]
    non_positive = values.le(0)
    if non_positive.any().any():
        count = int(non_positive.sum().sum())
        df[year_cols] = values.mask(non_positive)
        log_step(source, "year columns", "MV-4 non-positive value set to NaN", count, count, 0)
    else:
        log_step(source, "year columns", "MV-4 non-positive value set to NaN", 0, 0, 0)

    nan_cells = int(df[year_cols].isna().sum().sum())
    log_step(source, "year columns", "MV-3 missing values kept as NaN (no filling)",
             0, nan_cells, nan_cells)
    return df.reset_index(drop=True)



def _to_count(series: pd.Series) -> tuple[pd.Series, pd.Series, pd.Series]:
    text = series.map(normalize_text).astype("object")
    numeric = pd.to_numeric(text, errors="coerce")
    not_numeric = numeric.isna()
    invalid_number = (~not_numeric) & ((numeric < 0) | (numeric % 1 != 0))
    return numeric, not_numeric, invalid_number


def clean_medals(parsed: pd.DataFrame, mapping: pd.DataFrame, games_label: str = "all",
                 rejected_dir: Path | None = None) -> pd.DataFrame:
    validate_required_columns(parsed, PARSED_COLUMNS)
    df = parsed.copy().astype("object")
    n_raw = len(df)
    rejected_total = 0
    step = f"medals {games_label}"
    medal_cols = list(get("cleaning", "medal_columns"))

   
    df["team_original"] = df["team_raw"]
    df["team_clean"] = df["team_text_clean"].map(normalize_text).astype("object")
    df["noc_code"] = df["noc_code"].map(normalize_text).astype("object").str.upper()
    df["games_year"] = pd.to_numeric(df["games_year"], errors="coerce")

    def _drop(mask: pd.Series, reason: str, rule: str, column: str) -> None:
        nonlocal df, rejected_total
        before = len(df)
        if mask.any():
            rejected_total += reject_rows(
                df[mask].drop(columns=["team_original", "team_clean"]), reason,
                MEDALS_SOURCE, rejected_dir)
            df = df[~mask]
        log_step(step, column, rule, int(mask.sum()), before, len(df))

    _drop(df["games_year"].isna(), "invalid_games_year", "reject non-numeric games_year", "games_year")
    _drop(df["team_clean"].isna(), "missing_team_name", "reject empty team name", "team_text_clean")
    _drop(df["noc_code"].isna(), "missing_noc_code", "reject team without NOC code", "noc_code")

    for col in medal_cols:
        numeric, not_numeric, invalid_number = _to_count(df[col])
        df[col] = numeric
        _drop(not_numeric, f"non_numeric_{col}_count", f"MV-1 missing or non-numeric {col} rejected", col)
        _drop(invalid_number, f"negative_or_fractional_{col}_count",
              f"MV-1 negative or fractional {col} rejected", col)
        df[col] = df[col].astype("Int64") if not df.empty else df[col]

    df["games_year"] = df["games_year"].astype(int)

    key = ["games_year", "noc_code", "team_clean"]
    medal_key = key + medal_cols
    exact_dup = df.duplicated(medal_key, keep="first")
    _drop(exact_dup, "exact_duplicate", "drop repeated identical (Games, team) row", "games_year+team")
    conflicting = df.duplicated(key, keep=False)
    _drop(conflicting, "conflicting_duplicate",
          "reject every row of a (Games, team) with different counts", "games_year+team")

    df = apply_team_mapping(df, mapping, noc_col="noc_code", team_col="team_clean")
    teams_without_country = int((df["mapping_type"] == "no_current_country").sum())
    log_step(step, "country_code", "MV-6 no_current_country rows kept with empty country_code",
             teams_without_country, len(df), len(df))

    df["host_flag"] = df["host_flag"].astype(str).str.strip().str.lower().map(
        {"true": True, "false": False}).astype("boolean")
    out = df[CLEAN_COLUMNS].sort_values(["games_year", "team_clean"], kind="stable").reset_index(drop=True)
    if len(out) + rejected_total != n_raw:
        raise CleaningError(
            f"{step}: raw {n_raw} != final {len(out)} + rejected {rejected_total}")
    return out


def check_reconciliation(source: str, raw: int, final: int, rejected: int) -> dict[str, Any]:
  
    difference = raw - final - rejected
    if difference != 0:
        raise CleaningError(
            f"Row-count reconciliation failed for {source}: raw {raw} != final {final} "
            f"+ rejected {rejected} (difference {difference})")
    LOGGER.info("reconciled %s: raw=%d final=%d rejected=%d", source, raw, final, rejected)
    return {"source": source, "raw": raw, "final": final, "rejected": rejected, "difference": 0}


def _rejected_count(source: str, rejected_dir: Path | None = None) -> int:
    from .cleaning_utils import rejected_path
    path = rejected_path(source, rejected_dir)
    return len(pd.read_csv(path)) if path.exists() else 0


def clean_stage(offline: bool = True, download: bool = False, sample_n: int | None = None,
                **_: Any) -> dict[str, Any]:
    interim = _p(str(get("paths", "interim")))
    rejected_dir = _p(str(get("paths", "rejected")))
    reset_changelog()
    for source in [*WB_SOURCES, MEDALS_SOURCE]:
        reset_rejected(source, rejected_dir)

    summary: dict[str, Any] = {"reconciliation": []}
    before_after: dict[str, tuple[pd.DataFrame, pd.DataFrame]] = {}

  
    metadata = load_wb_metadata()
    api_codes = set(pd.read_csv(interim / "country_crosswalk.csv", encoding="utf-8-sig")["cca3"])
    overrides = dict(get("cleaning", "wb_code_overrides"))
    for source, raw_name in WB_SOURCES.items():
        raw = pd.read_csv(interim / raw_name)
        aggregates = aggregate_codes(metadata, raw["Country Code"].tolist(), api_codes)
        clean = clean_worldbank(raw, source, aggregates, overrides, rejected_dir)
        out_path = interim / raw_name.replace("_raw.csv", "_clean_wide.csv")
        clean.to_csv(out_path, index=False, encoding="utf-8")
        summary["reconciliation"].append(check_reconciliation(
            source, len(raw), len(clean), _rejected_count(source, rejected_dir)))
        before_after[source] = (raw, clean)

 
    parsed = load_parsed_medals()
    if sample_n:
        parsed = parsed.groupby("games_year", sort=True).head(sample_n).reset_index(drop=True)
    mapping = team_mapping_stage(parsed)
    out_dir = interim / "medals_clean"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("games_*.csv"):
        old.unlink()
    cleaned_all = clean_medals(parsed, mapping, games_label="all Games", rejected_dir=rejected_dir)
    final_rows = 0
    for year, part in cleaned_all.groupby("games_year", sort=True):
        part.to_csv(out_dir / f"games_{year}.csv", index=False, encoding="utf-8")
        final_rows += len(part)
    summary["reconciliation"].append(check_reconciliation(
        MEDALS_SOURCE, len(parsed), final_rows, _rejected_count(MEDALS_SOURCE, rejected_dir)))

  
    from .cleaning_figures import make_figures
    summary["figures"] = make_figures(before_after)

    pd.DataFrame(summary["reconciliation"]).to_csv(
        _p(str(get("paths", "reports")), "cleaning_reconciliation.csv"), index=False, encoding="utf-8")
    LOGGER.info("clean stage finished: %s", summary["reconciliation"])
    return summary

