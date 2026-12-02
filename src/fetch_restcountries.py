"""REST Countries ingestion, flattening and the cioc/cca3 crosswalk (R2, T2.2, T2.3, T2.5)."""

import json
from pathlib import Path
from typing import Any

import pandas as pd

from .config import PROJECT_ROOT, get
from .http_utils import get_json
from .logging_setup import get_logger


LOGGER = get_logger("fetch_restcountries")

CONTRACT_COLUMNS = ["cca3", "cca2", "cioc", "name_common", "name_official", "region", "subregion"]
CROSSWALK_COLUMNS = ["cioc", "cca3", "cca2", "name_common", "name_official", "status", "notes"]

RAW_PATH = PROJECT_ROOT / "data" / "raw" / "restcountries_all.json"
INTERIM = PROJECT_ROOT / "data" / "interim"


class MissingRawDataError(FileNotFoundError):
    """Raised when offline mode needs a saved REST Countries response that does not exist."""


def countries_url() -> tuple[str, dict[str, str]]:
    """Build the v3.1 ``/all`` URL; ``fields`` is mandatory there (max 10 fields)."""
    fields = [str(field) for field in get("api", "fields")]
    if not 1 <= len(fields) <= 10:
        raise ValueError("REST Countries /all accepts between 1 and 10 fields")
    return str(get("api", "base_url")).rstrip("/") + "/all", {"fields": ",".join(fields)}


def output_path(sample_n: int | None = None, name: str = "countries_api") -> Path:
    """Production file, or a separate ``*_sample`` file so sample runs never replace it."""
    suffix = "" if sample_n is None else "_sample"
    return INTERIM / f"{name}{suffix}.csv"


def _clean_code(value: Any) -> Any:
    if value is None:
        return pd.NA
    text = str(value).strip()
    return text if text else pd.NA


def flatten_countries(payload: list[dict[str, Any]]) -> pd.DataFrame:
    """Flatten the nested ``name`` object into the contract columns; missing values stay missing."""
    if not isinstance(payload, list):
        raise ValueError(f"Expected a JSON list of countries, got {type(payload).__name__}")
    rows = []
    for item in payload:
        name = item.get("name") or {}
        rows.append({
            "cca3": _clean_code(item.get("cca3")),
            "cca2": _clean_code(item.get("cca2")),
            "cioc": _clean_code(item.get("cioc")),
            "name_common": _clean_code(name.get("common")),
            "name_official": _clean_code(name.get("official")),
            "region": _clean_code(item.get("region")),
            "subregion": _clean_code(item.get("subregion")),
        })
    frame = pd.DataFrame(rows, columns=CONTRACT_COLUMNS)
    verify_cca3_unique(frame)
    return frame.sort_values("cca3").reset_index(drop=True)


def verify_cca3_unique(frame: pd.DataFrame) -> None:
    """cca3 must be present and unique; anything else is a hard failure."""
    if frame["cca3"].isna().any():
        raise ValueError(f"{int(frame['cca3'].isna().sum())} countries have no cca3 code")
    duplicated = sorted(frame.loc[frame["cca3"].duplicated(keep=False), "cca3"].unique())
    if duplicated:
        raise ValueError(f"cca3 is not unique; duplicated codes: {duplicated}")


def build_crosswalk(countries: pd.DataFrame) -> pd.DataFrame:
    """cioc <-> cca3 <-> names reference table with an explicit status per row.

    status: ``ok`` | ``missing_cioc`` (no IOC code in the API; never guessed from cca3)
    | ``duplicate_cioc`` (the same cioc appears on several cca3 rows; ambiguous).
    """
    table = countries[["cioc", "cca3", "cca2", "name_common", "name_official"]].copy()
    table["status"] = "ok"
    table["notes"] = ""
    missing = table["cioc"].isna()
    table.loc[missing, "status"] = "missing_cioc"
    table.loc[missing, "notes"] = "REST Countries has no cioc for this country; not inferred"
    duplicated = table["cioc"].notna() & table["cioc"].duplicated(keep=False)
    table.loc[duplicated, "status"] = "duplicate_cioc"
    table.loc[duplicated, "notes"] = "cioc shared by several cca3 codes; needs manual decision by R4"
    return table[CROSSWALK_COLUMNS].sort_values(["status", "cioc", "cca3"], na_position="last").reset_index(drop=True)


def unresolved_codes(codes: pd.Series, countries: pd.DataFrame, code_system: str = "cca3") -> list[str]:
    """Distinct non-missing codes that the REST Countries table cannot resolve (no guessing)."""
    known = set(countries[code_system].dropna())
    return sorted({str(code) for code in codes.dropna() if str(code) not in known})


def write_crosswalk_report(crosswalk: pd.DataFrame, path: Path | None = None) -> Path:
    """Write a short markdown summary of missing/duplicated codes next to the other reports."""
    path = path or PROJECT_ROOT / "reports" / "country_crosswalk_report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = crosswalk["status"].value_counts().to_dict()
    lines = ["# Country Crosswalk Report", "",
             f"Rows: {len(crosswalk)}; " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())), ""]
    for status, title in [("missing_cioc", "Countries without cioc"), ("duplicate_cioc", "Duplicated cioc")]:
        part = crosswalk.loc[crosswalk["status"] == status]
        lines += [f"## {title} ({len(part)})", ""]
        lines += [f"- {row.cca3} ({row.name_common})" for row in part.itertuples()] or ["- none"]
        lines.append("")
    lines += ["Historical IOC codes (e.g. URS, GDR, EUN) are not in the API; R4 maps those in `team_mapping.csv`.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def fetch_restcountries(offline: bool = False, download: bool = False,
                        sample_n: int | None = None, **_: Any) -> pd.DataFrame:
    """Fetch (or reuse) the raw response, write ``countries_api.csv`` and the crosswalk.

    The full response is always stored raw. ``sample_n`` only limits the interim output, which then
    goes to ``countries_api_sample.csv`` so the production file is never replaced.
    """
    if download or (not offline and not RAW_PATH.exists()):
        url, params = countries_url()
        payload = get_json(url, params=params, raw_path=RAW_PATH,
                           notes="Original REST Countries v3.1 /all response")
    elif RAW_PATH.exists():
        LOGGER.info("Using saved raw REST Countries response %s", RAW_PATH)
        payload = json.loads(RAW_PATH.read_text(encoding="utf-8"))
    else:
        raise MissingRawDataError(
            f"Offline mode has no saved REST Countries response: {RAW_PATH}. Run with --download first."
        )
    countries = flatten_countries(payload)
    LOGGER.info("Flattened %d countries; %d without cioc", len(countries), int(countries["cioc"].isna().sum()))
    crosswalk = build_crosswalk(countries)
    if sample_n is not None:
        countries = countries.iloc[:sample_n].copy()
        crosswalk = build_crosswalk(countries)
    INTERIM.mkdir(parents=True, exist_ok=True)
    countries.to_csv(output_path(sample_n), index=False, encoding="utf-8")
    crosswalk.to_csv(output_path(sample_n, "country_crosswalk"), index=False, encoding="utf-8")
    if sample_n is None:
        write_crosswalk_report(crosswalk)
    unresolved = crosswalk.loc[crosswalk["status"] != "ok"]
    LOGGER.info("Wrote %s (%d rows); crosswalk has %d unresolved rows",
                output_path(sample_n), len(countries), len(unresolved))
    return countries

