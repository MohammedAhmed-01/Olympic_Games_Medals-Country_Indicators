"""Tests for row-count reconciliation."""

import zipfile

import pandas as pd
import pytest

import src.reconcile as reconcile


def _write_population_inputs(root, output_rows: int) -> None:
    raw_dir = root / "data" / "raw"
    interim_dir = root / "data" / "interim"
    raw_dir.mkdir(parents=True)
    interim_dir.mkdir(parents=True)
    archive_path = raw_dir / "SP.POP.TOTL.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(
            "API_SP.POP.TOTL_test.csv",
            "metadata one\nmetadata two\nmetadata three\nmetadata four\n"
            "Country Name,Country Code,1960\nA,AAA,10\nB,BBB,20\n",
        )
    pd.DataFrame({
        "Country Name": ["A", "B"][:output_rows],
        "Country Code": ["AAA", "BBB"][:output_rows],
    }).to_csv(interim_dir / "wb_population_raw.csv", index=False)


def test_build_row_counts_includes_available_sources_and_warns_for_pending(
    tmp_path, monkeypatch
):
    _write_population_inputs(tmp_path, output_rows=2)
    monkeypatch.setattr(reconcile, "PROJECT_ROOT", tmp_path)
    warnings = []
    monkeypatch.setattr(reconcile.LOGGER, "warning", lambda message, *args: warnings.append(message % args))

    result = reconcile.build_row_counts()

    assert list(result.columns) == reconcile.ROW_COUNT_COLUMNS
    assert result.to_dict("records") == [
        {"source": "wb_population", "raw": 2, "final": 2, "rejected": 0, "difference": 0}
    ]
    assert any("pending and skipped for wb_gdp" in message for message in warnings)
    assert any("pending and skipped for countries_api" in message for message in warnings)
    assert any("pending and skipped for medals_parsed" in message for message in warnings)
    persisted = pd.read_csv(tmp_path / "reports" / "row_counts.csv")
    assert persisted.astype(str).equals(result.astype(str))


def test_missing_final_row_fails_reconciliation(tmp_path, monkeypatch):
    _write_population_inputs(tmp_path, output_rows=2)
    final_path = tmp_path / "data" / "interim" / "wb_population_raw.csv"
    pd.read_csv(final_path).iloc[:-1].to_csv(final_path, index=False)
    monkeypatch.setattr(reconcile, "PROJECT_ROOT", tmp_path)

    with pytest.raises(ValueError, match=r"wb_population: raw 2 != final 1 \+ rejected 0"):
        reconcile.build_row_counts()
