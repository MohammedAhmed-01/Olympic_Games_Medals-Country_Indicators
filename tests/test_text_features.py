"""Tests for src/text_features.py (Role 3 — Scraping & Text Lead)."""

from __future__ import annotations

import pandas as pd
import pytest

from src.text_features import (
    HISTORICAL_TEAM_PATTERNS,
    add_text_features,
    extract_noc_code,
    has_footnote_marker,
    has_parenthetical_note,
    has_special_marker,
    is_historical_candidate,
    normalize_team_name,
    strip_footnotes,
    strip_host_marker,
)


# ---------------------------------------------------------------------------
# normalize_team_name
# ---------------------------------------------------------------------------

class TestNormalizeTeamName:
    def test_basic_name_unchanged(self):
        assert normalize_team_name("United States") == "United States"

    def test_strips_leading_trailing_whitespace(self):
        assert normalize_team_name("  United States  ") == "United States"

    def test_collapses_multiple_spaces(self):
        assert normalize_team_name("United  States") == "United States"

    def test_removes_nbsp(self):
        assert normalize_team_name("United\u00a0States") == "United States"

    def test_removes_bracket_footnote(self):
        assert normalize_team_name("Australia [a]") == "Australia"

    def test_removes_numeric_bracket_footnote(self):
        assert normalize_team_name("Australia [1]") == "Australia"

    def test_removes_unicode_superscript(self):
        # U+00B2 ²
        assert normalize_team_name("France\u00b2") == "France"

    def test_removes_parenthetical_noc(self):
        assert normalize_team_name("United States (USA)") == "United States"

    def test_removes_host_star(self):
        assert normalize_team_name("France*") == "France"

    def test_removes_dagger(self):
        assert normalize_team_name("Japan†") == "Japan"

    def test_nfc_normalisation(self):
        # e + combining acute = é  →  NFC é
        composed = "e\u0301"  # decomposed
        result = normalize_team_name(composed)
        assert result == "\xe9"

    def test_preserves_historical_name(self):
        assert normalize_team_name("Soviet Union") == "Soviet Union"

    def test_handles_none_gracefully(self):
        assert normalize_team_name(None) == ""  # type: ignore[arg-type]

    def test_handles_empty_string(self):
        assert normalize_team_name("") == ""


# ---------------------------------------------------------------------------
# Detection helpers
# ---------------------------------------------------------------------------

class TestDetectionHelpers:
    def test_has_footnote_bracket(self):
        assert has_footnote_marker("Australia [a]")

    def test_has_footnote_numeric(self):
        assert has_footnote_marker("Australia [1]")

    def test_has_footnote_unicode_superscript(self):
        assert has_footnote_marker("France\u00b2")

    def test_no_footnote_clean(self):
        assert not has_footnote_marker("United States")

    def test_has_parenthetical(self):
        assert has_parenthetical_note("United States (USA)")

    def test_no_parenthetical_clean(self):
        assert not has_parenthetical_note("United States")

    def test_has_special_marker_star(self):
        assert has_special_marker("France*")

    def test_has_special_marker_dagger(self):
        assert has_special_marker("Japan†")

    def test_no_special_marker_clean(self):
        assert not has_special_marker("Kenya")


# ---------------------------------------------------------------------------
# is_historical_candidate
# ---------------------------------------------------------------------------

class TestHistoricalCandidate:
    @pytest.mark.parametrize("name", [
        "Soviet Union",
        "Unified Team",
        "East Germany",
        "West Germany",
        "United Arab Republic",
        "Yugoslavia",
        "Czechoslovakia",
        "Australasia",
        "ROC",
    ])
    def test_historical_names_flagged(self, name: str):
        assert is_historical_candidate(name), f"Expected historical candidate: {name!r}"

    @pytest.mark.parametrize("name", [
        "United States",
        "Kenya",
        "Egypt",
        "France",
        "Australia",
        "Great Britain",
    ])
    def test_modern_names_not_flagged(self, name: str):
        assert not is_historical_candidate(name), f"Should NOT be historical: {name!r}"

    def test_historical_name_not_renamed(self):
        """is_historical_candidate must flag but NOT rename historical teams."""
        name = "Soviet Union"
        # Detection only — no renaming
        assert is_historical_candidate(name)
        assert name == "Soviet Union"  # unchanged


# ---------------------------------------------------------------------------
# add_text_features
# ---------------------------------------------------------------------------

class TestAddTextFeatures:
    def _make_df(self) -> pd.DataFrame:
        return pd.DataFrame({
            "team_original": [
                "United States",
                "Soviet Union",
                "Australia [a]",
                "France (FRA)*",
                "East Germany",
                "Egypt",
            ],
            "gold": [36, 30, 18, 16, 3, 1],
        })

    def test_returns_copy_not_inplace(self):
        df = self._make_df()
        result = add_text_features(df)
        assert result is not df

    def test_team_original_preserved(self):
        df = self._make_df()
        result = add_text_features(df)
        # team_original must be byte-for-byte identical to input
        assert list(result["team_original"]) == list(df["team_original"])

    def test_team_normalized_added(self):
        df = self._make_df()
        result = add_text_features(df)
        assert "team_normalized" in result.columns

    def test_footnote_flag(self):
        df = self._make_df()
        result = add_text_features(df)
        # "Australia [a]" should be flagged
        flag = result.loc[result["team_original"] == "Australia [a]", "team_has_footnote"].iloc[0]
        assert flag is True or flag == True  # noqa: E712

    def test_parenthetical_flag(self):
        df = self._make_df()
        result = add_text_features(df)
        flag = result.loc[result["team_original"] == "France (FRA)*", "team_has_parenthetical_note"].iloc[0]
        assert flag is True or flag == True  # noqa: E712

    def test_special_marker_flag(self):
        df = self._make_df()
        result = add_text_features(df)
        flag = result.loc[result["team_original"] == "France (FRA)*", "team_contains_special_marker"].iloc[0]
        assert flag is True or flag == True  # noqa: E712

    def test_historical_flag(self):
        df = self._make_df()
        result = add_text_features(df)
        for name in ("Soviet Union", "East Germany"):
            flag = result.loc[result["team_original"] == name, "team_is_historical_candidate"].iloc[0]
            assert flag is True or flag == True, f"{name} should be flagged historical"  # noqa: E712

    def test_clean_name_no_flags(self):
        df = self._make_df()
        result = add_text_features(df)
        row = result.loc[result["team_original"] == "Egypt"].iloc[0]
        assert not row["team_has_footnote"]
        assert not row["team_has_parenthetical_note"]
        assert not row["team_contains_special_marker"]
        assert not row["team_is_historical_candidate"]

    def test_raises_on_missing_column(self):
        df = pd.DataFrame({"gold": [1, 2]})
        with pytest.raises(KeyError):
            add_text_features(df)

    def test_all_feature_columns_present(self):
        df = self._make_df()
        result = add_text_features(df)
        for col in [
            "team_normalized",
            "team_has_footnote",
            "team_has_parenthetical_note",
            "team_is_historical_candidate",
            "team_contains_special_marker",
        ]:
            assert col in result.columns, f"Missing column: {col}"
class TestNewRoleFunctions:
    @pytest.mark.parametrize("text,expected", [
        ("United States (USA)", "USA"),
        ("ROC (ROC)[a]", "ROC"),
        ("France (FRA)*", "FRA"),
        ("Soviet Union (URS)", "URS"),
        ("Unified Team (EUN)", "EUN"),
        ("East Germany (GDR)", "GDR"),
        ("West Germany (FRG)", "FRG"),
        ("Russian Olympic Committee (ROC)", "ROC"),
        ("AIN (AIN)", "AIN"),
        ("Czechoslovakia (TCH)", "TCH"),
        ("Yugoslavia (YUG)", "YUG"),
        ("Australasia (ANZ)", "ANZ"),
        ("Bohemia (BOH)", "BOH"),
        ("Mixed team (ZZX)", "ZZX"),
        ("Japan *", None),
        ("Australia (host)", None),
        ("Soviet Union", None),
        ("", None),
    ])
    def test_extract_noc_code(self, text, expected):
        assert extract_noc_code(text) == expected

    def test_extract_noc_code_non_string(self):
        assert extract_noc_code(None) is None  # type: ignore[arg-type]

    def test_strip_footnotes(self):
        assert strip_footnotes("Australia [a]") == "Australia"
        assert strip_footnotes("12 [b]") == "12"
        assert strip_footnotes("France\u00b2") == "France"

    def test_strip_host_marker(self):
        assert strip_host_marker("France*") == "France"
        assert strip_host_marker("Japan \u2020") == "Japan"
        assert extract_noc_code("Japan *") is None
        assert extract_noc_code("Soviet Union") is None

    def test_add_text_features_has_noc_code(self):
        df = pd.DataFrame({"team_original": ["United States (USA)", "Soviet Union"]})
        out = add_text_features(df)
        assert out["noc_code"].iloc[0] == "USA"
        assert out["noc_code"].iloc[1] is None
        assert list(out["team_original"]) == list(df["team_original"])