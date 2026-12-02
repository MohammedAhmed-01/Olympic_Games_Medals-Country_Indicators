"""Tests for exact, year-aware IOC NOC code lookup."""

import pytest

from src.noc_crosswalk import lookup_noc_code


@pytest.mark.parametrize(
    ("team_name", "games_year", "expected"),
    [
        ("United States", 2024, "USA"),
        ("Soviet Union", 1964, "URS"),
        ("East Germany", 1980, "GDR"),
        ("West Germany", 1968, "FRG"),
        ("Unified Team", 1992, "EUN"),
        ("Australasia", 1908, "ANZ"),
        ("Bohemia", 1900, "BOH"),
        ("Mixed team", 1904, "ZZX"),
        ("Russian Empire", 1908, "RU1"),
        ("FR Yugoslavia", 2000, "YUG"),
        ("Macedonia", 2000, "MKD"),
        ("United Arab Republic", 1960, "RAU"),
        ("United Arab Republic", 1964, "UAR"),
        ("Formosa", 1960, "RCF"),
        ("Taiwan", 1968, "TWN"),
        ("ROC", 2020, "ROC"),
        ("North Macedonia", 2020, "MKD"),
        ("Individual Neutral Athletes", 2024, "AIN"),
    ],
)
def test_looks_up_exact_team_and_year(team_name, games_year, expected):
    assert lookup_noc_code(team_name, games_year) == expected


def test_does_not_guess_unknown_names():
    assert lookup_noc_code("Not an IOC team", 2024) is None


def test_does_not_use_code_outside_its_recorded_years():
    assert lookup_noc_code("United Arab Republic", 2024) is None
