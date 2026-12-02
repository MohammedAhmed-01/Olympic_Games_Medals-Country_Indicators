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
from .noc_crosswalk import lookup_noc_code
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
    "rank_raw",
    "team_raw",
    "team_text_clean",
    "noc_code",
    "gold",
    "silver",
    "bronze",
    "total_raw",
    "host_flag",
    "source_layout",
]

LIVE_REQUESTS_THIS_RUN = 0
TOTALS_DISCREPANCIES: list[dict[str, Any]] = []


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
    try:
        resp.raise_for_status()
    finally:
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
    idx_path = PROJECT_ROOT / str(get("paths", "interim")) / "games_index.csv"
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
    r"^\s*totals?\s*\(\s*([\d,]+)\s+(?:nocs?|nations?|entries|teams?|countries)\b",
    re.IGNORECASE,
)


class UnknownLayoutError(ValueError):
    """Raised when a medal table's column headers do not match a known layout."""


def _cell_text(cell: Tag | None) -> str:
    """Return visible text from a cell without altering its source markers."""
    return cell.get_text(" ", strip=True).replace("\u00a0", " ") if cell is not None else ""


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


def _header_and_columns(table: Tag) -> tuple[int, dict[str, int], list[str]]:
    """Find medal headings and map recognized column names to logical positions."""
    for row_index, (row, cells) in enumerate(_layout_grid(table)):
        if not row.find_all("th"):
            continue
        labels = [""] * (max(cells, default=-1) + 1)
        for column, cell in cells.items():
            labels[column] = _cell_text(cell).casefold()
        joined = " ".join(labels)
        has_recognized_structure = re.search(
            r"\b(?:rank|team|noc|nation)\b", joined
        )
        has_medal_heading = re.search(r"\b(?:gold|silver|bronze)\b", joined)
        if not has_recognized_structure and not has_medal_heading:
            continue
        columns: dict[str, int] = {}
        for column, label in enumerate(labels):
            if re.search(r"\bgold\b", label):
                columns.setdefault("gold", column)
            elif re.search(r"\bsilver\b", label):
                columns.setdefault("silver", column)
            elif re.search(r"\bbronze\b", label):
                columns.setdefault("bronze", column)
            elif re.search(r"\btotal\b", label):
                columns.setdefault("total_raw", column)
            elif re.search(r"\brank\b", label):
                columns.setdefault("rank", column)
            elif re.search(r"\b(?:nation|team|noc|country)\b", label):
                columns.setdefault("team", column)
        return row_index, columns, labels
    return -1, {}, []


def _as_table_list(tables: Tag | list[Tag] | tuple[Tag, ...]) -> list[Tag]:
    if isinstance(tables, Tag):
        return [tables]
    return list(tables)


def detect_layout(tables: Tag | list[Tag] | tuple[Tag, ...]) -> str:
    """Classify a medal table from its named team and rank headers."""
    for table in _as_table_list(tables):
        header_index, columns, labels = _header_and_columns(table)
        if header_index < 0:
            continue
        header = " ".join(labels)
        has_rank = "rank" in columns
        if has_rank and re.search(r"\b(?:team|noc)\b", header):
            return "type1"
        if has_rank and re.search(r"\bnation\b", header):
            return "type2"
        if not has_rank:
            return "type3"
    return "unknown"


def _is_totals_row(row: Tag, row_cells: dict[int, Tag]) -> bool:
    classes = {str(name).casefold() for name in row.get("class", [])}
    first_cell = _cell_text(row_cells[min(row_cells)]) if row_cells else ""
    return "sortbottom" in classes or first_cell.casefold().lstrip().startswith("total")


def _text_at(row_cells: dict[int, Tag], column: int | None) -> str:
    return _cell_text(row_cells.get(column)) if column is not None else ""


def _count_text(text: str) -> str:
    """Remove only presentational footnote and host markers from a text value."""
    return strip_host_marker(strip_footnotes(text))


def _sum_count_text(values: list[str]) -> int | None:
    """Sum integer-looking source values for totals checks, without changing output text."""
    try:
        return sum(int(value.replace(",", "")) for value in values)
    except ValueError:
        return None


def _extract_rows_generic(
    table: Tag,
    meta: dict[str, Any],
    source_layout: str,
) -> list[dict[str, Any]]:
    """Extract text-preserving records using named headers and explicit fallbacks."""
    header_index, columns, _ = _header_and_columns(table)
    if header_index < 0:
        return []

    if "team" not in columns:
        columns["team"] = 1 if "rank" in columns else 0
        LOGGER.warning(
            "games_year=%s: team header missing; using positional column fallback %d",
            meta.get("games_year"), columns["team"],
        )
    for offset, medal in enumerate(("gold", "silver", "bronze"), start=1):
        if medal not in columns:
            columns[medal] = columns["team"] + offset
            LOGGER.warning(
                "games_year=%s: %s header missing; using positional column fallback %d",
                meta.get("games_year"), medal, columns[medal],
            )

    grid = _layout_grid(table)
    records: list[dict[str, Any]] = []
    totals_row: dict[int, Tag] | None = None
    declared_rows: int | None = None

    for row, row_cells in grid[header_index + 1:]:
        if _is_totals_row(row, row_cells):
            totals_row = row_cells
            first_cell = _cell_text(row_cells[min(row_cells)]) if row_cells else ""
            match = _TOTAL_COUNT_RE.search(first_cell)
            if match:
                declared_rows = int(match.group(1).replace(",", ""))
            continue
        if not row.find_all("td"):
            continue

        team_cell = row_cells.get(columns["team"])
        if team_cell is None:
            continue
        team_raw = _cell_text(team_cell)
        if not team_raw:
            continue

        medal_text = {
            key: _count_text(_text_at(row_cells, columns.get(key)))
            for key in ("gold", "silver", "bronze")
        }
        if not any(medal_text.values()):
            continue

        records.append({
            "games_year": int(meta["games_year"]),
            "rank_raw": _count_text(_text_at(row_cells, columns.get("rank"))),
            "team_raw": team_raw,
            "team_text_clean": normalize_team_name(team_raw),
            "noc_code": extract_noc_code(team_raw)
            or lookup_noc_code(team_raw, int(meta["games_year"])),
            "gold": medal_text["gold"],
            "silver": medal_text["silver"],
            "bronze": medal_text["bronze"],
            "total_raw": _count_text(_text_at(row_cells, columns.get("total_raw"))),
            "host_flag": has_special_marker(team_raw),
            "source_layout": source_layout,
        })

    mismatches: dict[str, Any] = {"games_year": int(meta["games_year"]), "issues": []}
    if declared_rows is not None and declared_rows != len(records):
        mismatches["issues"].append(
            f"parsed {len(records)} rows but Totals row says {declared_rows} NOCs"
        )
    if totals_row is not None:
        for medal in ("gold", "silver", "bronze"):
            parsed_sum = _sum_count_text([record[medal] for record in records])
            totals_value = _count_text(_text_at(totals_row, columns.get(medal)))
            try:
                declared_sum = int(totals_value.replace(",", ""))
            except ValueError:
                continue
            if parsed_sum is not None and parsed_sum != declared_sum:
                mismatches["issues"].append(
                    f"{medal} sum {parsed_sum}; Totals row says {declared_sum}"
                )
    if mismatches["issues"]:
        TOTALS_DISCREPANCIES.append(mismatches)
        LOGGER.warning(
            "games_year=%d totals-row mismatch: %s",
            mismatches["games_year"], "; ".join(mismatches["issues"]),
        )
    return records


def extract_layout_type1(table: Tag, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse tables with a Team/NOC and Rank header."""
    return _extract_rows_generic(table, meta, "type1")


def extract_layout_type2(table: Tag, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse tables with a Nation and Rank header."""
    return _extract_rows_generic(table, meta, "type2")


def extract_layout_type3(table: Tag, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Parse tables without a Rank column."""
    return _extract_rows_generic(table, meta, "type3")



def parse_page(html: bytes | str, meta: dict[str, Any] | pd.Series) -> pd.DataFrame:
    """Parse one medal table into the exact text-preserving parsed schema."""
    page = meta.to_dict() if isinstance(meta, pd.Series) else dict(meta)
    soup = BeautifulSoup(html, "lxml")
    medal_tables = [
        table for table in soup.find_all("table", class_=re.compile(r"wikitable"))
        if _header_and_columns(table)[0] >= 0
    ]
    extractors = {
        "type1": extract_layout_type1,
        "type2": extract_layout_type2,
        "type3": extract_layout_type3,
    }
    unknown_tables: list[Tag] = []
    for table in medal_tables:
        layout = detect_layout(table)
        extractor = extractors.get(layout)
        if extractor is None:
            unknown_tables.append(table)
            continue
        records = extractor(table, page)
        if records:
            return pd.DataFrame(records, columns=PARSED_COLUMNS)
    if unknown_tables:
        year = page.get("games_year", "unknown")
        LOGGER.error("games_year=%s: unknown medal-table layout; no positional fallback", year)
        raise UnknownLayoutError(f"games_year={year}: unknown medal-table layout")
    LOGGER.warning("games_year=%s: no medal table rows parsed", page.get("games_year"))
    return pd.DataFrame(columns=PARSED_COLUMNS)


def _failure_row(year: int, url: str, reason: str) -> dict[str, Any]:
    return {"games_year": year, "url": url, "reject_reason": reason}


def _noc_coverage_rows(games: pd.DataFrame, df: pd.DataFrame) -> tuple[list[str], list[str]]:
    per_game: list[str] = []
    no_codes: list[str] = []
    for year in games["games_year"].astype(int):
        part = df.loc[df["games_year"] == year] if not df.empty else pd.DataFrame(columns=PARSED_COLUMNS)
        count = int(part["noc_code"].notna().sum()) if not part.empty else 0
        rows = len(part)
        share = count / rows if rows else None
        display_share = f"{share:.1%}" if share is not None else "n/a"
        per_game.append(f"| {year} | {count} | {rows} | {display_share} |")
        if rows and count == 0:
            no_codes.append(str(year))
    return per_game, no_codes


def write_scraping_report(
    df: pd.DataFrame,
    games: pd.DataFrame,
    stats: dict[str, Any],
    failures: list[dict[str, Any]],
    report_path: Path | None = None,
) -> Path:
    """Write run-derived page, row, layout, NOC-coverage and totals-check results."""
    out = report_path or (PROJECT_ROOT / str(get("paths", "reports")) / "scraping_report.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    page_layouts = (
        df.drop_duplicates("games_year").groupby("source_layout").size().to_dict()
        if not df.empty else {}
    )
    year_counts = df.groupby("games_year").size() if not df.empty else pd.Series(dtype=int)
    coverage_rows, no_code_games = _noc_coverage_rows(games, df)
    total_rows = len(df)
    coded_rows = int(df["noc_code"].notna().sum()) if not df.empty else 0
    overall_share = coded_rows / total_rows if total_rows else 0.0

    lines = [
        "# Scraping Report — Role 3: Scraping & Text Lead", "",
        f"Generated: {_utc_now()}", "", "## Summary", "",
        "| Metric | Value |", "|---|---:|",
        f"| Games pages in scope | {len(games)} |",
        f"| Pages read from cache | {stats['cached']} |",
        f"| Pages downloaded live | {stats['downloaded']} |",
        f"| Live requests this run | {LIVE_REQUESTS_THIS_RUN} |",
        f"| Parsed Games pages | {len(df['games_year'].unique()) if not df.empty else 0} |",
        f"| Failed Games pages | {len(failures)} |",
        f"| Parsed medal rows | {total_rows} |",
        f"| Overall NOC coverage | {coded_rows}/{total_rows} ({overall_share:.1%}) |", "",
        "## Pages per layout", "", "| Layout | Pages |", "|---|---:|",
    ]
    lines.extend(f"| {layout} | {count} |" for layout, count in sorted(page_layouts.items()))
    lines.extend([
        "", "## Rows and NOC coverage per Games", "",
        "| games_year | rows with noc_code | parsed rows | coverage |",
        "|---:|---:|---:|---:|",
        *coverage_rows,
        "", "### Games with zero NOC codes", "",
        ", ".join(no_code_games) if no_code_games else "None", "",
        "## Rows parsed per Games", "", "| games_year | rows |", "|---:|---:|",
    ])
    lines.extend(f"| {int(year)} | {int(count)} |" for year, count in year_counts.items())
    lines.extend(["", "## Totals-row mismatches", ""])
    if TOTALS_DISCREPANCIES:
        for item in TOTALS_DISCREPANCIES:
            for issue in item["issues"]:
                lines.append(f"- {item['games_year']}: {issue}.")
    else:
        lines.append("None.")
    lines.extend(["", "## Failures", ""])
    if failures:
        lines.extend(
            f"- {failure['games_year']} ({failure['url']}): {failure['reject_reason']}"
            for failure in failures
        )
    else:
        lines.append("None.")
    lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("Wrote scraping report: %s", out)
    return out


def scrape_stage(
    offline: bool = False,
    download: bool = False,
    sample_n: int | None = None,
    **_: Any,
) -> None:
    """Parse in-scope cached/live Games pages into isolated parsed CSVs."""
    global LIVE_REQUESTS_THIS_RUN
    LIVE_REQUESTS_THIS_RUN = 0
    TOTALS_DISCREPANCIES.clear()
    games = load_games_index()
    is_sample = sample_n is not None
    if is_sample:
        games = games.head(sample_n).copy()
    interim_dir = PROJECT_ROOT / str(get("paths", "interim"))
    reports_dir = PROJECT_ROOT / str(get("paths", "reports"))
    rejected_root = PROJECT_ROOT / str(get("paths", "rejected"))
    parsed_dir = interim_dir / "medals_parsed"
    rejected_dir = rejected_root
    report_path = reports_dir / "scraping_report.md"
    if is_sample:
        parsed_dir = parsed_dir / "sample"
        rejected_dir = rejected_dir / "sample"
        report_path = reports_dir / "sample" / "scraping_report.md"
    parsed_dir.mkdir(parents=True, exist_ok=True)
    rejected_dir.mkdir(parents=True, exist_ok=True)

    failures: list[dict[str, Any]] = []
    pages: list[pd.DataFrame] = []
    stats = {"cached": 0, "downloaded": 0, "failed": 0}

    for _, row in games.iterrows():
        year, url = int(row["games_year"]), str(row["url"])
        output_path = parsed_dir / f"games_{year}.csv"
        if output_path.exists():
            output_path.unlink()
        try:
            html, source = fetch_page(url, year, offline=offline, download=download)
        except (FileNotFoundError, RuntimeError, requests.RequestException, RobotsError) as error:
            LOGGER.error("games_year=%d: fetch failed: %s", year, error)
            failures.append(_failure_row(year, url, str(error)))
            stats["failed"] += 1
            continue

        stats["cached" if source == "cache" else "downloaded"] += 1
        try:
            parsed = parse_page(html, row)
        except UnknownLayoutError as error:
            failures.append(_failure_row(year, url, str(error)))
            stats["failed"] += 1
            continue
        if parsed.empty:
            failures.append(_failure_row(year, url, "zero medal rows parsed"))
            stats["failed"] += 1
            continue
        parsed.to_csv(output_path, index=False, encoding="utf-8")
        pages.append(parsed)
        LOGGER.info("games_year=%d: parsed %d rows (source=%s, layout=%s)",
                    year, len(parsed), source, parsed["source_layout"].iloc[0])

    failures_path = rejected_dir / "scrape_failures.csv"
    pd.DataFrame(failures, columns=["games_year", "url", "reject_reason"]).to_csv(
        failures_path, index=False, encoding="utf-8"
    )
    parsed_file_count = len(pages)
    if len(games) != parsed_file_count + len(failures):
        raise RuntimeError(
            f"Scrape coverage invariant failed: {len(games)} Games != "
            f"{parsed_file_count} parsed files + {len(failures)} failures"
        )
    LOGGER.info("Scrape coverage invariant: %d Games = %d parsed files + %d failures",
                len(games), parsed_file_count, len(failures))
    combined = pd.concat(pages, ignore_index=True) if pages else pd.DataFrame(columns=PARSED_COLUMNS)
    LOGGER.info("live requests this run: %d", LIVE_REQUESTS_THIS_RUN)
    write_scraping_report(combined, games, stats, failures, report_path)
    from .profiling import run_profiling

    run_profiling(sample_n=sample_n)
    LOGGER.info("scrape_stage complete: %d medal rows parsed.", len(combined))
