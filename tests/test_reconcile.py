"""Tests for row-count reconciliation."""

import zipfile

import pandas as pd

import src.reconcile as reconcile


def test_build_row_counts_reads_worldbank_archive_and_ingested_output(tmp_path, monkeypatch):
    raw_dir = tmp_path / "data" / "raw"
    interim_dir = tmp_path / "data" / "interim"
    raw_dir.mkdir(parents=True)
    interim_dir.mkdir(parents=True)
    archive_path = raw_dir / "SP.POP.TOTL.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "API_SP.POP.TOTL_test.csv",
            "metadata one\nmetadata two\nmetadata three\nmetadata four\n"
            "Country Name,Country Code,1960\nA,AAA,10\nB,BBB,20\n",
        )
    pd.DataFrame({"Country Name": ["A", "B"], "Country Code": ["AAA", "BBB"]}).to_csv(
        interim_dir / "wb_population_raw.csv", index=False
    )
    monkeypatch.setattr(reconcile, "PROJECT_ROOT", tmp_path)

    result = reconcile.build_row_counts()

    assert result.to_dict("records") == [
        {"source": "population", "raw": 2, "final": 2, "rejected": 0}
    ]
    assert pd.read_csv(tmp_path / "reports" / "row_counts.csv").equals(result)
