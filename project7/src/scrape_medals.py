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
data/interim/medals_raw.csv                        – flat extracted rows
data/interim/medals_stacked.csv                    – same, text features added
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
from .text_features import add_text_features


LOGGER = get_logger("scrape_medals")

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PLACEHOLDER_EMAIL_MARKER = "<<FILL:"
STANDARD_COLUMNS = [
    "games_year",
    "held_year",
    "games_name",
    "rank",
    "team_original",
    "gold",
    "silver",
    "bronze",
    "total",
    "source_url",
    "layout_type",
]

# Rows that Wikipedia inserts as a summary / totals line — skip them.
_TOTALS_PATTERN = re.compile(
    r"total|combined|nation|noc|\ball\b",
    re.IGNORECASE,
)

# Superscripts and bracket markers that may appear inside <td> cells
_CELL_JUNK_RE = re.compile(r"\[\w+\]|[*†‡§✱]|[\u00b2\u00b3\u00b9\u2070-\u209f]")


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
    _robots_checker.check(url, user_agent)   # raises on disallow or fetch failure
    headers = {"User-Agent": user_agent}
    LOGGER.info("Downloading: %s", url)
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

def _clean_cell(cell: Tag) -> str:
    """Return stripped text of a BeautifulSoup <td>/<th> cell, removing junk."""
    text = cell.get_text(separator=" ")
    text = _CELL_JUNK_RE.sub("", text)
    # Replace non-breaking spaces
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    return text.strip()


def _parse_int(value: str) -> int | None:
    """Parse an integer from a cell string; return None when non-numeric."""
    cleaned = re.sub(r"[^\d]", "", value)
    return int(cleaned) if cleaned else None


def _parse_rank(value: str) -> int | None:
    """Parse a rank cell; handles ties expressed as plain integers."""
    return _parse_int(re.sub(r"[^0-9]", "", value.split()[0] if value.strip() else ""))


def _is_totals_row(cells: list[str]) -> bool:
    """Return True if the row looks like a totals/summary row to skip."""
    combined = " ".join(cells[:3])
    return bool(_TOTALS_PATTERN.search(combined))


# ---------------------------------------------------------------------------
# Layout detection
# ---------------------------------------------------------------------------

def _get_medal_tables(soup: BeautifulSoup) -> list[Tag]:
    """Return candidate medal-table elements from the page."""
    tables = soup.find_all("table", class_=re.compile(r"wikitable"))
    return tables


def _header_texts(table: Tag) -> list[str]:
    """Return normalised header text from the first <tr> that contains <th> cells."""
    for row in table.find_all("tr"):
        headers = row.find_all("th")
        if headers:
            return [h.get_text(strip=True).lower() for h in headers]
    return []


def detect_layout(table: Tag) -> str:
    """Return one of 'type1', 'type2', 'type3', or 'unknown' for the given table.

    Layout type determination
    -------------------------
    type1 — Modern (≈ 2000–present): wikitable sortable, header includes
            "team (noc)" or "team" and "gold".
    type2 — Mid-era (≈ 1960–1996): plain wikitable, header includes
            "nation" and "gold".
    type3 — Early (≈ 1896–1956): plain wikitable, no "gold" / "silver" header
            or only "nation" column plus three numeric columns.
    """
    headers = _header_texts(table)
    headers_joined = " ".join(headers)

    has_gold = "gold" in headers_joined
    has_team_noc = "team" in headers_joined and "noc" in headers_joined
    has_nation = "nation" in headers_joined
    has_rank = "rank" in headers_joined
    is_sortable = "sortable" in " ".join(table.get("class", []))

    if has_gold and (has_team_noc or is_sortable):
        return "type1"
    if has_gold and has_nation:
        return "type2"
    if has_nation or has_gold:
        return "type3"
    return "unknown"


# ---------------------------------------------------------------------------
# Layout-specific extractors
# ---------------------------------------------------------------------------

def _build_record(
    rank: int | None,
    team_original: str,
    gold: int | None,
    silver: int | None,
    bronze: int | None,
    total: int | None,
    meta: dict[str, Any],
    layout_type: str,
) -> dict[str, Any]:
    """Assemble a standardised medal record dict."""
    return {
        "games_year": meta["games_year"],
        "held_year": meta["held_year"],
        "games_name": meta["games_name"],
        "rank": rank,
        "team_original": team_original,
        "gold": gold,
        "silver": silver,
        "bronze": bronze,
        "total": total if total is not None else (
            (gold or 0) + (silver or 0) + (bronze or 0)
        ),
        "source_url": meta["source_url"],
        "layout_type": layout_type,
    }


def _extract_rows_generic(
    table: Tag,
    meta: dict[str, Any],
    layout_type: str,
    has_rank_col: bool,
) -> list[dict[str, Any]]:
    """Generic row extractor shared by all layout types.

    Finds the positions of gold/silver/bronze/total columns from the header
    row, then iterates data rows.
    """
    # ----- locate header row -----
    header_row = None
    for row in table.find_all("tr"):
        ths = row.find_all("th")
        if ths and len(ths) >= 3:
            header_row = row
            break
    if header_row is None:
        LOGGER.warning("No header row found in table for %s", meta["games_year"])
        return []

    headers_raw = [_clean_cell(h).lower() for h in header_row.find_all(["th", "td"])]

    # Map column names to indices
    col_idx: dict[str, int] = {}
    for i, h in enumerate(headers_raw):
        if re.search(r"\bgold\b", h):
            col_idx.setdefault("gold", i)
        elif re.search(r"\bsilver\b", h):
            col_idx.setdefault("silver", i)
        elif re.search(r"\bbronze\b", h):
            col_idx.setdefault("bronze", i)
        elif re.search(r"\btotal\b", h):
            col_idx.setdefault("total", i)
        elif re.search(r"\brank\b", h):
            col_idx.setdefault("rank", i)
        elif re.search(r"\bnation\b|\bteam\b|\bnoc\b|\bcountry\b", h):
            col_idx.setdefault("team", i)

    # Fallback positional guesses when headers are absent/unusual
    ncols = len(headers_raw)
    if "team" not in col_idx:
        col_idx["team"] = 1 if has_rank_col else 0
    if "gold" not in col_idx and ncols >= 4:
        col_idx["gold"] = col_idx["team"] + 1
    if "silver" not in col_idx and ncols >= 5:
        col_idx["silver"] = col_idx.get("gold", 1) + 1
    if "bronze" not in col_idx and ncols >= 6:
        col_idx["bronze"] = col_idx.get("silver", 2) + 1
    if "total" not in col_idx and ncols >= 7:
        col_idx["total"] = col_idx.get("bronze", 3) + 1

    records: list[dict[str, Any]] = []

    for row in table.find_all("tr"):
        # Skip header rows and rows with only <th> cells
        cells = row.find_all(["td", "th"])
        if not cells:
            continue
        # Skip purely header rows
        if all(c.name == "th" for c in cells):
            continue
        # Skip rows that use a "sortbottom" / totals class
        row_classes = " ".join(row.get("class", []))
        if "sortbottom" in row_classes or "total" in row_classes.lower():
            continue

        texts = [_clean_cell(c) for c in cells]
        if len(texts) < 2:
            continue
        if _is_totals_row(texts):
            continue

        # -- rank --
        rank_val: int | None = None
        if "rank" in col_idx and col_idx["rank"] < len(texts):
            rank_val = _parse_rank(texts[col_idx["rank"]])

        # -- team name --
        team_idx = col_idx.get("team", 0)
        if team_idx >= len(texts):
            continue
        team_cell = cells[team_idx]
        # Prefer the linked text (the actual team name without NOC code)
        link = team_cell.find("a")
        if link:
            team_raw = link.get_text(separator=" ", strip=True)
        else:
            team_raw = texts[team_idx]
        # Strip any trailing NOC code like "(USA)" already in the text
        # but keep it in team_original for provenance
        team_original = _CELL_JUNK_RE.sub("", team_raw).strip()
        # Remove nbsp and invisible chars
        team_original = team_original.replace("\u00a0", " ").replace("\u200b", "").strip()

        if not team_original:
            continue

        # -- medal counts --
        def _get_int(key: str) -> int | None:
            idx = col_idx.get(key)
            if idx is None or idx >= len(texts):
                return None
            return _parse_int(texts[idx])

        gold = _get_int("gold")
        silver = _get_int("silver")
        bronze = _get_int("bronze")
        total = _get_int("total")

        if gold is None and silver is None and bronze is None:
            continue  # Row with no medal data — skip

        records.append(
            _build_record(rank_val, team_original, gold, silver, bronze, total, meta, layout_type)
        )

    return records


def extract_layout_type1(table: Tag, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract from modern wikitable sortable layout (≈ 2000–present).

    Columns: Rank | Team (NOC) | Gold | Silver | Bronze | Total
    """
    return _extract_rows_generic(table, meta, layout_type="type1", has_rank_col=True)


def extract_layout_type2(table: Tag, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract from mid-era plain wikitable layout (≈ 1960–1996).

    Columns: Rank | Nation | Gold | Silver | Bronze | Total
    """
    return _extract_rows_generic(table, meta, layout_type="type2", has_rank_col=True)


def extract_layout_type3(table: Tag, meta: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract from early-era plain wikitable layout (≈ 1896–1956).

    Columns may omit Rank entirely: Nation | Gold | Silver | Bronze | Total
    """
    return _extract_rows_generic(table, meta, layout_type="type3", has_rank_col=False)


# ---------------------------------------------------------------------------
# Top-level extraction dispatcher
# ---------------------------------------------------------------------------

def extract_medals_from_html(
    html: bytes | str,
    meta: dict[str, Any],
) -> list[dict[str, Any]]:
    """Parse *html* and return a list of standardised medal records.

    Tries each medal-table candidate in the page; dispatches to the
    appropriate layout extractor; returns the first successful result.

    Parameters
    ----------
    html:
        Raw HTML bytes or string of the Wikipedia medal-table page.
    meta:
        Dict with keys: games_year, held_year, games_name, source_url.
    """
    soup = BeautifulSoup(html, "lxml")
    tables = _get_medal_tables(soup)

    if not tables:
        LOGGER.warning("No wikitable found on page for games_year=%s", meta.get("games_year"))
        return []

    extractors = {
        "type1": extract_layout_type1,
        "type2": extract_layout_type2,
        "type3": extract_layout_type3,
    }

    for table in tables:
        layout = detect_layout(table)
        LOGGER.info(
            "games_year=%s: detected layout %s (table headers: %s)",
            meta.get("games_year"), layout, _header_texts(table)[:6],
        )

        extractor = extractors.get(layout)
        if extractor is None:
            LOGGER.warning(
                "games_year=%s: unsupported layout '%s'; attempting type3 fallback.",
                meta.get("games_year"), layout,
            )
            extractor = extract_layout_type3

        records = extractor(table, meta)
        if records:
            return records
        LOGGER.info(
            "games_year=%s: no rows extracted with layout %s; trying next table.",
            meta.get("games_year"), layout,
        )

    LOGGER.error("games_year=%s: failed to extract any medal rows.", meta.get("games_year"))
    return []


# ---------------------------------------------------------------------------
# Scrape orchestration
# ---------------------------------------------------------------------------

def scrape_all_medals(
    offline: bool = False,
    download: bool = False,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Scrape or load all in-scope Games pages and return a combined DataFrame.

    Parameters
    ----------
    offline:
        Read only from local cache; raise if any page is missing.
    download:
        Allow live HTTP downloads for missing pages.
    force_refresh:
        Re-download all pages even when cached (use sparingly).

    Returns
    -------
    pd.DataFrame with columns defined in STANDARD_COLUMNS.
    """
    games = load_games_index()
    all_records: list[dict[str, Any]] = []
    stats = {"cached": 0, "downloaded": 0, "failed": 0}

    for _, row in games.iterrows():
        year = int(row["games_year"])
        held = int(row["held_year"])
        name = str(row["games_name"])
        url = str(row["url"])

        meta = {
            "games_year": year,
            "held_year": held,
            "games_name": name,
            "source_url": url,
        }

        try:
            html_bytes, source = fetch_page(
                url=url,
                games_year=year,
                offline=offline,
                download=download,
                force_refresh=force_refresh,
            )
            stats[source] += 1
        except (FileNotFoundError, RuntimeError, requests.HTTPError) as exc:
            LOGGER.error("games_year=%d: fetch failed: %s", year, exc)
            stats["failed"] += 1
            continue

        records = extract_medals_from_html(html_bytes, meta)
        if not records:
            LOGGER.warning("games_year=%d: zero rows extracted.", year)
        else:
            LOGGER.info("games_year=%d: extracted %d rows (source=%s).", year, len(records), source)
        all_records.extend(records)

    if not all_records:
        LOGGER.warning("No medal records extracted across all Games pages.")
        return pd.DataFrame(columns=STANDARD_COLUMNS)

    df = pd.DataFrame(all_records, columns=STANDARD_COLUMNS)
    LOGGER.info(
        "Scraping complete: %d total rows, %d pages cached, %d downloaded, %d failed.",
        len(df), stats["cached"], stats["downloaded"], stats["failed"],
    )
    return df


# ---------------------------------------------------------------------------
# Saving outputs
# ---------------------------------------------------------------------------

def save_medals_raw(df: pd.DataFrame) -> Path:
    """Write data/interim/medals_raw.csv (extracted rows before text features)."""
    out = PROJECT_ROOT / "data" / "interim" / "medals_raw.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8")
    LOGGER.info("Wrote medals_raw.csv: %d rows → %s", len(df), out)
    return out


def save_medals_stacked(df: pd.DataFrame) -> Path:
    """Write data/interim/medals_stacked.csv (with text features; Integration Lead input)."""
    enriched = add_text_features(df, source_col="team_original")
    out = PROJECT_ROOT / "data" / "interim" / "medals_stacked.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    enriched.to_csv(out, index=False, encoding="utf-8")
    LOGGER.info("Wrote medals_stacked.csv: %d rows → %s", len(enriched), out)
    return out


# ---------------------------------------------------------------------------
# Scraping report
# ---------------------------------------------------------------------------

def _count_cached_pages(games: pd.DataFrame) -> dict[str, int]:
    cached = sum(1 for y in games["games_year"] if is_cached(int(y)))
    return {"cached": cached, "missing": len(games) - cached}


def write_scraping_report(
    df: pd.DataFrame,
    games: pd.DataFrame,
    stats: dict[str, Any],
) -> Path:
    """Write reports/scraping_report.md and return its path."""
    out = PROJECT_ROOT / "reports" / "scraping_report.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    year_counts = df.groupby("games_year").size().reset_index(name="rows") if not df.empty else pd.DataFrame()
    layout_counts = df["layout_type"].value_counts().to_dict() if not df.empty and "layout_type" in df.columns else {}
    cache_info = _count_cached_pages(games)

    lines = [
        "# Scraping Report — Role 3: Scraping & Text Lead",
        "",
        f"Generated: {_utc_now()}",
        "",
        "## Summary",
        "",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Games pages in scope | {len(games)} |",
        f"| Pages read from cache | {stats.get('cached', cache_info['cached'])} |",
        f"| Pages downloaded (live) | {stats.get('downloaded', 0)} |",
        f"| Pages failed | {stats.get('failed', 0)} |",
        f"| Total medal rows extracted | {len(df)} |",
        f"| Distinct Games years | {df['games_year'].nunique() if not df.empty else 0} |",
        f"| Layout types detected | {len(layout_counts)} ({', '.join(layout_counts.keys())}) |",
        "",
        "## Table Layouts Detected",
        "",
        "| Layout | Pages |",
        "|--------|-------|",
    ]
    for lt, cnt in layout_counts.items():
        lines.append(f"| {lt} | {cnt} |")

    lines += [
        "",
        "## Rows Extracted per Games Year",
        "",
        "| games_year | rows |",
        "|------------|------|",
    ]
    if not year_counts.empty:
        for _, r in year_counts.iterrows():
            lines.append(f"| {int(r['games_year'])} | {int(r['rows'])} |")

    lines += [
        "",
        "## Layout Descriptions",
        "",
        "- **type1** — Modern wikitable sortable (≈ 2000–present). Columns: Rank, Team (NOC), Gold, Silver, Bronze, Total.",
        "- **type2** — Mid-era plain wikitable (≈ 1960–1996). Columns: Rank, Nation, Gold, Silver, Bronze, Total.",
        "- **type3** — Early-era plain wikitable (≈ 1896–1956). Columns: Nation, Gold, Silver, Bronze, Total (Rank may be absent).",
        "",
        "## Known Limitations",
        "",
        "- Rows with zero medals in all three columns are dropped (they would inflate team counts).",
        "- The \"Totals\" summary row at the bottom of each table is excluded.",
        "- NOC codes in parentheses (e.g. '(USA)') are stripped; `team_original` retains the linked team name from Wikipedia.",
        "- Some early Games (1896–1912) may have footnotes in the team column that require manual review by Role 4.",
        "- Live scraping requires a real email address in config.yaml → scraper.user_agent.",
        "- This report reflects the last run only; re-run to update counts.",
    ]

    out.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("Wrote scraping report: %s", out)
    return out


# ---------------------------------------------------------------------------
# Pipeline entry point
# ---------------------------------------------------------------------------

def scrape_stage(
    offline: bool = False,
    download: bool = False,
    sample_n: int | None = None,
    **_: Any,
) -> None:
    """Pipeline entry: scrape/load medal pages, save interim CSVs and report.

    Called by src/pipeline.py:
        python -m src.pipeline --offline --stage scrape
        python -m src.pipeline --download --stage scrape
    """
    LOGGER.info(
        "scrape_stage: offline=%s download=%s sample_n=%s", offline, download, sample_n
    )
    games = load_games_index()

    all_records: list[dict[str, Any]] = []
    stats: dict[str, int] = {"cached": 0, "downloaded": 0, "failed": 0}

    if sample_n is not None:
        games = games.head(sample_n).copy()
        LOGGER.info("Sample mode: processing first %d Games entries.", len(games))

    for _, row in games.iterrows():
        year = int(row["games_year"])
        held = int(row["held_year"])
        name = str(row["games_name"])
        url = str(row["url"])

        meta = {
            "games_year": year,
            "held_year": held,
            "games_name": name,
            "source_url": url,
        }

        try:
            html_bytes, source = fetch_page(
                url=url,
                games_year=year,
                offline=offline,
                download=download,
            )
            # fetch_page returns "cache" or "download"; map to stats keys
            if source == "cache":
                stats["cached"] += 1
            else:
                stats["downloaded"] += 1
        except (FileNotFoundError, RuntimeError, requests.HTTPError) as exc:
            LOGGER.error("games_year=%d: fetch failed: %s", year, exc)
            stats["failed"] += 1
            continue

        records = extract_medals_from_html(html_bytes, meta)
        if records:
            LOGGER.info("games_year=%d: %d rows (source=%s)", year, len(records), source)
        else:
            LOGGER.warning("games_year=%d: 0 rows extracted.", year)
        all_records.extend(records)

    if all_records:
        df = pd.DataFrame(all_records, columns=STANDARD_COLUMNS)
    else:
        df = pd.DataFrame(columns=STANDARD_COLUMNS)

    save_medals_raw(df)
    save_medals_stacked(df)
    write_scraping_report(df, games, stats)
    LOGGER.info("scrape_stage complete: %d medal rows total.", len(df))
