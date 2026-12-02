"""Tests for games index contract."""

import pandas as pd
import pytest
import src.games_index as games_index


def test_games_index_contract(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(games_index, "PROJECT_ROOT", tmp_path)
    frame = games_index.build_games_index(download_status=False)
    expected = ["games_year", "held_year", "games_name", "url", "status", "include_in_scope", "notes"]
    assert list(frame.columns) == expected
    assert frame["games_year"].is_unique
    assert (frame.loc[frame["status"] == "cancelled", "include_in_scope"] == False).all()
    tokyo = frame.loc[frame["games_year"] == 2020].iloc[0]
    assert tokyo["held_year"] == 2021


def test_offline_preparation_reuses_saved_index_and_fails_if_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(games_index, "PROJECT_ROOT", tmp_path)
    index_path = tmp_path / "data" / "interim" / "games_index.csv"
    index_path.parent.mkdir(parents=True)
    expected = pd.DataFrame({"games_year": [2024], "include_in_scope": [True]})
    expected.to_csv(index_path, index=False)
    assert games_index.prepare_games_index(offline=True).equals(expected)

    index_path.unlink()
    with pytest.raises(FileNotFoundError, match="requires an existing Games index"):
        games_index.prepare_games_index(offline=True)


def test_download_preparation_uses_sample_path_without_replacing_production(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(games_index, "PROJECT_ROOT", tmp_path)
    index_path = tmp_path / "data" / "interim" / "games_index.csv"
    index_path.parent.mkdir(parents=True)
    index_path.write_text("sentinel", encoding="utf-8")
    checks = []
    monkeypatch.setattr(
        games_index, "_check_url_status",
        lambda url, user_agent, delay: checks.append((url, user_agent, delay)) or 200,
    )

    frame = games_index.prepare_games_index(download=True, sample_n=2)

    assert not frame.empty
    assert checks
    assert index_path.read_text(encoding="utf-8") == "sentinel"
    assert (index_path.parent / "sample" / "games_index.csv").exists()


def test_url_check_reuses_scraper_live_checker(monkeypatch) -> None:
    calls = []
    monkeypatch.setattr("src.scrape_medals._fetch_live", lambda *args: calls.append(args) or b"html")

    assert games_index._check_url_status("https://example.com", "agent", 1.5) == 200
    assert calls == [("https://example.com", "agent", 1.5)]
