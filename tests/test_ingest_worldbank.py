"""Tests for World Bank parsing and offline behavior."""

import pandas as pd
import src.ingest_worldbank as ingest
import src.pipeline as pipeline

from src.ingest_worldbank import _process_csv


def test_skiprows_and_numeric_year_columns(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ingest, "PROJECT_ROOT", tmp_path)
    fixture = tmp_path / "worldbank.csv"
    fixture.write_text(
        "metadata line\nmetadata line\nmetadata line\nmetadata line\n"
        "Country Name,Country Code,Indicator Name,Indicator Code,1960,2024,Unnamed: 6\n"
        "Aland,ALA,Population,total,10,20,\n",
        encoding="utf-8",
    )
    frame = _process_csv(fixture, "test_output.csv", 4, None)
    assert "Unnamed: 6" not in frame.columns
    assert pd.api.types.is_numeric_dtype(frame["1960"])
    assert pd.api.types.is_numeric_dtype(frame["2024"])


def test_sample_output_does_not_replace_production_file(monkeypatch, tmp_path) -> None:
    source = tmp_path / "source.csv"
    source.write_text(
        "Country Name,Country Code,1960\nA,AAA,10\nB,BBB,20\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ingest, "PROJECT_ROOT", tmp_path)
    production = tmp_path / "data" / "interim" / "wb_population_raw.csv"
    production.parent.mkdir(parents=True)
    production.write_text("sentinel", encoding="utf-8")

    frame = _process_csv(source, "wb_population_raw.csv", 0, 1)

    assert len(frame) == 1
    assert production.read_text(encoding="utf-8") == "sentinel"
    sample = tmp_path / "data" / "interim" / "wb_population_raw_sample.csv"
    assert len(pd.read_csv(sample)) == 1


def test_country_metadata_is_full_even_when_data_is_sampled(monkeypatch, tmp_path) -> None:
    extracted = tmp_path / "extract"
    extracted.mkdir()
    (extracted / "Metadata_Country_source.csv").write_text(
        "Country Code,Region\nAAA,North\nBBB,South\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(ingest, "PROJECT_ROOT", tmp_path)

    output = ingest._write_country_metadata(extracted, sample_n=1)

    metadata = pd.read_csv(output)
    assert len(metadata) == 2
    assert list(metadata.columns) == ["Country Code", "Region"]


def test_offline_stage_makes_zero_network_calls(monkeypatch) -> None:
    from unittest.mock import Mock

    network_request = Mock()
    monkeypatch.setattr(ingest.requests, "get", network_request)
    monkeypatch.setattr("sys.argv", ["src.pipeline", "--offline", "--stage", "ingest"])
    assert pipeline.main() == 0
    network_request.assert_not_called()
