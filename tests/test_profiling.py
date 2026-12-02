"""Tests for compact profiling of API and parsed medal data."""

import pandas as pd

import src.profiling as profiling


def test_run_profiling_reports_noc_duplicates_and_text_count_checks(tmp_path, monkeypatch):
    interim = tmp_path / "data" / "interim"
    parsed_dir = interim / "medals_parsed"
    parsed_dir.mkdir(parents=True)
    pd.DataFrame({
        "cca3": ["EGY", "JPN"],
        "cioc": ["EGY", None],
    }).to_csv(interim / "countries_api.csv", index=False)
    pd.DataFrame({
        "games_year": ["2020", "2020"],
        "team_raw": ["Egypt", "Egypt"],
        "noc_code": ["EGY", None],
        "gold": ["1", "unknown"],
        "silver": ["0", "0"],
        "bronze": ["0", "0"],
        "total_raw": ["1", "0"],
    }).to_csv(parsed_dir / "games_2020.csv", index=False)
    monkeypatch.setattr(profiling, "PROJECT_ROOT", tmp_path)

    report_path = profiling.run_profiling()
    report = report_path.read_text(encoding="utf-8")

    assert "## countries_api" in report
    assert "## medals_parsed" in report
    assert "Duplicate `(games_year, team_raw)` rows: 1" in report
    assert "Missing `noc_code`: 1/2 (50.0%)" in report
    assert "| gold | 2 | 1 | 1 |" in report
