"""Team mapping placeholder for R4."""

from pathlib import Path
import pandas as pd
from .config import PROJECT_ROOT, get
from .cleaning_utils import log_step, reject_rows
from .logging_setup import get_logger

LOGGER = get_logger("team_mapping")


def _path(section: str, default: str) -> Path:
    value = Path(str(get("paths", section, default)))
    return value if value.is_absolute() else PROJECT_ROOT / value


def build_team_inventory() -> pd.DataFrame:
    interim = _path("interim", "data/interim")
    parsed = interim / "medals_parsed"
    files = sorted(parsed.glob("games_*.csv"))
    if not files:
        raise FileNotFoundError(f"No games_*.csv files found in {parsed}")
    frames = []
    required = {"games_year", "noc_code", "team_text_clean"}
    for file in files:
        frame = pd.read_csv(file)
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"{file.name} missing columns: {sorted(missing)}")
        frames.append(frame[["games_year", "noc_code", "team_text_clean"]].copy())
    all_teams = pd.concat(frames, ignore_index=True)
    before = len(all_teams)
    all_teams["noc_code"] = all_teams["noc_code"].astype("string").str.strip().str.upper()
    all_teams["team_text_clean"] = all_teams["team_text_clean"].astype("string").str.strip()
    invalid = (all_teams["noc_code"].isna() | all_teams["noc_code"].eq("") |
               all_teams["team_text_clean"].isna() | all_teams["team_text_clean"].eq(""))
    if invalid.any():
        reject_rows(all_teams.loc[invalid], "Missing NOC code or cleaned team name", "team_inventory")
        log_step("Team inventory", "noc_code/team_text_clean", "Reject rows without a usable team identity",
                 int(invalid.sum()), before, before-int(invalid.sum()))
    valid = all_teams.loc[~invalid].copy()
    inventory = (valid.groupby(["noc_code", "team_text_clean"], as_index=False)
                 .agg(games_count=("games_year", "nunique"),
                      games_years=("games_year", lambda s: ", ".join(map(str, sorted(pd.to_numeric(s, errors="coerce").dropna().astype(int).unique()))))))
    inventory = inventory.sort_values(["noc_code", "team_text_clean"]).reset_index(drop=True)
    inventory.to_csv(interim / "team_inventory.csv", index=False, encoding="utf-8")
    return inventory


def build_team_mapping() -> pd.DataFrame:
    interim = _path("interim", "data/interim")
    inventory = build_team_inventory()
    crosswalk_path = interim / "country_crosswalk.csv"
    if not crosswalk_path.exists():
        raise FileNotFoundError(crosswalk_path)
    crosswalk = pd.read_csv(crosswalk_path, dtype="string")
    needed = {"cioc", "cca3"}
    if not needed.issubset(crosswalk.columns):
        raise ValueError(f"country_crosswalk.csv must contain {sorted(needed)}")
    for col in ["cioc", "cca3"]:
        crosswalk[col] = crosswalk[col].str.strip().str.upper()
    if crosswalk["cioc"].dropna().duplicated().any():
        raise ValueError("Duplicate CIOC codes in country_crosswalk.csv")
    name_col = "country_name" if "country_name" in crosswalk.columns else None
    cols = ["cioc", "cca3"] + ([name_col] if name_col else [])
    mapped = inventory.merge(crosswalk[cols], left_on="noc_code", right_on="cioc", how="left", validate="many_to_one")
    mapped["country_code"] = mapped["cca3"]
    mapped["mapping_type"] = "same"
    mapped["note"] = "Direct NOC-to-CIOC match in country_crosswalk.csv"
    no_match = mapped["cca3"].isna()
    mapped.loc[no_match, ["country_code"]] = pd.NA
    mapped.loc[no_match, "mapping_type"] = "no_current_country"
    mapped.loc[no_match, "note"] = "No direct CIOC match; historical/team case reviewed explicitly"

  
    decisions = {
        "CEY": ("LKA", "renamed", "Ceylon; historical name for Sri Lanka"),
        "RCF": ("TWN", "renamed", "Formosa; historical NOC label mapped to Taiwan per project decision"),
        "TWN": ("TWN", "same", "Taiwan; project country-code convention"),
        "EUA": ("DEU", "successor", "United Team of Germany; reunified Germany"),
        "FRG": ("DEU", "successor", "West Germany; reunified Germany"),
        "GDR": ("DEU", "successor", "East Germany; reunified Germany"),
    }
    for code, (country, kind, note) in decisions.items():
        mask = mapped["noc_code"].eq(code)
        mapped.loc[mask, ["country_code", "mapping_type", "note"]] = [country, kind, note]
    
    no_country = {
        "AHO": "Netherlands Antilles; historical team, no single current-country assignment",
        "AIN": "Individual Neutral Athletes; Olympic designation, not a country",
        "ANZ": "Australasia; combined historical team",
        "BOH": "Bohemia; historical territory without a single current-country assignment under this project rule",
        "BWI": "British West Indies; historical team representing multiple countries",
        "EOR": "Refugee Olympic Team; not a country",
        "EUN": "Unified Team; multi-country Olympic team",
        "IOA": "Independent Olympic Athletes; not a country",
        "IOP": "Independent Olympic Participants; not a country",
        "RAU": "United Arab Republic; historical union of Egypt and Syria, not assigned to one current country",
        "ROC": "Russian Olympic Committee; Olympic designation, not a country",
        "RU1": "Russian Empire; historical state without a single current-country assignment",
        "SCG": "Serbia and Montenegro; predecessor state that split into Serbia and Montenegro",
        "TCH": "Czechoslovakia; predecessor state with multiple successor countries",
        "URS": "Soviet Union; predecessor state with multiple successor countries",
        "YUG": "Yugoslavia/FR Yugoslavia; predecessor state with multiple successor countries",
        "ZZX": "Mixed team; not a single country",
    }
    for code, note in no_country.items():
        mask = mapped["noc_code"].eq(code)
        mapped.loc[mask, ["country_code", "mapping_type", "note"]] = [pd.NA, "no_current_country", note]
    result = mapped.rename(columns={"team_text_clean": "team_original"})[[
        "team_original", "noc_code", "games_years", "country_code", "mapping_type", "note"
    ]].copy()
    if result.duplicated(["team_original", "noc_code"]).any():
        raise ValueError("Duplicate team identity rows in team_mapping.csv")
    result.to_csv(interim / "team_mapping.csv", index=False, encoding="utf-8")
    
    fuzzy_path = interim / "fuzzy_review.csv"
    if not fuzzy_path.exists():
        pd.DataFrame(columns=["team", "candidate", "score", "decision", "reviewer"]).to_csv(fuzzy_path, index=False)
    LOGGER.info("Built team inventory (%d rows) and mapping (%d rows)", len(inventory), len(result))
    return result


def main() -> None:
    result = build_team_mapping()
    print(f"Team mapping written: {len(result)} teams")
    print(result["mapping_type"].value_counts(dropna=False).to_string())


if __name__ == "__main__":
    main()

