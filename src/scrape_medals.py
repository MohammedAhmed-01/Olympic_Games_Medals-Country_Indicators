"""Wikipedia Summer Olympics medal-table scraper (Role 3 — Scraping & Text Lead).

Responsibilities
----------------
* Ethical downloading: robots.txt, 1-second delay, descriptive User-Agent.
* Local HTML cache under data/raw/wikipedia/ — pages are never re-fetched
  when a valid cached copy exists.
* Offline execution: reads cached HTML without touching the network.
* Three extraction layouts to handle Wikipedia's historical table variations.
* Standardised output schema consumed by the Integration Lead (Role 2 / T2.4).
* Manifest registration for every cached HTML file (SHA-256 provenance).
* Config-driven: all settings come from config.yaml → scraper section.

Output files
------------
data/raw/wikipedia/{games_year}_medal_table.html   – raw cached pages (sacred)
data/interim/medals_parsed/games_{games_year}.csv  – parsed medal rows
data/rejected/scrape_failures.csv                  – pages that could not be parsed
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup, Tag

from . import manifest
from .config import PROJECT_ROOT, get
from .logging_setup import get_logger
from .text_features import (
    extract_noc_code,
    has_special_marker,
    normalize_team_name,
    strip_footnotes,
    strip_host_marker,
)


LOGGER = get_logger("scrape_medals")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PLACEHOLDER_EMAIL_MARKER = "<<FILL:"
PARSED_COLUMNS = [
    "games_year",
    "held_year",
    "games_name",
    "rank_raw",
    "team_raw",
    "team_text_clean",
    "gold",
    "silver",
    "bronze",
    "total",
    "noc_code",
    "host_flag",
    "source_url",
    "layout_type",
]

LIVE_REQUESTS_THIS_RUN = 0
TOTALS_DISCREPANCIES: list[dict[str, int]] = []


# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------

def _scraper_cfg() -> dict[str, Any]:
    return dict(get("scraper"))


def validate_email_config() -> str:
    """Return the configured User-Agent or raise ValueError if the email is a placeholder.

    This guard prevents live downloads until a real contact email is supplied in
    config.yaml under scraper.user_agent.
    """
    agent: str = str(get("scraper", "user_agent"))
    if PLACEHOLDER_EMAIL_MARKER in agent:
        raise ValueError(
            "Live downloading is disabled until you replace the email placeholder in "
            "config.yaml → scraper.user_agent.\n"
            f"Current value: {agent!r}\n"
            "Replace '<<FILL: contact email>>' with your real university email address."
        )
    return agent


# ---------------------------------------------------------------------------
# Cache helpers
# ---------------------------------------------------------------------------

def _cache_dir() -> Path:
    """Return the absolute path to the HTML cache directory."""
    rel = str(get("scraper", "cache_dir"))
    path = PROJECT_ROOT / rel
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_path(games_year: int) -> Path:
    """Return the cache file path for a given games year."""
    return _cache_dir() / f"{games_year}_medal_table.html"


def is_cached(games_year: int) -> bool:
    """Return True if a valid (non-empty) cached HTML file exists for *games_year*."""
    p = cache_path(games_year)
    return p.exists() and p.stat().st_size > 0


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# robots.txt compliance — exceptions
# ---------------------------------------------------------------------------

class RobotsError(RuntimeError):
    """Raised when robots.txt cannot be retrieved or parsed.

    Fail-safe: the caller must not proceed with scraping when this is raised.
    """


class RobotsDisallowedError(RuntimeError):
    """Raised when robots.txt explicitly disallows the requested URL."""


# ---------------------------------------------------------------------------
# robots.txt compliance — per-domain caching checker
# ---------------------------------------------------------------------------

class _RobotsChecker:
    """Fetches robots.txt once per domain, caches the parsed result, and
    checks whether a given URL may be fetched for a given User-Agent.

    Design decisions
    ----------------
    * Uses ``urllib.robotparser.RobotFileParser`` for standards-compliant
      interpretation of ``Allow`` / ``Disallow`` / ``Crawl-delay`` directives.
    * Fetches with ``requests`` so the same User-Agent and timeout settings
      used for article downloads also apply to the robots.txt request.
    * Caches the parsed result keyed by scheme+netloc (e.g.
      ``https://en.wikipedia.org``).  A single process run fetches robots.txt
      at most once per domain regardless of how many article URLs are checked.
    * On any network or HTTP failure the domain is added to ``_failed`` and
      ``RobotsError`` is raised — we do *not* silently assume permission.
    * Subsequent checks for a previously-failed domain raise ``RobotsError``
      immediately without retrying (fail-safe, no retry storm).
    """

    def __init__(self) -> None:
        self._parsers: dict[str, RobotFileParser] = {}  # base_url → parser
        self._failed: set[str] = set()                   # base_url → fetch failed

    @staticmethod
    def _base_url(url: str) -> str:
        p = urlparse(url)
        return f"{p.scheme}://{p.netloc}"

    @staticmethod
    def _robots_url(url: str) -> str:
        p = urlparse(url)
        return f"{p.scheme}://{p.netloc}/robots.txt"

    def _fetch_and_cache(self, url: str, user_agent: str, timeout: float) -> None:
        """Download and parse robots.txt for *url*'s domain; cache the result.

        On any failure, marks the domain as failed and raises ``RobotsError``.
        """
        base = self._base_url(url)
        robots_url = self._robots_url(url)
        LOGGER.info("Fetching robots.txt: %s", robots_url)
        try:
            resp = requests.get(
                robots_url,
                headers={"User-Agent": user_agent},
                timeout=timeout,
            )
            resp.raise_for_status()
        except requests.RequestException as exc:
            self._failed.add(base)
            raise RobotsError(
                f"Cannot retrieve robots.txt from {robots_url}: {exc}"
            ) from exc

        parser = RobotFileParser()
        parser.set_url(robots_url)
        try:
            parser.parse(resp.text.splitlines())
        except Exception as exc:            # RobotFileParser can raise on malformed input
            self._failed.add(base)
            raise RobotsError(
                f"Cannot parse robots.txt from {robots_url}: {exc}"
            ) from exc

        self._parsers[base] = parser
        LOGGER.info("robots.txt cached for domain %s", base)

    def check(self, url: str, user_agent: str, timeout: float = 10.0) -> None:
        """Verify *user_agent* is allowed to fetch *url* according to robots.txt.

        Parameters
        ----------
        url:
            The article URL to be fetched.
        user_agent:
            The full User-Agent string sent in the request header.
        timeout:
            Seconds to wait when fetching robots.txt.

        Raises
        ------
        RobotsError
            robots.txt could not be retrieved or parsed (or was previously
            unreachable for this domain). Caller must not proceed.
        RobotsDisallowedError
            robots.txt explicitly disallows the URL for this User-Agent.
        """
        base = self._base_url(url)

        # Domain was previously unreachable — fail immediately, no retry.
        if base in self._failed:
            raise RobotsError(
                f"robots.txt for {base} was not retrievable in this session; "
                "cannot proceed safely."
            )

        # Fetch once per domain; subsequent calls use the cached parser.
        if base not in self._parsers:
            self._fetch_and_cache(url, user_agent, timeout)

        parser = self._parsers[base]
        if not parser.can_fetch(user_agent, url):
            raise RobotsDisallowedError(
                f"robots.txt DISALLOWS fetching {url!r} "
                f"for User-Agent '{user_agent}'"
            )

        LOGGER.info("robots.txt ALLOWS %s", url)


# Module-level shared instance: robots.txt is fetched at most once per domain
# per process run, regardless of how many article pages are scraped.
_robots_checker = _RobotsChecker()


# ---------------------------------------------------------------------------
# HTTP fetching
# ---------------------------------------------------------------------------

def _fetch_live(url: str, user_agent: str, delay: float, timeout: float = 30.0) -> bytes:
    """Check robots.txt, download *url*, apply delay, return raw bytes.

    robots.txt is checked via the module-level ``_robots_checker`` instance,
    which caches the parsed result per domain so it is fetched at most once.

    Raises
    ------
    RobotsError
        robots.txt could not be retrieved or parsed — do not scrape.
    RobotsDisallowedError
        robots.txt disallows this URL — do not scrape.
    requests.HTTPError
        The article request itself returned an HTTP error status.
    """
    global LIVE_REQUESTS_THIS_RUN
    _robots_checker.check(url, user_agent)   # raises on disallow or fetch failure
    headers = {"User-Agent": user_agent}
    LOGGER.info("Downloading: %s", url)
    LIVE_REQUESTS_THIS_RUN += 1
    resp = requests.get(url, headers=headers, timeout=timeout)
    resp.raise_for_status()
    time.sleep(delay)
    LOGGER.info("Downloaded %d bytes from %s", len(resp.content), url)
    return resp.content


def fetch_page(
    url: str,
    games_year: int,
    offline: bool = False,
    download: bool = False,
    force_refresh: bool = False,
) -> tuple[bytes, str]:
    """Return (html_bytes, source) where source is 'cache' or 'download'.

    Parameters
    ----------
    url:
        Wikipedia medal-table URL.
    games_year:
        Used to name the cache file.
    offline:
        If True, only read from cache; raise if missing.
    download:
        If True, allow live HTTP downloads for missing pages.
    force_refresh:
        Re-download even if a cache copy exists (overrides safety guard).
    """
    cache = cache_path(games_year)

    if not force_refresh and cache.exists() and cache.stat().st_size > 0:
        LOGGER.info("Reading from cache: %s", cache)
        return cache.read_bytes(), "cache"

    if offline:
        raise FileNotFoundError(
            f"Offline mode: cached HTML missing for {games_year}. "
            f"Expected: {cache}\nRun with --download first."
        )

    if not download:
        raise RuntimeError(
            f"No cached HTML for {games_year} and live downloading is disabled. "
            "Pass download=True or run: python -m src.pipeline --download --stage scrape"
        )

    # Live download — validate email first
    user_agent = validate_email_config()
    cfg = _scraper_cfg()
    delay = float(cfg.get("delay_seconds", 1))

    html_bytes = _fetch_live(url, user_agent, delay)

    cache.write_bytes(html_bytes)
    LOGGER.info("Cached %s → %s", url, cache)

    rows_approx = html_bytes.count(b"<tr")
    manifest.register_file(cache, url, _utc_now(), rows_approx, f"Wikipedia medal table HTML for {games_year}")

    return html_bytes, "download"


# ---------------------------------------------------------------------------
# Games index loading
# ---------------------------------------------------------------------------

def load_games_index() -> pd.DataFrame:
    """Read data/interim/games_index.csv and return in-scope rows only."""
    idx_path = PROJECT_ROOT / "data" / "interim" / "games_index.csv"
    if not idx_path.exists():
        raise FileNotFoundError(f"games_index.csv not found: {idx_path}")
    df = pd.read_csv(idx_path, encoding="utf-8")
    # Coerce include_in_scope to bool (may be stored as string)
    df["include_in_scope"] = df["include_in_scope"].astype(str).str.lower() == "true"
    in_scope = df[df["include_in_scope"]].copy()
    LOGGER.info("Games index: %d total rows, %d in scope.", len(df), len(in_scope))
    return in_scope


# ---------------------------------------------------------------------------
# Cell-value parsing helpers
# ---------------------------------------------------------------------------

_TOTAL_COUNT_RE = re.compile(
    r"\btotal(?:s)?\s*\(\s*([\d,]+)\s+(?:nocs?|entries|teams?|countries)\b",
    re.IGNORECASE,
)


def _cell_text(cell: Tag | None) -> str:
    """Return visible text from a cell without changing its source markup."""
    return cell.get_text(" ", strip=True) if cell is not None else ""


def _layout_grid(table: Tag) -> list[tuple[Tag, dict[int, Tag]]]:
    """Map table cells to logical columns, respecting cells that span rows."""
    rows: list[tuple[Tag, dict[int, Tag]]] = []
    occupied: dict[int, int] = {}
    for row in table.find_all("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        positions: dict[int, Tag] = {}
        new_spans: dict[int, int] = {}
        column = 0
        for cell in cells:
            while column in occupied:
                column += 1
            colspan = max(1, int(cell.get("colspan", 1)))
            rowspan = max(1, int(cell.get("rowspan", 1)))
            positions[column] = cell
            if rowspan > 1:
                for offset in range(colspan):
                    new_spans[column + offset] = rowspan - 1
            column += colspan
        occupied = {col: remaining - 1 for col, remaining in occupied.items() if remaining > 1}
        for col, remaining in new_spans.items():
            occupied[col] = max(occupied.get(col, 0), remaining)
        rows.append((row, positions))
    return rows


def _header_and_columns(table: Tag) -> tuple[int, dict[str, int]]:
    """Find the medal header and return its logical column positions."""
    grid = _layout_grid(table)
    for row_index, (row, cells) in enumerate(grid):
        if not row.find_all("th"):
            continue
        headers = {column: _cell_text(cell).casefold() for column, cell in cells.items()}
        joined = " ".join(headers.values())
        if not all(name in joined for name in ("gold", "silver", "bronze")):
            continue
        columns: dict[str, int] = {}
        for column, label in headers.items():
            if re.search(r"\bgold\b", label):
                columns.setdefault("gold", column)
            elif re.search(r"\bsilver\b", label):
                columns.setdefault("silver", column)
            elif re.search(r"\bbronze\b", label):
                columns.setdefault("bronze", column)
            elif re.search(r"\btotal\b", label):
                columns.setdefault("total", column)
            elif re.search(r"\brank\b", label):
                columns.setdefault("rank", column)
            elif re.search(r"\b(?:nation|team|noc|country)\b", label):
                columns.setdefault("team", column)
        if "team" not in columns:
            columns["team"] = 1 if "rank" in columns else 0
        return row_index, columns
    return -1, {}


def detect_layout(table: Tag, games_year: int | None = None) -> str:
    """Classify the three observed Olympic table eras by their year and headers."""
    header_index, columns = _header_and_columns(table)
    if header_index < 0:
        return "unknown"
    if games_year is not None:
        if games_year >= 2000:
            return "type1"
        if games_year >= 1960:
            return "type2"
        return "type3"
    headers = " ".join(
        _cell_text(cell).casefold()
        for cell in table.find_all("tr")[header_index].find_all(["th", "td"])
    )
    if "team" in headers:
        return "type1"
    if "noc" in headers:
        return "type2"
    if "nation" in headers:
        return "type3"
    return "unknown"


def _is_totals_row(row: Tag, texts: list[str]) -> bool:
    classes = {str(name).casefold() for name in row.get("class", [])}
    return "sortbottom" in classes or any(
        _TOTAL_COUNT_RE.search(text) or re.search(r"\btotals?\b", text, re.IGNORECASE)
        for text in texts[:2]
    )


def _record_text_at(row_cells: dict[int, Tag], column: int | None) -> str:
    return _cell_text(row_cells.get(column)) if column is not None else ""


def parse_page(html: bytes | str, meta: dict[str, Any] | pd.Series) -> pd.DataFrame:
    """Parse one Wikipedia medal page into the text-preserving parsed schema."""
    page = meta.to_dict() if isinstance(meta, pd.Series) else dict(meta)
    year = int(page["games_year"])
    soup = BeautifulSoup(html, "lxml")
    tables = soup.find_all("table", class_=re.compile(r"wikitable"))
    for table in tables:
        header_index, columns = _header_and_columns(table)
        if header_index < 0:
            continue
        layout = detect_layout(table, year)
        grid = _layout_grid(table)
        total_expected: int | None = None
        records: list[dict[str, Any]] = []
        for row, row_cells in grid[header_index + 1:]:
            texts = [_cell_text(cell) for cell in row_cells.values()]
            if _is_totals_row(row, texts):
                total_match = next((_TOTAL_COUNT_RE.search(text) for text in texts if _TOTAL_COUNT_RE.search(text)), None)
                if total_match:
                    total_expected = int(total_match.group(1).replace(",", ""))
                continue
            if not row.find_all("td"):
                continue

            team_cell = row_cells.get(columns.get("team", 0))
            if team_cell is None:
                continue
            team_raw = _cell_text(team_cell)
            if not team_raw or re.fullmatch(r"[\d,]+", team_raw):
                continue

            values = {
                key: _record_text_at(row_cells, columns.get(key))
                for key in ("gold", "silver", "bronze", "total")
            }
            if not any(values[key] for key in ("gold", "silver", "bronze")):
                continue

            team_text_clean = normalize_team_name(
                strip_host_marker(strip_footnotes(team_raw))
            )
            records.append({
                "games_year": year,
                "held_year": int(page["held_year"]),
                "games_name": str(page["games_name"]),
                "rank_raw": strip_footnotes(_record_text_at(row_cells, columns.get("rank"))),
                "team_raw": team_raw,
                "team_text_clean": team_text_clean,
                "gold": strip_footnotes(values["gold"]),
                "silver": strip_footnotes(values["silver"]),
                "bronze": strip_footnotes(values["bronze"]),
                "total": strip_footnotes(values["total"]),
                "noc_code": extract_noc_code(team_raw),
                "host_flag": has_special_marker(team_raw),
                "source_url": str(page["url"] if "url" in page else page["source_url"]),
                "layout_type": layout,
            })

        if records:
            if total_expected is not None and len(records) != total_expected:
                TOTALS_DISCREPANCIES.append({
                    "games_year": year,
                    "parsed": len(records),
                    "declared": total_expected,
                })
                LOGGER.warning(
                    "games_year=%d: parsed %d rows but Totals row says %d NOCs",
                    year, len(records), total_expected,
                )
            return pd.DataFrame(records, columns=PARSED_COLUMNS)
    LOGGER.warning("games_year=%d: no medal table rows parsed", year)
    return pd.DataFrame(columns=PARSED_COLUMNS)


def _failure_row(year: int, url: str, reason: str) -> dict[str, Any]:
    return {"games_year": year, "source_url": url, "reason": reason}


def write_scraping_report(df: pd.DataFrame, games: pd.DataFrame, stats: dict[str, Any]) -> Path:
    """Write the scraping summary using values measured from this run."""
    out = PROJECT_ROOT / "reports" / "scraping_report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    year_counts = df.groupby("games_year").size() if not df.empty else pd.Series(dtype=int)
    layout_pages = (
        df.drop_duplicates("games_year").groupby("layout_type").size().to_dict()
        if not df.empty else {}
    )
    lines = [
        "# Scraping Report — Role 3: Scraping & Text Lead", "",
        f"Generated: {_utc_now()}", "", "## Summary", "",
        "| Metric | Value |", "|--------|-------|",
        f"| Games pages in scope | {len(games)} |",
        f"| Pages read from cache | {stats['cached']} |",
        f"| Pages downloaded (live) | {stats['downloaded']} |",
        f"| Pages failed | {stats['failed']} |",
        f"| Total medal rows parsed | {len(df)} |",
        f"| Distinct Games years parsed | {df['games_year'].nunique() if not df.empty else 0} |",
        f"| Live requests this run | {LIVE_REQUESTS_THIS_RUN} |", "",
        "## Table Layouts Detected", "", "| Layout | Pages |", "|--------|------:|",
    ]
    lines.extend(f"| {layout} | {count} |" for layout, count in sorted(layout_pages.items()))
    lines.extend(["", "## Rows Parsed per Games Year", "", "| games_year | rows |", "|------------|-----:|"])
    lines.extend(f"| {int(year)} | {int(count)} |" for year, count in year_counts.items())
    lines.extend(["", "## Totals-row discrepancies", ""])
    if TOTALS_DISCREPANCIES:
        lines.extend(
            f"- {item['games_year']}: parsed {item['parsed']} rows; "
            f"the Totals row declares {item['declared']} entries."
            for item in TOTALS_DISCREPANCIES
        )
    else:
        lines.append("No declared totals-row entry counts disagreed with parsed row counts.")
    lines.extend([
        "", "## Layout Descriptions", "",
        "- **type1** — Modern medal tables (2000 onward).",
        "- **type2** — Mid-era medal tables (1960–1996).",
        "- **type3** — Early medal tables (1896–1956).",
        "", "## Known Limitations", "",
        "- Medal counts remain text; Role 4 performs numeric conversion and validation.",
        "- Totals rows are excluded and their declared NOC/entry count is checked against parsed rows.",
        "- Team labels retain their source spelling; normalized text, NOC code and host marker are separate fields.",
        "- Cached HTML is read without making network requests in offline mode.", "",
    ])
    out.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("Wrote scraping report: %s", out)
    return out


def scrape_stage(
    offline: bool = False,
    download: bool = False,
    sample_n: int | None = None,
    **_: Any,
) -> None:
    """Parse each in-scope Games page and write one CSV per Games year."""
    global LIVE_REQUESTS_THIS_RUN
    LIVE_REQUESTS_THIS_RUN = 0
    TOTALS_DISCREPANCIES.clear()
    games = load_games_index()
    if sample_n is not None:
        games = games.head(sample_n).copy()
    parsed_dir = PROJECT_ROOT / "data" / "interim" / "medals_parsed"
    rejected_dir = PROJECT_ROOT / "data" / "rejected"
    parsed_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)
    failures: list[dict[str, Any]] = []
    pages: list[pd.DataFrame] = []
    stats = {"cached": 0, "downloaded": 0, "failed": 0}

    for _, row in games.iterrows():
        year, url = int(row["games_year"]), str(row["url"])
        try:
            html, source = fetch_page(url, year, offline=offline, download=download)
        except (FileNotFoundError, RuntimeError, requests.RequestException, RobotsError) as error:
            LOGGER.error("games_year=%d: fetch failed: %s", year, error)
            failures.append(_failure_row(year, url, str(error)))
            stats["failed"] += 1
            continue
        stats["cached" if source == "cache" else "downloaded"] += 1
        parsed = parse_page(html, row)
        if parsed.empty:
            failures.append(_failure_row(year, url, "no medal rows parsed"))
            stats["failed"] += 1
            continue
        parsed.to_csv(parsed_dir / f"games_{year}.csv", index=False, encoding="utf-8")
        pages.append(parsed)
        LOGGER.info("games_year=%d: parsed %d rows (source=%s, layout=%s)",
                    year, len(parsed), source, parsed["layout_type"].iloc[0])

    if failures:
        pd.DataFrame(failures, columns=["games_year", "source_url", "reason"]).to_csv(
            rejected_dir / "scrape_failures.csv", index=False, encoding="utf-8"
        )
    else:
        pd.DataFrame(columns=["games_year", "source_url", "reason"]).to_csv(
            rejected_dir / "scrape_failures.csv", index=False, encoding="utf-8"
        )
    combined = pd.concat(pages, ignore_index=True) if pages else pd.DataFrame(columns=PARSED_COLUMNS)
    LOGGER.info("live requests this run: %d", LIVE_REQUESTS_THIS_RUN)
    write_scraping_report(combined, games, stats)
    LOGGER.info("scrape_stage complete: %d medal rows parsed.", len(combined))
