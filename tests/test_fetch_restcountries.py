"""Tests for REST Countries flattening, crosswalk and sample-mode isolation."""

import json

import pandas as pd
import pytest

import src.fetch_restcountries as frc

PAYLOAD = [
    {"name": {"common": "Egypt", "official": "Arab Republic of Egypt"}, "cca2": "EG", "cca3": "EGY",
     "cioc": "EGY", "region": "Africa", "subregion": "Northern Africa"},
    {"name": {"common": "Kosovo", "official": "Republic of Kosovo"}, "cca2": "XK", "cca3": "UNK",
     "region": "Europe", "subregion": "Southeast Europe"},
    {"name": {"common": "Aruba", "official": "Aruba"}, "cca2": "AW", "cca3": "ABW", "cioc": "ARU",
     "region": "Americas", "subregion": "Caribbean"},
]


def test_flatten_contract_columns_and_missing_cioc() -> None:
    frame = frc.flatten_countries(PAYLOAD)
    assert list(frame.columns) == frc.CONTRACT_COLUMNS
    assert frame["cca3"].is_unique
    assert frame.loc[frame["cca3"] == "UNK", "cioc"].isna().all()
    assert frame.loc[frame["cca3"] == "EGY", "name_official"].iloc[0] == "Arab Republic of Egypt"


def test_duplicate_cca3_rejected() -> None:
    with pytest.raises(ValueError, match="not unique"):
        frc.flatten_countries(PAYLOAD + [PAYLOAD[0]])


def test_crosswalk_flags_missing_and_duplicate_cioc() -> None:
    frame = frc.flatten_countries(PAYLOAD)
    frame.loc[frame["cca3"] == "ABW", "cioc"] = "EGY"
    table = frc.build_crosswalk(frame)
    status = dict(zip(table["cca3"], table["status"]))
    assert status == {"EGY": "duplicate_cioc", "ABW": "duplicate_cioc", "UNK": "missing_cioc"}
    assert frc.unresolved_codes(pd.Series(["EGY", "XXX", None]), frame) == ["XXX"]


def test_crosswalk_report_lists_scraped_codes_absent_from_cioc(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(frc, "PROJECT_ROOT", tmp_path)
    parsed_dir = tmp_path / "data" / "interim" / "medals_parsed"
    parsed_dir.mkdir(parents=True)
    pd.DataFrame({
        "games_year": [2020, 2024, 2024],
        "noc_code": ["ZZZ", "ZZZ", "EGY"],
    }).to_csv(parsed_dir / "games_2024.csv", index=False)
    countries = frc.flatten_countries(PAYLOAD)
    report_path = frc.write_crosswalk_report(
        frc.build_crosswalk(countries), tmp_path / "crosswalk.md"
    )
    report = report_path.read_text(encoding="utf-8")
    assert "## Scraped NOC codes not found in cioc" in report
    assert "- ZZZ: 2020, 2024" in report
    assert "- EGY:" not in report


def test_crosswalk_report_skips_noc_check_without_parsed_directory(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(frc, "PROJECT_ROOT", tmp_path)
    report_path = frc.write_crosswalk_report(
        frc.build_crosswalk(frc.flatten_countries(PAYLOAD)), tmp_path / "crosswalk.md"
    )
    report = report_path.read_text(encoding="utf-8")
    assert "Cross-check unavailable" in report


def test_sample_mode_does_not_touch_production_file(monkeypatch, tmp_path) -> None:
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    monkeypatch.setattr(frc, "RAW_PATH", raw)
    monkeypatch.setattr(frc, "INTERIM", tmp_path)
    production = tmp_path / "countries_api.csv"
    production.write_text("sentinel", encoding="utf-8")
    result = frc.fetch_restcountries(offline=True, sample_n=2)
    assert len(result) == 2
    assert production.read_text(encoding="utf-8") == "sentinel"
    assert (tmp_path / "countries_api_sample.csv").exists()


def test_offline_without_raw_fails_clearly(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(frc, "RAW_PATH", tmp_path / "missing.json")
    with pytest.raises(frc.MissingRawDataError):
        frc.fetch_restcountries(offline=True)


def test_url_uses_config_fields() -> None:
    url, params = frc.countries_url()
    assert url == "https://restcountries.com/v3.1/all"
    assert params["fields"] == "name,cca2,cca3,cioc,region,subregion"
