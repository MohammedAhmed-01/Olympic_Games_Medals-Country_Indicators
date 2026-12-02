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
    UnknownLayoutError,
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
    year: {
        "games_year": year,
        "url": f"https://en.wikipedia.org/wiki/{year}_Summer_Olympics_medal_table",
    }
    for year in (1896, 1964, 2020, 2024)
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
    def test_detects_layout_from_headers(self, year, expected_layout):
        soup = BeautifulSoup(_load_fixture(year), "lxml")
        table = soup.find("table", class_="wikitable")
        assert table is not None
        assert detect_layout(table) == expected_layout

    @pytest.mark.parametrize("year", [1896, 1964, 2020, 2024])
    def test_all_layouts_return_exact_schema(self, year):
        parsed = parse_page(_load_fixture(year), META[year])
        assert list(parsed.columns) == PARSED_COLUMNS
        assert set(parsed["source_layout"]) == {detect_layout(
            BeautifulSoup(_load_fixture(year), "lxml").find("table", class_="wikitable")
        )}

    def test_2024_text_values_and_explicit_noc_codes(self):
        parsed = parse_page(_load_fixture(2024), META[2024])
        usa = parsed.loc[parsed["team_text_clean"] == "United States"].iloc[0]
        assert usa["gold"] == "40"
        assert usa["silver"] == "44"
        assert usa["bronze"] == "42"
        assert usa["total_raw"] == "126"
        assert usa["rank_raw"] == "1"
        assert isinstance(usa["gold"], str)
        assert usa["team_raw"] == "United States (USA)"
        assert usa["noc_code"] == "USA"
        assert set(parsed["noc_code"]) == {"USA", "CHN", "GBR", "AUS", "FRA", "EGY", "KEN"}

    def test_historical_teams_get_year_aware_codes_from_crosswalk(self):
        parsed_1896 = parse_page(_load_fixture(1896), META[1896])
        greece = parsed_1896.loc[parsed_1896["team_text_clean"] == "Greece"].iloc[0]
        assert greece["noc_code"] == "GRE"

        historical = parse_page(_load_fixture(1964), META[1964])
        assert {"Soviet Union", "United Arab Republic"}.issubset(
            set(historical["team_text_clean"])
        )
        japan = historical.loc[historical["team_text_clean"] == "Japan"].iloc[0]
        soviet_union = historical.loc[historical["team_text_clean"] == "Soviet Union"].iloc[0]
        united_arab_republic = historical.loc[
            historical["team_text_clean"] == "United Arab Republic"
        ].iloc[0]
        assert japan["noc_code"] == "JPN"
        assert soviet_union["noc_code"] == "URS"
        assert united_arab_republic["noc_code"] == "UAR"

    def test_plain_team_cell_uses_year_aware_crosswalk(self):
        html = b"""<table class='wikitable'>
        <tr><th>Rank</th><th>Nation</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr>
        <tr><td>1</td><td>Soviet Union</td><td>1</td><td>0</td><td>0</td></tr>
        </table>"""
        parsed = parse_page(html, META[1964])
        assert parsed.iloc[0]["team_raw"] == "Soviet Union"
        assert parsed.iloc[0]["noc_code"] == "URS"

    def test_2020_roc_and_egypt_codes_are_explicit(self):
        parsed = parse_page(_load_fixture(2020), META[2020])
        roc = parsed.loc[parsed["team_text_clean"] == "ROC"].iloc[0]
        egypt = parsed.loc[parsed["team_text_clean"] == "Egypt"].iloc[0]
        assert roc["noc_code"] == "ROC"
        assert egypt["noc_code"] == "EGY"

    @pytest.mark.parametrize(
        "year,team",
        [(1896, "Greece"), (1964, "Japan"), (2024, "France")],
    )
    def test_host_markers_are_flagged(self, year, team):
        parsed = parse_page(_load_fixture(year), META[year])
        row = parsed.loc[parsed["team_text_clean"] == team].iloc[0]
        assert bool(row["host_flag"])

    def test_total_is_empty_when_source_has_no_total_column(self):
        html = b"""<table class='wikitable'>
        <tr><th>Rank</th><th>Team (NOC)</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr>
        <tr><td>1</td><td>Egypt (EGY)</td><td>1</td><td>0</td><td>0</td></tr>
        </table>"""
        parsed = parse_page(html, META[2024])
        assert parsed.iloc[0]["total_raw"] == ""

    def test_missing_medal_heading_uses_logged_positional_fallback(self):
        html = b"""<table class='wikitable'>
        <tr><th>Rank</th><th>Team (NOC)</th><th>Gold</th><th>Silver</th><th>Prize</th></tr>
        <tr><td>1</td><td>Egypt (EGY)</td><td>1</td><td>0</td><td>0</td></tr>
        </table>"""
        with patch("src.scrape_medals.LOGGER.warning") as warning:
            parsed = parse_page(html, META[2024])
        assert parsed.iloc[0]["bronze"] == "0"
        assert any("header missing" in str(call.args[0]) for call in warning.call_args_list)

    def test_rank_is_empty_when_source_has_no_rank_column(self):
        parsed = parse_page(_load_fixture(1896), META[1896])
        assert parsed["rank_raw"].eq("").all()

    def test_totals_row_is_excluded_and_counts_are_compared(self):
        html = b"""
        <table class="wikitable sortable">
          <tr><th>Rank</th><th>NOC</th><th>Gold</th><th>Silver</th><th>Bronze</th><th>Total</th></tr>
          <tr><td>1</td><th>Egypt (EGY)</th><td>1</td><td>0</td><td>0</td><td>1</td></tr>
          <tr class="sortbottom"><th colspan="2">Totals (1 NOCs)</th><td>1</td><td>0</td><td>0</td><td>1</td></tr>
        </table>
        """
        parsed = parse_page(html, META[2024])
        assert len(parsed) == 1
        assert parsed.iloc[0]["gold"] == "1"

    def test_mismatch_logs_row_and_medal_sum_differences(self):
        import src.scrape_medals as scraper

        html = b"""
        <table class="wikitable">
          <tr><th>Rank</th><th>NOC</th><th>Gold</th><th>Silver</th><th>Bronze</th><th>Total</th></tr>
          <tr><td>1</td><th>Egypt (EGY)</th><td>1</td><td>0</td><td>0</td><td>1</td></tr>
          <tr class="sortbottom"><th colspan="2">Totals (2 NOCs)</th><td>2</td><td>0</td><td>0</td><td>2</td></tr>
        </table>
        """
        scraper.TOTALS_DISCREPANCIES.clear()
        with patch("src.scrape_medals.LOGGER.warning") as warning:
            parse_page(html, META[2024])
        assert scraper.TOTALS_DISCREPANCIES
        assert any("totals-row mismatch" in str(call.args[0]) for call in warning.call_args_list)

    def test_unknown_layout_is_not_treated_as_rankless(self):
        html = b"""<table class='wikitable'>
        <tr><th>Rank</th><th>Country</th><th>Gold</th><th>Silver</th><th>Bronze</th></tr>
        <tr><td>1</td><td>Egypt</td><td>1</td><td>0</td><td>0</td></tr>
        </table>"""
        assert detect_layout(BeautifulSoup(html, "lxml").find("table")) == "unknown"
        with pytest.raises(UnknownLayoutError):
            parse_page(html, META[2024])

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
    def _write_inputs(self, root: Path, years: list[int], cached_years: tuple[int, ...]):
        project_root = __import__("src.config", fromlist=["PROJECT_ROOT"]).PROJECT_ROOT
        games = pd.read_csv(project_root / "data" / "interim" / "games_index.csv")
        games = games.loc[games["games_year"].isin(years)]
        interim = root / "data" / "interim"
        cache = root / "data" / "raw" / "wikipedia"
        interim.mkdir(parents=True)
        cache.mkdir(parents=True)
        games.to_csv(interim / "games_index.csv", index=False)
        for year in cached_years:
            (cache / f"{year}_medal_table.html").write_bytes(_load_fixture(year))
        return interim, cache, games

    def test_writes_one_parsed_file_per_page_and_exact_failures(self, tmp_path):
        interim, cache, games = self._write_inputs(
            tmp_path, [1896, 1964, 2020, 2024], (1896, 1964, 2020, 2024)
        )
        with patch("src.scrape_medals.PROJECT_ROOT", tmp_path), \
             patch("src.scrape_medals._cache_dir", return_value=cache):
            scrape_stage(offline=True)

        for year in (1896, 1964, 2020, 2024):
            frame = pd.read_csv(interim / "medals_parsed" / f"games_{year}.csv", dtype=str)
            assert not frame.empty
            assert list(frame.columns) == PARSED_COLUMNS
        failures = pd.read_csv(tmp_path / "data" / "rejected" / "scrape_failures.csv")
        assert failures.empty
        assert list(failures.columns) == ["games_year", "url", "reject_reason"]
        report = (tmp_path / "reports" / "scraping_report.md").read_text(encoding="utf-8")
        assert "| type1 |" in report
        assert "| type2 |" in report
        assert "| type3 |" in report
        assert "| Live requests this run | 0 |" in report
        assert not (interim / "medals_stacked.csv").exists()

    def test_missing_page_is_rejected_and_other_games_continue(self, tmp_path):
        interim, cache, games = self._write_inputs(tmp_path, [2020, 2024], (2020,))
        with patch("src.scrape_medals.PROJECT_ROOT", tmp_path), \
             patch("src.scrape_medals._cache_dir", return_value=cache), \
             patch("src.scrape_medals.requests.get") as get:
            scrape_stage(offline=True)
        get.assert_not_called()
        assert (interim / "medals_parsed" / "games_2020.csv").exists()
        assert not (interim / "medals_parsed" / "games_2024.csv").exists()
        failures = pd.read_csv(tmp_path / "data" / "rejected" / "scrape_failures.csv")
        assert failures["games_year"].tolist() == [2024]
        assert failures.iloc[0]["reject_reason"]
        report = (tmp_path / "reports" / "scraping_report.md").read_text(encoding="utf-8")
        assert "| Live requests this run | 0 |" in report

    def test_second_offline_run_makes_no_http_requests(self, tmp_path):
        interim, cache, games = self._write_inputs(tmp_path, [2020], (2020,))
        with patch("src.scrape_medals.PROJECT_ROOT", tmp_path), \
             patch("src.scrape_medals._cache_dir", return_value=cache):
            scrape_stage(offline=True)
            with patch("src.scrape_medals.requests.get") as get:
                scrape_stage(offline=True)
        get.assert_not_called()
        report = (tmp_path / "reports" / "scraping_report.md").read_text(encoding="utf-8")
        assert "| Live requests this run | 0 |" in report

    def test_sample_writes_only_to_sample_paths(self, tmp_path):
        interim, cache, games = self._write_inputs(tmp_path, [2024], (2024,))
        production_parsed = interim / "medals_parsed"
        production_parsed.mkdir()
        production_file = production_parsed / "games_2024.csv"
        production_file.write_text("sentinel", encoding="utf-8")
        rejected = tmp_path / "data" / "rejected"
        rejected.mkdir(parents=True)
        production_failure = rejected / "scrape_failures.csv"
        production_failure.write_text("sentinel", encoding="utf-8")
        reports = tmp_path / "reports"
        reports.mkdir()
        production_report = reports / "scraping_report.md"
        production_report.write_text("sentinel", encoding="utf-8")

        with patch("src.scrape_medals.PROJECT_ROOT", tmp_path), \
             patch("src.scrape_medals._cache_dir", return_value=cache):
            scrape_stage(offline=True, sample_n=1)

        assert production_file.read_text(encoding="utf-8") == "sentinel"
        assert production_failure.read_text(encoding="utf-8") == "sentinel"
        assert production_report.read_text(encoding="utf-8") == "sentinel"
        assert (production_parsed / "sample" / "games_2024.csv").exists()
        assert (rejected / "sample" / "scrape_failures.csv").exists()
        assert (reports / "sample" / "scraping_report.md").exists()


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
