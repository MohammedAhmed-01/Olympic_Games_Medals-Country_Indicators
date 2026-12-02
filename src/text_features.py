"""Text feature engineering for Olympic team names (Role 3 — Scraping & Text Lead).

Public functions required by the plan (T3.4):
    strip_footnotes, strip_host_marker, extract_noc_code, normalize_team_name

The original scraped text always stays in ``team_raw`` / ``team_original``; these
functions only produce cleaned copies. Historical team names are flagged as
candidates but never renamed or mapped here — that is Role 4's job.
"""

from __future__ import annotations

import re
import unicodedata

import pandas as pd


# ---------------------------------------------------------------------------
# Known historical / non-current team identifiers (flag only, never rename)
# ---------------------------------------------------------------------------

HISTORICAL_TEAM_PATTERNS: list[str] = [
    r"soviet union",
    r"unified team",
    r"\broc\b",
    r"east germany",
    r"west germany",
    r"united team of germany",
    r"united arab republic",
    r"yugoslavia",
    r"serbia and montenegro",
    r"czechoslovakia",
    r"russian empire",
    r"olympic athletes from russia",
    r"bohemia",
    r"australasia",
    r"british west indies",
    r"independent olympic",
    r"individual neutral",
    r"refugee olympic",
    r"mixed team",
    r"\bant\b",
    r"saar",
    r"malaya",
    r"north borneo",
]

_HISTORICAL_RE = re.compile("|".join(HISTORICAL_TEAM_PATTERNS), re.IGNORECASE)

# ---------------------------------------------------------------------------
# Regex patterns
# ---------------------------------------------------------------------------

_FOOTNOTE_BRACKET_RE = re.compile(r"\[\s*[a-z0-9][a-z0-9\s]*\s*\]", re.IGNORECASE)   # [a] [1] [note 2]
_SUPERSCRIPT_REF_RE = re.compile(r"\[\d+\]")                                         # [12]
_UNICODE_SUPERSCRIPT_RE = re.compile(r"[\u00aa\u00b2\u00b3\u00b9\u02b0-\u02ff\u2070-\u209f]+")
_PARENTHETICAL_RE = re.compile(r"\([^)]*\)")                                         # (USA) (host)
_HOST_STAR_RE = re.compile(r"[*✱†‡§¶]")                                              # host markers
_NBSP_RE = re.compile(r"[\u00a0\u200b\u200c\u200d\ufeff]+")
_WHITESPACE_RE = re.compile(r"\s{2,}")
# Exactly three UPPERCASE letters inside parentheses: (USA) (URS) (EUN) (ROC); not (host) or (AUS 1)
_NOC_CODE_RE = re.compile(r"\(\s*([A-Z]{3})\s*\)")


# ---------------------------------------------------------------------------
# Detection helpers (return bool / value, never modify the text)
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
    """Return True if *text* contains a host-nation star or similar marker (*, †, ‡ ...).

    This is what the parsed files store in ``host_flag``.
    """
    return bool(_HOST_STAR_RE.search(text))


def is_historical_candidate(text: str) -> bool:
    """Return True if *text* matches a known historical team-name pattern.

    Heuristic flag only. Role 4 owns the authoritative historical mapping.
    """
    return bool(_HISTORICAL_RE.search(text))


def extract_noc_code(text: str) -> str | None:
    """Return the 3-letter NOC code written in parentheses, or None.

    Examples:
        "United States (USA)"   -> "USA"
        "France (FRA)*"         -> "FRA"
        "Soviet Union (URS)"    -> "URS"
        "Australia (host)"      -> None   (not three uppercase letters)
        "Soviet Union"          -> None

    Only the first match is returned. The text is not modified.
    """
    if not isinstance(text, str):
        return None
    match = _NOC_CODE_RE.search(unicodedata.normalize("NFC", text))
    return match.group(1) if match else None


# ---------------------------------------------------------------------------
# Small cleaning helpers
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
    return _UNICODE_SUPERSCRIPT_RE.sub("", text)


def _strip_parentheticals(text: str) -> str:
    """Remove parenthetical groups (NOC codes like (USA), notes like (host))."""
    return _PARENTHETICAL_RE.sub("", text)


def _strip_host_markers(text: str) -> str:
    """Remove host-nation stars and dagger-style markers."""
    return _HOST_STAR_RE.sub("", text)


def _collapse_whitespace(text: str) -> str:
    """Collapse multiple spaces and strip leading/trailing whitespace."""
    return _WHITESPACE_RE.sub(" ", text).strip()


def strip_footnotes(text: str) -> str:
    """Remove footnote markers ([a], [1], ², ...) and return the stripped text.

    Used for team names AND for the gold/silver/bronze/total cells, which stay
    text after this step (Role 4 converts them to numbers).

        "Australia [a]" -> "Australia"
        "12 [b]"        -> "12"
    """
    if not isinstance(text, str):
        return ""
    return _collapse_whitespace(_strip_footnote_markers(_replace_nbsp(text)))


def strip_host_marker(text: str) -> str:
    """Remove host-nation markers (*, †, ‡ ...) and return the stripped text.

        "France*" -> "France"
        "Japan †" -> "Japan"
    """
    if not isinstance(text, str):
        return ""
    return _collapse_whitespace(_strip_host_markers(_replace_nbsp(text)))


def normalize_team_name(raw: str) -> str:
    """Return a clean team name; this is what goes into ``team_text_clean``.

    Pipeline: NFC -> nbsp -> footnotes -> parentheticals (NOC codes) ->
    host markers -> whitespace. Never call it in place on the raw column.
    """
    if not isinstance(raw, str):
        return str(raw) if raw is not None else ""
    text = _normalise_unicode(raw)
    text = _replace_nbsp(text)
    text = _strip_footnote_markers(text)
    text = _strip_parentheticals(text)
    text = _strip_host_markers(text)
    return _collapse_whitespace(text)


# ---------------------------------------------------------------------------
# DataFrame-level features
# ---------------------------------------------------------------------------

FEATURE_COLUMNS = [
    "team_normalized",
    "noc_code",
    "team_has_footnote",
    "team_has_parenthetical_note",
    "team_is_historical_candidate",
    "team_contains_special_marker",
]


def add_text_features(df: pd.DataFrame, source_col: str = "team_original") -> pd.DataFrame:
    """Return a copy of *df* with text-feature columns added.

    ``source_col`` is never modified. Added columns: ``team_normalized``,
    ``noc_code`` (None when the text has no code), ``team_has_footnote``,
    ``team_has_parenthetical_note``, ``team_is_historical_candidate``,
    ``team_contains_special_marker``.
    """
    if source_col not in df.columns:
        raise KeyError(f"add_text_features: source column '{source_col}' not in DataFrame")
    result = df.copy()
    raw: pd.Series = result[source_col].fillna("").astype(str)
    result["team_normalized"] = raw.map(normalize_team_name)
    result["noc_code"] = raw.map(extract_noc_code)
    result["team_has_footnote"] = raw.map(has_footnote_marker)
    result["team_has_parenthetical_note"] = raw.map(has_parenthetical_note)
    result["team_is_historical_candidate"] = raw.map(is_historical_candidate)
    result["team_contains_special_marker"] = raw.map(has_special_marker)
    return result


def enrich_csv(input_path: str, output_path: str, source_col: str = "team_original") -> pd.DataFrame:
    """Read *input_path*, add text features, write to *output_path*, return result."""
    df = pd.read_csv(input_path, encoding="utf-8")
    enriched = add_text_features(df, source_col=source_col)
    enriched.to_csv(output_path, index=False, encoding="utf-8")
    return enriched