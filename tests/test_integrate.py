"""Tests for merge_checked and the integration helpers."""

import pandas as pd
import pytest

import src.integrate as integ
from src.integrate import MergeCardinalityError, merge_checked


def setup_function() -> None:
    integ.clear_merge_log()


def test_many_to_one_preserves_left_rows_and_logs() -> None:
    left = pd.DataFrame({"code": ["A", "A", "B", "C", None], "x": range(5)})
    right = pd.DataFrame({"code": ["A", "B", "Z", None], "name": ["a", "b", "z", "n"]})
    merged = merge_checked(left, right, on="code", expected="many_to_one", name="demo")
    assert len(merged) == len(left)
    assert merged["name"].isna().sum() == 2  # C and the missing key stay unmatched (no NaN-to-NaN join)
    log = integ.MERGE_LOG[-1]
    assert (log["matched_rows"], log["left_only_rows"], log["right_only_rows"], log["rows_after"]) == (3, 2, 2, 5)
    assert log["name"] == "demo" and log["expected"] == "many_to_one" and log["keys"] == ["code"]


def test_one_to_one_success_and_left_duplicate_failure() -> None:
    left = pd.DataFrame({"k": [1, 2], "v": [10, 20]})
    right = pd.DataFrame({"k": [1, 2], "w": [5, 6]})
    assert len(merge_checked(left, right, on=["k"], expected="one_to_one", name="o2o")) == 2
    with pytest.raises(MergeCardinalityError, match="left side has duplicate"):
        merge_checked(pd.DataFrame({"k": [1, 1]}), right, on="k", expected="one_to_one", name="bad")


def test_one_to_one_rejects_a_many_to_one_left_relationship() -> None:
    medals = pd.DataFrame({"country_code": ["EGY", "EGY"], "games_year": [2020, 2024]})
    countries = pd.DataFrame({"country_code": ["EGY"], "name_common": ["Egypt"]})
    with pytest.raises(MergeCardinalityError, match="expected one_to_one but left side has duplicate"):
        merge_checked(
            medals, countries, on="country_code", expected="one_to_one", name="many_medals_one_country"
        )


def test_duplicate_right_keys_rejected() -> None:
    left = pd.DataFrame({"k": [1, 2]})
    right = pd.DataFrame({"k": [1, 1], "w": [5, 6]})
    with pytest.raises(MergeCardinalityError, match="duplicate keys"):
        merge_checked(left, right, on="k", expected="many_to_one", name="dup")


def test_unknown_cardinality_rejected() -> None:
    with pytest.raises(ValueError, match="unsupported cardinality"):
        merge_checked(pd.DataFrame({"k": [1]}), pd.DataFrame({"k": [1]}), on="k", expected="many_to_many", name="x")


def _fixtures():
    medals = pd.DataFrame({
        "games_year": [2020, 2020, 2016, 1960],
        "held_year": [2021, 2021, 2016, 1960],
        "team_original": ["Egypt", "Japan", "Egypt", "United Arab Republic"],
        "country_code": ["EGY", "JPN", "EGY", "EGY"], "mapping_type": ["current", "current", "current", "historical_to_current"],
        "gold": [0, 27, 0, 0], "silver": [1, 14, 3, 0], "bronze": [1, 17, 3, 1],
    })
    countries = pd.DataFrame({"cca3": ["EGY", "JPN"], "cca2": ["EG", "JP"], "cioc": ["EGY", "JPN"],
                              "name_common": ["Egypt", "Japan"], "name_official": ["a", "b"],
                              "region": ["Africa", "Asia"], "subregion": ["N", "E"]})
    indicators = pd.DataFrame({"country_code": ["EGY", "EGY", "JPN"], "year": [2021, 2016, 2021],
                               "population": [100, 90, 125], "gdp_usd": [1.0, 2.0, 3.0]})
    games = pd.DataFrame({"games_year": [1960, 2016, 2020], "held_year": [1960, 2016, 2021]})
    return medals, countries, indicators, games


def test_integrate_uses_held_year_and_keeps_every_row() -> None:
    medals, countries, indicators, games = _fixtures()
    final = integ.integrate(medals, countries, indicators, games)
    assert len(final) == 4
    assert list(final.columns) == list(medals.columns) + [
        "name_common", "region", "subregion", "population", "gdp_usd"
    ]
    assert not {"cca2", "cioc", "name_official"}.intersection(final.columns)
    tokyo_egypt = final[(final["games_year"] == 2020) & (final["country_code"] == "EGY")].iloc[0]
    assert tokyo_egypt["population"] == 100 and tokyo_egypt["held_year"] == 2021
    assert final.loc[final["games_year"] == 1960, "population"].isna().all()
    assert [m["name"] for m in integ.MERGE_LOG] == ["medals_stacked_x_countries_api", "medals_countries_x_indicators_long"]


def test_egypt_and_teams_without_country_outputs() -> None:
    final = integ.integrate(*_fixtures())
    egypt = integ.egypt_case_study(final)
    assert list(egypt.columns) == ["games_year", "team_original", "gold", "silver", "bronze",
                                   "total_calc", "population", "gdp_usd"]
    assert len(egypt) == 3 and "United Arab Republic" in set(egypt["team_original"])
    assert egypt["total_calc"].tolist() == [1, 6, 2]
    extra = final.copy()
    extra.loc[1, ["mapping_type", "country_code"]] = ["no_current_country", None]
    extra.loc[3, "mapping_type"] = "no_current_country"
    out = integ.teams_without_country(extra)
    assert set(out["team_original"]) == {"Japan", "United Arab Republic"}


def test_missing_inputs_report_clearly(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(integ, "PROJECT_ROOT", tmp_path)
    paths = {"medals_stacked": tmp_path / "data" / "interim" / "medals_stacked.csv"}
    with pytest.raises(integ.MissingDependencyError, match="medals_stacked"):
        integ.check_inputs(paths)


def test_report_and_figure_from_log(tmp_path) -> None:
    from src.integration_report import write_figure_3, write_integration_report
    integ.integrate(*_fixtures())
    write_integration_report(integ.MERGE_LOG, pd.DataFrame(columns=["country_code", "rows"]), tmp_path / "r.md")
    write_figure_3(integ.MERGE_LOG, tmp_path / "f.png")
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    assert "medals_stacked_x_countries_api" in text and "held_year" in text
    assert (tmp_path / "f.png").stat().st_size > 0
