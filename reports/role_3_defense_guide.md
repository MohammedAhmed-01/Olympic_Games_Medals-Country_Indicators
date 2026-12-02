# Role 3 Oral Defense Guide — Scraping & Text Lead

## What You Built

You implemented two Python modules:
- `src/scrape_medals.py` — downloads Wikipedia Olympic medal tables and extracts structured data
- `src/text_features.py` — cleans team names and adds boolean text features

---

## Key Concepts to Explain

### What is Web Scraping?
Web scraping means downloading a web page (HTML) and extracting structured data from it.
Instead of using a public API, we write code that reads the HTML, finds the data table,
and pulls out the numbers. Wikipedia medal tables are good for this because they follow
consistent HTML patterns with `<table class="wikitable">` elements.

### Why BeautifulSoup?
`BeautifulSoup` (from `bs4`) is a Python library that parses HTML into a tree structure.
It lets us navigate the DOM, find specific tags, and extract text from cells.
In our code: `soup.find_all("table", class_=re.compile(r"wikitable"))` finds all medal tables.
**File:** `src/scrape_medals.py`, function `_get_medal_tables()`.

### Why requests?
`requests` is a Python library for making HTTP GET calls. We use it to download Wikipedia
pages into memory as bytes. The downloaded bytes are then saved to disk (the cache) and
parsed by BeautifulSoup.
**File:** `src/scrape_medals.py`, function `_fetch_live()`.

### Why Does Caching Matter?
Without caching, every pipeline run would download 30 pages from Wikipedia.
This is slow, could be blocked by Wikipedia's rate-limiter, and is wasteful.
Our cache saves each HTML page once to `data/raw/wikipedia/{year}_medal_table.html`.
On re-runs, the saved file is read from disk — no HTTP request is made.
**File:** `src/scrape_medals.py`, functions `is_cached()`, `cache_path()`, `fetch_page()`.

### How is robots.txt Respected?
`robots.txt` is a file on each website that tells scrapers which pages they may access.
We call `_check_robots()` before any live download. Wikipedia permits educational
scrapers but requires a descriptive User-Agent with a contact email.
Our User-Agent is configured in `config.yaml → scraper.user_agent`.
If the email placeholder is not replaced, `validate_email_config()` raises a `ValueError`
and blocks all live downloading.
**File:** `src/scrape_medals.py`, functions `validate_email_config()`, `_check_robots()`.

### How Are Different Table Layouts Handled?
Wikipedia medal tables changed their HTML structure over the decades:

| Layout | Era | Key Identifier |
|--------|-----|----------------|
| type1  | 2000–present | `wikitable sortable` class + "Team (NOC)" header |
| type2  | 1960–1996 | plain `wikitable` + "Nation" header |
| type3  | 1896–1956 | plain `wikitable`, may lack "Rank" column |

The function `detect_layout(table)` reads the header cells and returns `"type1"`,
`"type2"`, or `"type3"`. Then `extract_medals_from_html()` calls the matching extractor:
`extract_layout_type1()`, `extract_layout_type2()`, or `extract_layout_type3()`.
All three return the same column schema.
**File:** `src/scrape_medals.py`.

### How Does Standardisation Work?
All three layout extractors call `_extract_rows_generic()`, which:
1. Finds header cells and maps column positions (gold, silver, bronze, rank, team).
2. Iterates data rows, skipping the totals row (detected by class `sortbottom`).
3. For each row, calls `_clean_cell()` to strip junk, then `_parse_int()` for numbers.
4. Builds a dict with the same keys: `games_year, held_year, rank, team_original, gold, silver, bronze, total, source_url, layout_type`.

This means downstream code (the Integration Lead) always sees the same schema regardless
of which year's page was scraped.

### Why Do We Preserve `team_original`?
`team_original` stores the **exact name as published on Wikipedia** — `"Soviet Union"`,
`"United Arab Republic"`, `"ROC"`. We never rename these to modern country names because:
1. It preserves data provenance — we can always trace back to the source.
2. The Cleaning Lead (Role 4) is responsible for the authoritative mapping in `team_mapping.csv`.
3. If we renamed early, we might make wrong assumptions (e.g. ROC could mean Russia or Taiwan).
**File:** `src/scrape_medals.py`, `_extract_rows_generic()`.

### How Does Regex Work in Our Code?
Regular expressions (regex) are patterns for finding or replacing text.
Examples in our code:
- `re.compile(r"\[\s*[a-z0-9][a-z0-9\s]*\s*\]")` — matches footnote markers like `[a]`, `[1]`.
- `re.compile(r"[*✱†‡§¶]")` — matches host-nation stars.
- `re.compile(r"\([^)]*\)")` — matches any parenthetical group like `(USA)`.
These are used in `src/text_features.py` to detect and remove presentational markers.

### How Are Footnotes and Host Markers Handled?
In `src/text_features.py`:
- `_strip_footnote_markers(text)` removes `[a]`, `[1]`, Unicode superscripts.
- `_strip_host_markers(text)` removes `*`, `†`, `‡` and similar characters.
- `has_footnote_marker(text)` and `has_special_marker(text)` detect without modifying.
- `add_text_features(df)` adds boolean columns `team_has_footnote` and `team_contains_special_marker`.

The raw `team_original` column is never touched; a separate `team_normalized` column
holds the cleaned version.

### How Are Historical Names Preserved?
`is_historical_candidate(text)` checks whether a team name matches any pattern in
`HISTORICAL_TEAM_PATTERNS` (a list of 15+ known historical team name strings).
It returns `True` or `False` — it does **not** rename the team.
The result is stored in the `team_is_historical_candidate` column as a flag for Role 4.

### How Do Manifest and SHA-256 Work?
The manifest (`data/raw/MANIFEST.csv`) tracks every raw file we download.
When a new HTML page is saved, `manifest.register_file()` appends a row containing:
- `path` — relative path to the file
- `source_url` — the Wikipedia URL
- `retrieved_at_utc` — download timestamp
- `sha256` — a fingerprint of the file contents (256-bit hash)
- `size_bytes`, `rows`, `notes`

SHA-256 is a one-way hash function: given any file, it produces a unique fixed-length
hex string. If the file changes, the hash changes. This lets us verify the file was
not accidentally modified.
**File:** `src/manifest.py` (existing), called by `fetch_page()` in `src/scrape_medals.py`.

### How Does Offline Execution Work?
When `--offline` is passed:
1. `scrape_stage(offline=True)` calls `fetch_page(offline=True)` for each year.
2. `fetch_page` checks `is_cached(games_year)` — if the file exists, returns it immediately.
3. If the cache file is missing, it raises `FileNotFoundError` (not a network request).
4. The error is caught by `scrape_stage`, logged, and the year is skipped.
No HTTP calls are made in offline mode.

---

## Where to Find Each Function During the Defense

| Concept | File | Function |
|---------|------|----------|
| Email guard | `src/scrape_medals.py` | `validate_email_config()` |
| robots.txt check | `src/scrape_medals.py` | `_check_robots()` |
| Cache path | `src/scrape_medals.py` | `cache_path(games_year)` |
| Cache check | `src/scrape_medals.py` | `is_cached(games_year)` |
| HTTP download | `src/scrape_medals.py` | `_fetch_live()` |
| Fetch or cache | `src/scrape_medals.py` | `fetch_page()` |
| Layout detection | `src/scrape_medals.py` | `detect_layout(table)` |
| Type 1 extractor | `src/scrape_medals.py` | `extract_layout_type1()` |
| Type 2 extractor | `src/scrape_medals.py` | `extract_layout_type2()` |
| Type 3 extractor | `src/scrape_medals.py` | `extract_layout_type3()` |
| Generic row extraction | `src/scrape_medals.py` | `_extract_rows_generic()` |
| Full HTML parse | `src/scrape_medals.py` | `extract_medals_from_html()` |
| Main orchestration | `src/scrape_medals.py` | `scrape_stage()` |
| Text normalisation | `src/text_features.py` | `normalize_team_name()` |
| Footnote detection | `src/text_features.py` | `has_footnote_marker()` |
| Historical detection | `src/text_features.py` | `is_historical_candidate()` |
| Feature DataFrame | `src/text_features.py` | `add_text_features()` |

---

## 12 Realistic Oral Defense Q&A

**Q1: Why don't you just use an existing Olympic dataset?**
A: The assignment requires us to demonstrate data-wrangling from raw sources. Wikipedia
medal tables are real, inconsistent, and require actual HTML parsing — that is exactly
what a data-wrangling course teaches. Using a pre-cleaned Kaggle dataset would skip
the scraping and cleaning stages entirely.
**Function:** `extract_medals_from_html()` in `src/scrape_medals.py`.

**Q2: What is the purpose of the `validate_email_config()` function?**
A: It prevents accidental live downloads when the email placeholder in `config.yaml` has
not been replaced. Wikipedia's access policy requires a real contact email in the User-Agent.
If the string still contains `<<FILL:`, the function raises a `ValueError` immediately.
**Function:** `validate_email_config()` in `src/scrape_medals.py`.

**Q3: How does your code know whether to download or use a cached copy?**
A: `fetch_page()` calls `is_cached(games_year)`, which checks whether the file
`data/raw/wikipedia/{year}_medal_table.html` exists and is non-empty. If yes, it reads
the file and returns `("bytes", "cache")`. Otherwise it proceeds to download.
**Function:** `fetch_page()` and `is_cached()` in `src/scrape_medals.py`.

**Q4: What happens if a Wikipedia page has an unusual table structure?**
A: `detect_layout()` returns `"unknown"` and `extract_medals_from_html()` falls back to
`extract_layout_type3()`, the most permissive extractor. If that also returns no rows,
a warning is logged and the year is skipped. The scraping report notes unsupported layouts.
**Function:** `extract_medals_from_html()` in `src/scrape_medals.py`.

**Q5: Why does team_original sometimes contain footnote markers like [a]?**
A: `team_original` is extracted from the linked `<a>` tag text, which contains only the
team name. The `[a]` appears in the surrounding `<th>` cell but outside the `<a>` link,
so it is usually not captured. When it is captured, it is a Wikipedia markup artifact.
The `team_has_footnote` flag in `text_features.py` helps Role 4 identify such rows.
**Functions:** `_extract_rows_generic()` in `scrape_medals.py`, `has_footnote_marker()` in `text_features.py`.

**Q6: Why don't you assign country codes like EGY or USA in this stage?**
A: Country code assignment requires careful review of historical teams (e.g. "Soviet Union"
maps to multiple modern countries, "ROC" is ambiguous between Russia and Taiwan depending
on the year). Making that assignment here would be a data-quality risk. The Cleaning Lead
(Role 4) is responsible for `team_mapping.csv`, which maps `team_original` values to
`country_code` after human review.
**File:** `src/scrape_medals.py`, `_extract_rows_generic()`.

**Q7: How does the pipeline know which Games years to scrape?**
A: `load_games_index()` reads `data/interim/games_index.csv` and filters to rows where
`include_in_scope == True`. This file was produced by Role 1 and excludes the 1906
Intercalated Games and the 1916, 1940, 1944 cancelled Games.
**Function:** `load_games_index()` in `src/scrape_medals.py`.

**Q8: Why is Tokyo stored with games_year=2020 but held_year=2021?**
A: The Games were officially titled "Tokyo 2020" for branding purposes even though they
were held in 2021 due to COVID-19. `games_year` preserves the official name; `held_year`
records when they actually took place. The Integration Lead uses `held_year` to join with
the World Bank economic data for the correct year.
**File:** `data/interim/games_index.csv` (source of truth), `load_games_index()`.

**Q9: What would happen if you ran the scraper twice on the same Games year?**
A: The second run reads from the cache and skips the HTTP call. The cache check in
`fetch_page()` looks for a non-empty file at `cache_path(games_year)`. If it exists,
the function returns its contents immediately without making a network request.
To force a re-download, the caller must pass `force_refresh=True`.
**Function:** `fetch_page()` in `src/scrape_medals.py`.

**Q10: What does the SHA-256 hash in the manifest tell us?**
A: SHA-256 is a cryptographic hash function. If the raw HTML file is ever accidentally
modified (by a text editor, encoding conversion, etc.), the hash stored in `MANIFEST.csv`
will no longer match the file's current hash. `manifest.verify_manifest()` checks all
registered files and raises an error if any hash mismatches. This ensures data integrity.
**File:** `src/manifest.py` (existing), called from `fetch_page()`.

**Q11: How do you know the totals row is not included as a country?**
A: Two guards prevent it:
1. Rows with the HTML class `sortbottom` are skipped (Wikipedia uses this for the totals row).
2. `_is_totals_row(cells)` checks the first few cell texts against a regex that matches
   words like "total", "combined", "nation", "NOC".
**Functions:** `_extract_rows_generic()` and `_is_totals_row()` in `src/scrape_medals.py`.

**Q12: What does `medals_stacked.csv` contain and why is it different from `medals_raw.csv`?**
A: Both files contain the same medal rows. `medals_raw.csv` has only the columns extracted
from Wikipedia (games_year, held_year, rank, team_original, gold, silver, bronze, total,
source_url, layout_type). `medals_stacked.csv` additionally has the five text-feature
columns produced by `add_text_features()` (team_normalized, team_has_footnote, etc.).
The Integration Lead uses `medals_stacked.csv` as its upstream input.
**Functions:** `save_medals_raw()`, `save_medals_stacked()` in `src/scrape_medals.py`.
