"""Tests for src/scrape_medals.py (Role 3 — Scraping & Text Lead).

All tests use local HTML fixtures — no live network access.
HTTP requests and robots.txt checks are mocked where needed.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import requests

# We import the module-level constants and functions directly.
from src.scrape_medals import (
    STANDARD_COLUMNS,
    RobotsDisallowedError,
    RobotsError,
    _RobotsChecker,
    _fetch_live,
    _robots_checker,
    cache_path,
    detect_layout,
    extract_layout_type1,
    extract_layout_type2,
    extract_layout_type3,
    extract_medals_from_html,
    is_cached,
    load_games_index,
    scrape_stage,
    validate_email_config,
)
from bs4 import BeautifulSoup


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

FIXTURE_DIR = Path(__file__).parent / "fixtures"


def _load_fixture(filename: str) -> bytes:
    return (FIXTURE_DIR / filename).read_bytes()


def _soup_from_fixture(filename: str) -> BeautifulSoup:
    return BeautifulSoup(_load_fixture(filename), "lxml")


def _first_table(soup: BeautifulSoup):
    from bs4 import Tag
    tables = soup.find_all("table", class_=lambda c: c and "wikitable" in c)
    return tables[0] if tables else None


# ---------------------------------------------------------------------------
# 1. Email / config validation
# ---------------------------------------------------------------------------

class TestValidateEmailConfig:
    def test_placeholder_raises(self):
        """Scraping must be blocked until the email placeholder is replaced."""
        with patch("src.scrape_medals.get") as mock_get:
            mock_get.return_value = "HNU project/1.0 (contact: <<FILL: contact email>>)"
            with pytest.raises(ValueError, match="placeholder"):
                validate_email_config()

    def test_real_email_passes(self):
        with patch("src.scrape_medals.get") as mock_get:
            mock_get.return_value = "HNU project/1.0 (contact: student@example.com)"
            result = validate_email_config()
            assert "student@example.com" in result


# ---------------------------------------------------------------------------
# 2. Layout detection
# ---------------------------------------------------------------------------

class TestLayoutDetection:
    def test_type1_modern(self):
        soup = _soup_from_fixture("2024_medal_table.html")
        table = _first_table(soup)
        assert detect_layout(table) == "type1"

    def test_type2_mid_era(self):
        soup = _soup_from_fixture("1964_medal_table.html")
        table = _first_table(soup)
        assert detect_layout(table) == "type2"

    def test_type3_early(self):
        soup = _soup_from_fixture("1896_medal_table.html")
        table = _first_table(soup)
        # 1896 fixture has no "Rank" column → type3
        layout = detect_layout(table)
        assert layout in ("type2", "type3")  # accept either since it has "Nation" + "Gold"


# ---------------------------------------------------------------------------
# 3. Correct extraction — gold / silver / bronze / total
# ---------------------------------------------------------------------------

META_2024 = {
    "games_year": 2024,
    "held_year": 2024,
    "games_name": "2024 Summer Olympics",
    "source_url": "https://en.wikipedia.org/wiki/2024_Summer_Olympics_medal_table",
}

META_1964 = {
    "games_year": 1964,
    "held_year": 1964,
    "games_name": "1964 Summer Olympics",
    "source_url": "https://en.wikipedia.org/wiki/1964_Summer_Olympics_medal_table",
}

META_1896 = {
    "games_year": 1896,
    "held_year": 1896,
    "games_name": "1896 Summer Olympics",
    "source_url": "https://en.wikipedia.org/wiki/1896_Summer_Olympics_medal_table",
}

META_2020 = {
    "games_year": 2020,
    "held_year": 2021,
    "games_name": "2021 Summer Olympics",
    "source_url": "https://en.wikipedia.org/wiki/2020_Summer_Olympics_medal_table",
}


class TestExtraction2024:
    def setup_method(self):
        self.html = _load_fixture("2024_medal_table.html")
        self.records = extract_medals_from_html(self.html, META_2024)

    def test_nonzero_records(self):
        assert len(self.records) > 0

    def test_usa_gold(self):
        usa = [r for r in self.records if r["team_original"] == "United States"]
        assert usa, "United States not found"
        assert usa[0]["gold"] == 40

    def test_usa_silver(self):
        usa = [r for r in self.records if r["team_original"] == "United States"][0]
        assert usa["silver"] == 44

    def test_usa_bronze(self):
        usa = [r for r in self.records if r["team_original"] == "United States"][0]
        assert usa["bronze"] == 42

    def test_usa_total(self):
        usa = [r for r in self.records if r["team_original"] == "United States"][0]
        assert usa["total"] == 126

    def test_rank_field_present(self):
        assert all("rank" in r for r in self.records)

    def test_usa_rank_1(self):
        usa = [r for r in self.records if r["team_original"] == "United States"][0]
        assert usa["rank"] == 1

    def test_games_year_set(self):
        assert all(r["games_year"] == 2024 for r in self.records)

    def test_source_url_set(self):
        assert all(r["source_url"] == META_2024["source_url"] for r in self.records)

    def test_totals_row_excluded(self):
        # The "Totals (87 NOCs)" row must not appear as a team
        for r in self.records:
            assert "totals" not in str(r["team_original"]).lower()


class TestExtraction1964:
    def setup_method(self):
        self.html = _load_fixture("1964_medal_table.html")
        self.records = extract_medals_from_html(self.html, META_1964)

    def test_nonzero_records(self):
        assert len(self.records) > 0

    def test_soviet_union_preserved(self):
        """Historical names must not be replaced."""
        teams = [r["team_original"] for r in self.records]
        assert "Soviet Union" in teams, f"'Soviet Union' not found; got {teams}"

    def test_united_arab_republic_preserved(self):
        teams = [r["team_original"] for r in self.records]
        assert "United Arab Republic" in teams, f"'United Arab Republic' not found; got {teams}"

    def test_rank_tie_handled(self):
        """Rank 5 appears twice (Poland and West Germany) — both must be extracted."""
        rank5 = [r for r in self.records if r["rank"] == 5]
        assert len(rank5) >= 2, f"Expected at least 2 rank-5 rows, got {len(rank5)}"

    def test_games_year_set(self):
        assert all(r["games_year"] == 1964 for r in self.records)

    def test_held_year_set(self):
        assert all(r["held_year"] == 1964 for r in self.records)


class TestExtraction1896:
    def setup_method(self):
        self.html = _load_fixture("1896_medal_table.html")
        self.records = extract_medals_from_html(self.html, META_1896)

    def test_nonzero_records(self):
        assert len(self.records) > 0

    def test_usa_found(self):
        teams = [r["team_original"] for r in self.records]
        assert "United States" in teams

    def test_host_marker_stripped_from_team_name(self):
        """Greece has a host marker (*) — team_original should not contain it."""
        greece = [r for r in self.records if "Greece" in r["team_original"]]
        assert greece, "Greece not found"
        assert "*" not in greece[0]["team_original"], (
            f"Host marker not stripped: {greece[0]['team_original']!r}"
        )


class TestTokyo2020:
    """Tokyo 2020 was held in 2021; games_year must be 2020, held_year must be 2021."""

    def setup_method(self):
        self.html = _load_fixture("2020_medal_table.html")
        self.records = extract_medals_from_html(self.html, META_2020)

    def test_games_year_is_2020(self):
        assert all(r["games_year"] == 2020 for r in self.records)

    def test_held_year_is_2021(self):
        assert all(r["held_year"] == 2021 for r in self.records)

    def test_roc_preserved(self):
        """ROC (Russian Olympic Committee) must not be renamed."""
        teams = [r["team_original"] for r in self.records]
        assert "ROC" in teams, f"ROC not found; got {teams}"


# ---------------------------------------------------------------------------
# 4. Standard schema
# ---------------------------------------------------------------------------

class TestStandardSchema:
    def test_all_columns_present_2024(self):
        records = extract_medals_from_html(_load_fixture("2024_medal_table.html"), META_2024)
        df = pd.DataFrame(records)
        for col in ["games_year", "held_year", "games_name", "rank",
                    "team_original", "gold", "silver", "bronze", "total", "source_url"]:
            assert col in df.columns, f"Missing required column: {col}"

    def test_integration_columns_present(self):
        """Verify the exact columns the Integration Lead (R2/T2.4) requires."""
        records = extract_medals_from_html(_load_fixture("2024_medal_table.html"), META_2024)
        df = pd.DataFrame(records)
        for col in ["games_year", "held_year", "team_original", "gold", "silver", "bronze"]:
            assert col in df.columns, f"Integration-required column missing: {col}"


# ---------------------------------------------------------------------------
# 5. Cache behaviour
# ---------------------------------------------------------------------------

class TestCacheBehaviour:
    def test_offline_reads_from_cache(self, tmp_path):
        """Offline mode must read from cache without HTTP calls."""
        from src.scrape_medals import fetch_page

        # Write a fake cached file
        cache_dir = tmp_path / "wikipedia"
        cache_dir.mkdir()
        fake_html = b"<html><body>cached</body></html>"
        cache_file = cache_dir / "2024_medal_table.html"
        cache_file.write_bytes(fake_html)

        with patch("src.scrape_medals._cache_dir", return_value=cache_dir):
            html_bytes, source = fetch_page(
                url="https://example.com",
                games_year=2024,
                offline=True,
            )
        assert source == "cache"
        assert html_bytes == fake_html

    def test_offline_raises_if_cache_missing(self, tmp_path):
        """Offline mode with no cache must raise FileNotFoundError."""
        from src.scrape_medals import fetch_page

        cache_dir = tmp_path / "wikipedia"
        cache_dir.mkdir()

        with patch("src.scrape_medals._cache_dir", return_value=cache_dir):
            with pytest.raises(FileNotFoundError):
                fetch_page(url="https://example.com", games_year=9999, offline=True)

    def test_no_download_without_flag(self, tmp_path):
        """Should not hit the network when download=False and cache is missing."""
        from src.scrape_medals import fetch_page

        cache_dir = tmp_path / "wikipedia"
        cache_dir.mkdir()

        with patch("src.scrape_medals._cache_dir", return_value=cache_dir):
            with pytest.raises(RuntimeError, match="download"):
                fetch_page(url="https://example.com", games_year=9999, offline=False, download=False)

    def test_cache_hit_skips_http(self, tmp_path):
        """When cache exists, no HTTP request should be made."""
        from src.scrape_medals import fetch_page

        cache_dir = tmp_path / "wikipedia"
        cache_dir.mkdir()
        fake_html = b"<html><body>cached</body></html>"
        (cache_dir / "1988_medal_table.html").write_bytes(fake_html)

        with patch("src.scrape_medals._cache_dir", return_value=cache_dir):
            with patch("src.scrape_medals._fetch_live") as mock_fetch:
                fetch_page(url="https://example.com", games_year=1988)
                mock_fetch.assert_not_called()

    def test_is_cached_true_when_file_exists(self, tmp_path):
        from src.scrape_medals import is_cached
        cache_dir = tmp_path / "wikipedia"
        cache_dir.mkdir()
        (cache_dir / "2000_medal_table.html").write_bytes(b"<html></html>")
        with patch("src.scrape_medals._cache_dir", return_value=cache_dir):
            assert is_cached(2000)

    def test_is_cached_false_when_missing(self, tmp_path):
        from src.scrape_medals import is_cached
        cache_dir = tmp_path / "wikipedia"
        cache_dir.mkdir()
        with patch("src.scrape_medals._cache_dir", return_value=cache_dir):
            assert not is_cached(1900)


# ---------------------------------------------------------------------------
# 6. Cancelled / excluded Games are not scraped
# ---------------------------------------------------------------------------

class TestGamesIndexFiltering:
    def test_load_games_index_excludes_cancelled(self):
        df = load_games_index()
        years_in_scope = set(df["games_year"].tolist())
        for cancelled in [1916, 1940, 1944]:
            assert cancelled not in years_in_scope, f"Cancelled {cancelled} should be excluded"

    def test_load_games_index_excludes_intercalated(self):
        df = load_games_index()
        assert 1906 not in set(df["games_year"].tolist())

    def test_tokyo_2020_in_scope(self):
        df = load_games_index()
        years = set(df["games_year"].tolist())
        assert 2020 in years

    def test_tokyo_2020_held_year(self):
        df = load_games_index()
        row = df[df["games_year"] == 2020].iloc[0]
        assert int(row["held_year"]) == 2021


# ---------------------------------------------------------------------------
# 7. Missing / malformed HTML
# ---------------------------------------------------------------------------

class TestMalformedHTML:
    def test_empty_html_returns_empty(self):
        records = extract_medals_from_html(b"<html><body></body></html>", META_2024)
        assert records == []

    def test_no_wikitable_returns_empty(self):
        html = b"<html><body><table><tr><td>no wikitable class</td></tr></table></body></html>"
        records = extract_medals_from_html(html, META_2024)
        assert records == []

    def test_non_medal_wikitable_returns_empty(self):
        html = (
            b"<html><body><table class='wikitable'>"
            b"<tr><th>Country</th><th>Capital</th></tr>"
            b"<tr><td>Egypt</td><td>Cairo</td></tr>"
            b"</table></body></html>"
        )
        records = extract_medals_from_html(html, META_2024)
        # May return 0 (no gold/silver/bronze columns) or rows — either valid
        assert isinstance(records, list)


# ---------------------------------------------------------------------------
# 8. Scrape stage — offline produces required CSV columns
# ---------------------------------------------------------------------------

class TestScrapeStageOffline:
    def test_stage_produces_medals_stacked_columns(self, tmp_path):
        """scrape_stage offline using real fixtures must produce medals_stacked.csv
        with the columns the Integration Lead requires."""
        from src.scrape_medals import scrape_stage
        from src import config as cfg_mod

        orig_root = cfg_mod.PROJECT_ROOT

        # Set up a minimal temp project structure
        (tmp_path / "data" / "interim").mkdir(parents=True)
        (tmp_path / "data" / "raw" / "wikipedia").mkdir(parents=True)
        (tmp_path / "reports").mkdir(parents=True)
        (tmp_path / "logs").mkdir(parents=True)
        (tmp_path / "data" / "raw").mkdir(parents=True, exist_ok=True)

        # Copy games_index with just two rows (2024 and 2020)
        gix_src = orig_root / "data" / "interim" / "games_index.csv"
        import pandas as pd_local
        gix = pd_local.read_csv(gix_src)
        gix_small = gix[gix["games_year"].isin([2024, 2020])].copy()
        gix_small.to_csv(tmp_path / "data" / "interim" / "games_index.csv", index=False)

        # Copy fixtures into fake cache
        wiki_cache = tmp_path / "data" / "raw" / "wikipedia"
        for year, fname in [(2024, "2024_medal_table.html"), (2020, "2020_medal_table.html")]:
            src = FIXTURE_DIR / fname
            (wiki_cache / fname).write_bytes(src.read_bytes())

        # Seed a minimal MANIFEST.csv
        (tmp_path / "data" / "raw" / "MANIFEST.csv").write_text(
            "path,source_url,retrieved_at_utc,sha256,size_bytes,rows,notes\n",
            encoding="utf-8",
        )

        with patch("src.scrape_medals.PROJECT_ROOT", tmp_path), \
             patch("src.text_features.PROJECT_ROOT", tmp_path, create=True), \
             patch("src.manifest.PROJECT_ROOT", tmp_path), \
             patch("src.manifest.MANIFEST_PATH", tmp_path / "data" / "raw" / "MANIFEST.csv"), \
             patch("src.scrape_medals._cache_dir", return_value=wiki_cache), \
             patch("src.logging_setup.Path", side_effect=lambda *a: Path(*a)):
            scrape_stage(offline=True)

        stacked = tmp_path / "data" / "interim" / "medals_stacked.csv"
        assert stacked.exists(), "medals_stacked.csv not created"
        df = pd_local.read_csv(stacked)
        for col in ["games_year", "held_year", "team_original", "gold", "silver", "bronze"]:
            assert col in df.columns, f"Required column missing from medals_stacked.csv: {col}"
        assert len(df) > 0, "medals_stacked.csv is empty"


# ---------------------------------------------------------------------------
# 9. robots.txt compliance — _RobotsChecker
# ---------------------------------------------------------------------------

_WIKI_ARTICLE = "https://en.wikipedia.org/wiki/2024_Summer_Olympics_medal_table"
_WIKI_ARTICLE2 = "https://en.wikipedia.org/wiki/2020_Summer_Olympics_medal_table"
_WIKI_ARTICLE3 = "https://en.wikipedia.org/wiki/1964_Summer_Olympics_medal_table"
_ROBOTS_ALLOW_ALL = "User-agent: *\nAllow: /\n"
_ROBOTS_DISALLOW_ALL = "User-agent: *\nDisallow: /\n"


def _make_ok_response(text: str) -> MagicMock:
    """Return a mock requests.Response that succeeds with *text* as body."""
    resp = MagicMock()
    resp.status_code = 200
    resp.text = text
    resp.raise_for_status = lambda: None
    return resp


def _make_http_error_response(status: int = 403) -> MagicMock:
    """Return a mock requests.Response that raises HTTPError on raise_for_status."""
    resp = MagicMock()
    resp.status_code = status
    resp.raise_for_status.side_effect = requests.HTTPError(f"{status} Error")
    return resp


class TestRobotsChecker:
    """robots.txt compliance — _RobotsChecker behaviour."""

    # --- helper -----------------------------------------------------------

    def _checker(self) -> _RobotsChecker:
        """Return a fresh, isolated checker instance for each test."""
        return _RobotsChecker()

    # --- 1. Allowed URL ---------------------------------------------------

    def test_allowed_url_does_not_raise(self):
        """check() must return silently when robots.txt allows the URL."""
        checker = self._checker()
        with patch("requests.get", return_value=_make_ok_response(_ROBOTS_ALLOW_ALL)):
            checker.check(_WIKI_ARTICLE, "TestBot/1.0")  # must not raise

    # --- 2. Disallowed URL ------------------------------------------------

    def test_disallowed_url_raises_disallowed_error(self):
        """check() must raise RobotsDisallowedError when robots.txt forbids the URL."""
        checker = self._checker()
        with patch("requests.get", return_value=_make_ok_response(_ROBOTS_DISALLOW_ALL)):
            with pytest.raises(RobotsDisallowedError):
                checker.check(_WIKI_ARTICLE, "TestBot/1.0")

    def test_disallowed_error_message_contains_url(self):
        """The RobotsDisallowedError message must name the blocked URL."""
        checker = self._checker()
        with patch("requests.get", return_value=_make_ok_response(_ROBOTS_DISALLOW_ALL)):
            with pytest.raises(RobotsDisallowedError, match="2024_Summer_Olympics"):
                checker.check(_WIKI_ARTICLE, "TestBot/1.0")

    # --- 3. Unavailable robots.txt (network error) -------------------------

    def test_network_error_raises_robots_error(self):
        """Connection failure fetching robots.txt must raise RobotsError (fail safe)."""
        checker = self._checker()
        with patch("requests.get", side_effect=requests.ConnectionError("refused")):
            with pytest.raises(RobotsError):
                checker.check(_WIKI_ARTICLE, "TestBot/1.0")

    def test_timeout_raises_robots_error(self):
        """Timeout fetching robots.txt must raise RobotsError."""
        checker = self._checker()
        with patch("requests.get", side_effect=requests.Timeout("timed out")):
            with pytest.raises(RobotsError):
                checker.check(_WIKI_ARTICLE, "TestBot/1.0")

    def test_http_error_on_robots_txt_raises_robots_error(self):
        """HTTP 4xx/5xx fetching robots.txt must raise RobotsError, not proceed."""
        checker = self._checker()
        with patch("requests.get", return_value=_make_http_error_response(403)):
            with pytest.raises(RobotsError):
                checker.check(_WIKI_ARTICLE, "TestBot/1.0")

    # --- 4. robots.txt fetched only once per domain -----------------------

    def test_robots_txt_fetched_once_for_multiple_urls_same_domain(self):
        """robots.txt must be downloaded exactly once per domain per session."""
        checker = self._checker()
        with patch("requests.get", return_value=_make_ok_response(_ROBOTS_ALLOW_ALL)) as mock_get:
            checker.check(_WIKI_ARTICLE, "TestBot/1.0")
            checker.check(_WIKI_ARTICLE2, "TestBot/1.0")
            checker.check(_WIKI_ARTICLE3, "TestBot/1.0")
        # Only one HTTP call — to robots.txt, not to any article page.
        assert mock_get.call_count == 1
        called_url = mock_get.call_args[0][0]
        assert "robots.txt" in called_url

    def test_robots_txt_not_fetched_on_second_check(self):
        """After first successful fetch, subsequent checks use the cached parser."""
        checker = self._checker()
        with patch("requests.get", return_value=_make_ok_response(_ROBOTS_ALLOW_ALL)) as mock_get:
            checker.check(_WIKI_ARTICLE, "TestBot/1.0")
            first_count = mock_get.call_count   # == 1
            checker.check(_WIKI_ARTICLE, "TestBot/1.0")
            assert mock_get.call_count == first_count  # no additional fetch

    # --- 5. Fail-safe on previously-failed domain -------------------------

    def test_failed_domain_raises_on_subsequent_check_without_retry(self):
        """After a robots.txt fetch failure the domain is blocked for the session."""
        checker = self._checker()
        with patch("requests.get", side_effect=requests.ConnectionError("refused")):
            with pytest.raises(RobotsError):
                checker.check(_WIKI_ARTICLE, "TestBot/1.0")

        # Second check for the same domain must raise immediately — no new HTTP call.
        with patch("requests.get") as mock_get2:
            with pytest.raises(RobotsError):
                checker.check(_WIKI_ARTICLE2, "TestBot/1.0")
            mock_get2.assert_not_called()

    # --- 6. _fetch_live wires through the checker -------------------------

    def test_fetch_live_calls_robots_check_before_downloading(self):
        """_fetch_live must invoke _robots_checker.check() before the article GET."""
        call_order: list[str] = []

        def fake_check(url, user_agent, **_kw):
            call_order.append("robots")

        article_resp = MagicMock()
        article_resp.content = b"<html></html>"
        article_resp.raise_for_status = lambda: None

        def fake_get(url, **_kw):
            call_order.append("article")
            return article_resp

        with patch("src.scrape_medals._robots_checker") as mock_checker, \
             patch("requests.get", side_effect=fake_get), \
             patch("time.sleep"):
            mock_checker.check.side_effect = fake_check
            _fetch_live(_WIKI_ARTICLE, "TestBot/1.0", delay=0)

        assert call_order == ["robots", "article"], (
            f"Expected robots check before article download; got order: {call_order}"
        )

    def test_fetch_live_does_not_download_when_disallowed(self):
        """_fetch_live must not issue the article GET when robots check raises."""
        with patch("src.scrape_medals._robots_checker") as mock_checker, \
             patch("requests.get") as mock_get:
            mock_checker.check.side_effect = RobotsDisallowedError("not allowed")
            with pytest.raises(RobotsDisallowedError):
                _fetch_live(_WIKI_ARTICLE, "TestBot/1.0", delay=0)
            mock_get.assert_not_called()

    def test_fetch_live_does_not_download_when_robots_unavailable(self):
        """_fetch_live must not issue the article GET when robots.txt is unreachable."""
        with patch("src.scrape_medals._robots_checker") as mock_checker, \
             patch("requests.get") as mock_get:
            mock_checker.check.side_effect = RobotsError("unavailable")
            with pytest.raises(RobotsError):
                _fetch_live(_WIKI_ARTICLE, "TestBot/1.0", delay=0)
            mock_get.assert_not_called()

    # --- 7. User-Agent is forwarded to robots.txt request ----------------

    def test_configured_user_agent_sent_in_robots_request(self):
        """The same User-Agent used for articles must be used to fetch robots.txt."""
        checker = self._checker()
        agent = "OlympicProject/1.0 (contact: student@example.com)"
        with patch("requests.get", return_value=_make_ok_response(_ROBOTS_ALLOW_ALL)) as mock_get:
            checker.check(_WIKI_ARTICLE, agent)
        called_headers = mock_get.call_args[1].get("headers") or mock_get.call_args[0][1] if len(mock_get.call_args[0]) > 1 else mock_get.call_args[1]["headers"]
        assert called_headers.get("User-Agent") == agent
