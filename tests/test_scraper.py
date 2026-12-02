"""Tests for the cached-page Wikipedia medal parser and scraper."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import requests
from bs4 import BeautifulSoup

from src.scrape_medals import (
    PARSED_COLUMNS,
    RobotsDisallowedError,
    RobotsError,
    _RobotsChecker,
    _fetch_live,
    cache_path,
    detect_layout,
    is_cached,
    load_games_index,
    parse_page,
    scrape_stage,
    validate_email_config,
)


FIXTURE_DIR = Path(__file__).parent / "fixtures"
META = {
    1896: {
        "games_year": 1896, "held_year": 1896, "games_name": "1896 Summer Olympics",
        "url": "https://en.wikipedia.org/wiki/1896_Summer_Olympics_medal_table",
    },
    1964: {
        "games_year": 1964, "held_year": 1964, "games_name": "1964 Summer Olympics",
        "url": "https://en.wikipedia.org/wiki/1964_Summer_Olympics_medal_table",
    },
    2020: {
        "games_year": 2020, "held_year": 2021, "games_name": "2021 Summer Olympics",
        "url": "https://en.wikipedia.org/wiki/2020_Summer_Olympics_medal_table",
    },
    1964: {
        "games_year": 1964, "held_year": 1964, "games_name": "1964 Summer Olympics",
        "url": "https://en.wikipedia.org/wiki/1964_Summer_Olympics_medal_table",
    },
    2024: {
        "games_year": 2024, "held_year": 2024, "games_name": "2024 Summer Olympics",
        "url": "https://en.wikipedia.org/wiki/2024_Summer_Olympics_medal_table",
    },
}


def _load_fixture(year: int) -> bytes:
    return (FIXTURE_DIR / f"{year}_medal_table.html").read_bytes()


def _ok_response(text: str) -> MagicMock:
    response = MagicMock()
    response.status_code = 200
    response.text = text
    response.raise_for_status = lambda: None
    return response


class TestValidateEmailConfig:
    def test_placeholder_raises(self):
        with patch("src.scrape_medals.get", return_value="Bot (contact: <<FILL: email>>)"):
            with pytest.raises(ValueError, match="placeholder"):
                validate_email_config()

    def test_real_email_passes(self):
        with patch("src.scrape_medals.get", return_value="Bot (contact: student@example.com)"):
            assert "student@example.com" in validate_email_config()


class TestParsedPage:
    @pytest.mark.parametrize(
        "year,expected_layout",
        [(1896, "type3"), (1964, "type2"), (2024, "type1")],
    )
    def test_detects_observed_layout_eras(self, year, expected_layout):
        soup = BeautifulSoup(_load_fixture(year), "lxml")
        table = soup.find("table", class_="wikitable")
        assert table is not None
        assert detect_layout(table, year) == expected_layout

    def test_schema_and_text_counts(self):
        parsed = parse_page(_load_fixture(2024), META[2024])
        assert list(parsed.columns) == PARSED_COLUMNS
        assert not parsed.empty
        usa = parsed.loc[parsed["team_text_clean"] == "United States"].iloc[0]
        assert usa["gold"] == "40"
        assert usa["silver"] == "44"
        assert usa["bronze"] == "42"
        assert usa["total"] == "126"
        assert usa["rank_raw"] == "1"
        assert isinstance(usa["gold"], str)
        assert usa["team_raw"] == "United States (USA)"
        assert usa["noc_code"] == "USA"

    def test_historical_team_and_held_year_are_preserved(self):
        parsed = parse_page(_load_fixture(1964), META[1964])
        teams = set(parsed["team_text_clean"])
        assert "Soviet Union" in teams
        assert "United Arab Republic" in teams
        assert set(parsed["held_year"]) == {1964}

    def test_tokyo_2020_keeps_games_and_held_year_distinct(self):
        parsed = parse_page(_load_fixture(2020), META[2020])
        assert set(parsed["games_year"]) == {2020}
        assert set(parsed["held_year"]) == {2021}
        assert "ROC" in set(parsed["team_text_clean"])

    def test_host_marker_is_flagged_and_cleaned(self):
        parsed = parse_page(_load_fixture(1896), META[1896])
        greece = parsed.loc[parsed["team_text_clean"] == "Greece"].iloc[0]
        assert bool(greece["host_flag"])
        assert "*" not in greece["team_text_clean"]

    def test_totals_row_is_excluded_and_mismatch_warns(self):
        html = b"""
        <table class="wikitable sortable">
          <tr><th>Rank</th><th>NOC</th><th>Gold</th><th>Silver</th><th>Bronze</th><th>Total</th></tr>
          <tr><td>1</td><th>Egypt (EGY)</th><td>1</td><td>0</td><td>0</td><td>1</td></tr>
          <tr class="sortbottom"><th colspan="2">Totals (2 NOCs)</th><td>1</td><td>0</td><td>0</td><td>1</td></tr>
        </table>
        """
        with patch("src.scrape_medals.LOGGER.warning") as warning:
            parsed = parse_page(html, META[2024])
        assert len(parsed) == 1
        assert any(
            "parsed %d rows but Totals row says %d NOCs" in str(call.args[0])
            and call.args[1:3] == (2024, 1)
            for call in warning.call_args_list
        )

    @pytest.mark.parametrize(
        "html",
        [
            b"<html><body></body></html>",
            b"<table><tr><td>no wikitable</td></tr></table>",
            b"<table class='wikitable'><tr><th>Country</th><th>Capital</th></tr></table>",
        ],
    )
    def test_malformed_or_non_medal_pages_return_empty_schema(self, html):
        parsed = parse_page(html, META[2024])
        assert parsed.empty
        assert list(parsed.columns) == PARSED_COLUMNS


class TestCacheBehaviour:
    def test_offline_reads_cache_without_http(self, tmp_path):
        from src.scrape_medals import fetch_page

        cached_html = b"<html>cached</html>"
        (tmp_path / "2024_medal_table.html").write_bytes(cached_html)
        with patch("src.scrape_medals._cache_dir", return_value=tmp_path):
            with patch("src.scrape_medals.requests.get") as get:
                body, source = fetch_page("https://example.com", 2024, offline=True)
        assert (body, source) == (cached_html, "cache")
        get.assert_not_called()

    def test_offline_without_cache_raises(self, tmp_path):
        from src.scrape_medals import fetch_page

        with patch("src.scrape_medals._cache_dir", return_value=tmp_path):
            with pytest.raises(FileNotFoundError):
                fetch_page("https://example.com", 9999, offline=True)

    def test_missing_cache_without_download_flag_raises(self, tmp_path):
        from src.scrape_medals import fetch_page

        with patch("src.scrape_medals._cache_dir", return_value=tmp_path):
            with pytest.raises(RuntimeError, match="download"):
                fetch_page("https://example.com", 9999)

    def test_cache_helpers(self, tmp_path):
        (tmp_path / "2024_medal_table.html").write_bytes(b"html")
        with patch("src.scrape_medals._cache_dir", return_value=tmp_path):
            assert cache_path(2024).name == "2024_medal_table.html"
            assert is_cached(2024)
            assert not is_cached(1900)


class TestGamesIndexFiltering:
    def test_excludes_cancelled_and_intercalated_games(self):
        years = set(load_games_index()["games_year"])
        assert not {1906, 1916, 1940, 1944}.intersection(years)

    def test_tokyo_games_year_and_held_year(self):
        tokyo = load_games_index().set_index("games_year").loc[2020]
        assert int(tokyo["held_year"]) == 2021


class TestScrapeStageOffline:
    def test_writes_per_games_parsed_files_and_failure_report(self, tmp_path):
        from src import config as config_module

        old_root = config_module.PROJECT_ROOT
        games = pd.read_csv(old_root / "data" / "interim" / "games_index.csv")
        games = games.loc[games["games_year"].isin([1964, 2020, 2024])]
        interim = tmp_path / "data" / "interim"
        cache = tmp_path / "data" / "raw" / "wikipedia"
        interim.mkdir(parents=True)
        cache.mkdir(parents=True)
        games.to_csv(interim / "games_index.csv", index=False)
        for year in (1964, 2020, 2024):
            (cache / f"{year}_medal_table.html").write_bytes(_load_fixture(year))

        with patch("src.scrape_medals.PROJECT_ROOT", tmp_path), \
             patch("src.scrape_medals._cache_dir", return_value=cache):
            scrape_stage(offline=True)

        for year in (1964, 2020, 2024):
            frame = pd.read_csv(interim / "medals_parsed" / f"games_{year}.csv", dtype=str)
            assert not frame.empty
            assert list(frame.columns) == PARSED_COLUMNS
        failures = pd.read_csv(tmp_path / "data" / "rejected" / "scrape_failures.csv")
        assert failures.empty
        report = (tmp_path / "reports" / "scraping_report.md").read_text(encoding="utf-8")
        assert "| type1 |" in report
        assert "| type2 |" in report
        assert "| Live requests this run | 0 |" in report
        assert not (interim / "medals_stacked.csv").exists()


WIKI_ARTICLE = "https://en.wikipedia.org/wiki/2024_Summer_Olympics_medal_table"
WIKI_ARTICLE_2 = "https://en.wikipedia.org/wiki/2020_Summer_Olympics_medal_table"
ALLOW_ALL = "User-agent: *\nAllow: /\n"
DISALLOW_ALL = "User-agent: *\nDisallow: /\n"


class TestRobotsChecker:
    def test_allowed_and_disallowed_urls(self):
        checker = _RobotsChecker()
        with patch("requests.get", return_value=_ok_response(ALLOW_ALL)):
            checker.check(WIKI_ARTICLE, "TestBot/1.0")
        checker = _RobotsChecker()
        with patch("requests.get", return_value=_ok_response(DISALLOW_ALL)):
            with pytest.raises(RobotsDisallowedError):
                checker.check(WIKI_ARTICLE, "TestBot/1.0")

    def test_network_failure_is_fail_safe_and_cached(self):
        checker = _RobotsChecker()
        with patch("requests.get", side_effect=requests.ConnectionError("refused")):
            with pytest.raises(RobotsError):
                checker.check(WIKI_ARTICLE, "TestBot/1.0")
        with patch("requests.get") as get:
            with pytest.raises(RobotsError):
                checker.check(WIKI_ARTICLE_2, "TestBot/1.0")
        get.assert_not_called()

    def test_fetch_live_checks_robots_before_article_and_counts_request(self):
        import src.scrape_medals as scraper

        order: list[str] = []
        response = MagicMock(content=b"<html/>")
        response.raise_for_status = lambda: None
        with patch.object(scraper._robots_checker, "check", side_effect=lambda *a, **k: order.append("robots")), \
             patch("src.scrape_medals.requests.get", side_effect=lambda *a, **k: (order.append("article") or response)), \
             patch("src.scrape_medals.time.sleep"):
            scraper.LIVE_REQUESTS_THIS_RUN = 0
            _fetch_live(WIKI_ARTICLE, "TestBot/1.0", delay=0)
        assert order == ["robots", "article"]
        assert scraper.LIVE_REQUESTS_THIS_RUN == 1

    def test_fetch_live_does_not_download_when_robots_disallows(self):
        with patch("src.scrape_medals._robots_checker") as checker, \
             patch("src.scrape_medals.requests.get") as get:
            checker.check.side_effect = RobotsDisallowedError("blocked")
            with pytest.raises(RobotsDisallowedError):
                _fetch_live(WIKI_ARTICLE, "TestBot/1.0", delay=0)
        get.assert_not_called()
