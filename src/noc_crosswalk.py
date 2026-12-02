"""Exact team-name and Games-year lookup for published IOC NOC codes."""

from __future__ import annotations

from functools import lru_cache

import pandas as pd

from .config import PROJECT_ROOT, get
from .logging_setup import get_logger
from .text_features import normalize_team_name

LOGGER = get_logger("noc_crosswalk")
REQUIRED_COLUMNS = {
    "team_name",
    "noc_code",
    "year_start",
    "year_end",
    "priority",
    "source_url",
}
REQUIRED_NON_NULL = {"team_name", "noc_code", "priority", "source_url"}


@lru_cache(maxsize=1)
def _load_crosswalk() -> pd.DataFrame:
    """Load and validate the source-backed crosswalk snapshot."""
    path = PROJECT_ROOT / str(get("paths", "reference")) / "noc_code_crosswalk.csv"
    if not path.is_file():
        raise FileNotFoundError(f"Required IOC NOC crosswalk is missing: {path}")

    frame = pd.read_csv(path, encoding="utf-8")
    missing_columns = REQUIRED_COLUMNS.difference(frame.columns)
    if missing_columns:
        raise ValueError(
            f"IOC NOC crosswalk is missing columns: {sorted(missing_columns)}"
        )
    if frame[list(REQUIRED_NON_NULL)].isna().any().any():
        raise ValueError("IOC NOC crosswalk contains missing required values")
    if not frame["noc_code"].astype(str).str.fullmatch(r"[A-Z0-9]{3}").all():
        raise ValueError("IOC NOC crosswalk contains a code that is not 3 uppercase characters")

    frame["year_start"] = pd.to_numeric(frame["year_start"], errors="coerce")
    frame["year_end"] = pd.to_numeric(frame["year_end"], errors="coerce")
    frame["priority"] = pd.to_numeric(frame["priority"], errors="raise")
    frame["_team_key"] = frame["team_name"].map(normalize_team_name).str.casefold()
    return frame


def lookup_noc_code(team_name: str, games_year: int) -> str | None:
    """Return a code only for an exact, year-valid crosswalk name.

    Explicit codes in the scraped cell are handled separately and take
    precedence. Conflicting best-priority crosswalk matches are logged and
    left unresolved instead of guessed.
    """
    if not isinstance(team_name, str) or not team_name.strip():
        return None

    key = normalize_team_name(team_name).casefold()
    frame = _load_crosswalk()
    matches = frame.loc[frame["_team_key"].eq(key)].copy()
    if matches.empty:
        return None

    in_year_range = (
        (matches["year_start"].isna() | matches["year_start"].le(games_year))
        & (matches["year_end"].isna() | matches["year_end"].ge(games_year))
    )
    matches = matches.loc[in_year_range]
    if matches.empty:
        return None

    best_priority = matches["priority"].max()
    codes = sorted(matches.loc[matches["priority"].eq(best_priority), "noc_code"].unique())
    if len(codes) != 1:
        LOGGER.warning(
            "Unresolved NOC crosswalk ambiguity for team=%r games_year=%d: %s",
            team_name, games_year, codes,
        )
        return None
    return str(codes[0])
