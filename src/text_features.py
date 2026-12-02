"""Text feature engineering for Olympic team names (Role 3 — Scraping & Text Lead).

This module provides reusable, composable text-processing functions that:
  - Normalise Unicode and whitespace in raw team-name strings.
  - Strip purely presentational markers (footnote references, superscripts, host stars).
  - Detect structural text features that the Cleaning Lead can use for auditing.
  - Preserve the original source string in `team_original`; never overwrite it.

Historical team names (Soviet Union, Unified Team, ROC, East/West Germany …) are flagged
as *candidates* for downstream mapping but are never renamed here — that is Role 4's job.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Sequence

import pandas as pd


# ---------------------------------------------------------------------------
# Known historical / non-current team identifiers
# ---------------------------------------------------------------------------

HISTORICAL_TEAM_PATTERNS: list[str] = [
    r"soviet union",
    r"unified team",
    r"\broc\b",           # Russian Olympic Committee (2020) or Republic of China (1932–80)
    r"east germany",
    r"west germany",
    r"united arab republic",
    r"yugoslavia",
    r"czechoslovakia",
    r"bohemia",
    r"australasia",
    r"british west indies",
    r"independent olympic",
    r"individual neutral",
    r"refugee olympic",
    r"mixed team",
    r"\bant\b",           # Netherlands Antilles
    r"saar",
    r"malaya",
    r"north borneo",
]

_HISTORICAL_RE = re.compile(
    "|".join(HISTORICAL_TEAM_PATTERNS),
    re.IGNORECASE,
)

# ---------------------------------------------------------------------------
# Individual cleaning patterns
# ---------------------------------------------------------------------------

# Footnote markers in brackets, e.g. [a], [1], [note 2]
_FOOTNOTE_BRACKET_RE = re.compile(r"\[\s*[a-z0-9][a-z0-9\s]*\s*\]", re.IGNORECASE)

# Superscript numeric references that survived HTML parsing, e.g. text¹ or text[1]
_SUPERSCRIPT_REF_RE = re.compile(r"\[\d+\]")

# Unicode superscript digits / letters (U+00B2 ² U+00B3 ³ U+00B9 ¹ U+2070-U+209F)
_UNICODE_SUPERSCRIPT_RE = re.compile(
    r"[\u00aa\u00b2\u00b3\u00b9\u02b0-\u02ff\u2070-\u209f]+"
)

# Parenthetical notes such as (AUS) or (host nation) or (EGY)
_PARENTHETICAL_RE = re.compile(r"\([^)]*\)")

# Host-nation markers: trailing or leading * or ✱ or similar
_HOST_STAR_RE = re.compile(r"[*✱†‡§¶]")

# Non-breaking space and other invisible separators
_NBSP_RE = re.compile(r"[\u00a0\u200b\u200c\u200d\ufeff]+")

# Runs of whitespace
_WHITESPACE_RE = re.compile(r"\s{2,}")


# ---------------------------------------------------------------------------
# Detection helpers (return bool — do not modify text)
# ---------------------------------------------------------------------------

def has_footnote_marker(text: str) -> bool:
    """Return True if *text* contains a bracket footnote or superscript reference."""
    return bool(
        _FOOTNOTE_BRACKET_RE.search(text)
        or _SUPERSCRIPT_REF_RE.search(text)
        or _UNICODE_SUPERSCRIPT_RE.search(text)
    )


def has_parenthetical_note(text: str) -> bool:
    """Return True if *text* contains any parenthetical group, e.g. (USA) or (host)."""
    return bool(_PARENTHETICAL_RE.search(text))


def has_special_marker(text: str) -> bool:
    """Return True if *text* contains a host-nation star or similar decorative marker."""
    return bool(_HOST_STAR_RE.search(text))


def is_historical_candidate(text: str) -> bool:
    """Return True if *text* matches a known historical team-name pattern.

    This is a heuristic flag only.  The Cleaning Lead (Role 4) performs the
    authoritative mapping from historical names to modern country codes.
    """
    return bool(_HISTORICAL_RE.search(text))


# ---------------------------------------------------------------------------
# Individual normalisation helpers
# ---------------------------------------------------------------------------

def _normalise_unicode(text: str) -> str:
    """Apply NFC normalisation so combining characters are pre-composed."""
    return unicodedata.normalize("NFC", text)


def _replace_nbsp(text: str) -> str:
    """Replace non-breaking and invisible spaces with ordinary spaces."""
    return _NBSP_RE.sub(" ", text)


def _strip_footnote_markers(text: str) -> str:
    """Remove bracket footnotes [a], [1], [note x] and Unicode superscripts."""
    text = _FOOTNOTE_BRACKET_RE.sub("", text)
    text = _SUPERSCRIPT_REF_RE.sub("", text)
    text = _UNICODE_SUPERSCRIPT_RE.sub("", text)
    return text


def _strip_parentheticals(text: str) -> str:
    """Remove parenthetical groups (useful for stripping NOC codes like (USA))."""
    return _PARENTHETICAL_RE.sub("", text)


def _strip_host_markers(text: str) -> str:
    """Remove host-nation stars and dagger-style markers (*, †, ‡ …)."""
    return _HOST_STAR_RE.sub("", text)


def _collapse_whitespace(text: str) -> str:
    """Collapse multiple spaces and strip leading/trailing whitespace."""
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Full normalisation pipeline
# ---------------------------------------------------------------------------

def normalize_team_name(raw: str) -> str:
    """Return a clean, normalised team name suitable for fuzzy matching.

    Pipeline (in order):
      1. NFC Unicode normalisation.
      2. Replace non-breaking and invisible spaces.
      3. Remove footnote bracket markers [a] [1] etc.
      4. Remove Unicode superscript characters.
      5. Remove parenthetical groups (NOC codes, notes).
      6. Remove host-nation markers (* † …).
      7. Collapse repeated whitespace and strip.

    The caller is responsible for saving the *original* string before calling
    this function; ``normalize_team_name`` must never be called in-place on
    the ``team_original`` column.
    """
    if not isinstance(raw, str):
        return str(raw) if raw is not None else ""
    text = _normalise_unicode(raw)
    text = _replace_nbsp(text)
    text = _strip_footnote_markers(text)
    text = _strip_parentheticals(text)
    text = _strip_host_markers(text)
    text = _collapse_whitespace(text)
    return text


# ---------------------------------------------------------------------------
# DataFrame-level feature engineering
# ---------------------------------------------------------------------------

FEATURE_COLUMNS = [
    "team_normalized",
    "team_has_footnote",
    "team_has_parenthetical_note",
    "team_is_historical_candidate",
    "team_contains_special_marker",
]


def add_text_features(df: pd.DataFrame, source_col: str = "team_original") -> pd.DataFrame:
    """Add text-feature columns to *df* and return a copy.

    The source column ``source_col`` (default: ``team_original``) is **never
    modified**.  Five new columns are appended:

    team_normalized
        Clean team name ready for downstream matching / display.
    team_has_footnote
        True when the original contains bracket or superscript footnote markers.
    team_has_parenthetical_note
        True when the original contains a parenthetical group.
    team_is_historical_candidate
        True when the name matches a known historical Olympic team pattern.
    team_contains_special_marker
        True when the original contains a host-star or similar decoration.

    Parameters
    ----------
    df:
        Input DataFrame — must contain ``source_col``.
    source_col:
        Column holding the raw, unmodified team name string.
    """
    if source_col not in df.columns:
        raise KeyError(f"add_text_features: source column '{source_col}' not in DataFrame")

    result = df.copy()
    raw: pd.Series = result[source_col].fillna("").astype(str)

    result["team_normalized"] = raw.map(normalize_team_name)
    result["team_has_footnote"] = raw.map(has_footnote_marker)
    result["team_has_parenthetical_note"] = raw.map(has_parenthetical_note)
    result["team_is_historical_candidate"] = raw.map(is_historical_candidate)
    result["team_contains_special_marker"] = raw.map(has_special_marker)

    return result


# ---------------------------------------------------------------------------
# Convenience: apply features to a CSV file in-place (used in notebook)
# ---------------------------------------------------------------------------

def enrich_csv(input_path: str, output_path: str, source_col: str = "team_original") -> pd.DataFrame:
    """Read *input_path*, add text features, write to *output_path*, return result."""
    df = pd.read_csv(input_path, encoding="utf-8")
    enriched = add_text_features(df, source_col=source_col)
    enriched.to_csv(output_path, index=False, encoding="utf-8")
    return enriched
