# Role 3 Oral Defense Guide — Scraping & Text

## What the role delivers

Role 3 parses cached Wikipedia Summer Olympics medal-table HTML and writes one CSV per in-scope Games:

- `data/interim/medals_parsed/games_<year>.csv`
- `data/rejected/scrape_failures.csv` for pages that could not be fetched or parsed
- `reports/scraping_report.md`

Failures use the columns `games_year`, `url`, and `reject_reason`. A run logs and enforces the invariant that each in-scope Games has either one parsed file or one failure row. Role 3 does **not** write `medals_stacked.csv`; Role 5 owns that later handoff.

## Parsed schema

Every per-Games CSV has exactly these columns, in this order:

| Column | Meaning |
|---|---|
| `games_year` | Games year from the index |
| `rank_raw` | Rank exactly as source text after footnote/host-marker removal; empty if the table has no rank |
| `team_raw` | Full visible team-cell text, including codes and markers outside links |
| `team_text_clean` | Normalized copy of the team label; `team_raw` is not overwritten |
| `noc_code` | Explicit code in parentheses, else an exact team-name and Games-year crosswalk match; empty if unresolved |
| `gold`, `silver`, `bronze` | Medal values as text after presentational marker removal |
| `total_raw` | Source total as text; empty if the table has no total column |
| `host_flag` | Whether the original team cell contains a special marker |
| `source_layout` | `type1`, `type2`, or `type3` based on header names |

No rank ties are recalculated, counts are not converted to integers, and totals are not synthesized. Header names select columns; the parser logs any positional fallback when a heading is missing.

## How parsing works

`parse_page(html, meta)` locates medal tables, maps named headers, handles spanning cells, and excludes the totals row by its `sortbottom` class or a first cell beginning with “total”. It compares parsed rows with the entry count in a totals declaration and compares parsed medal sums with medal totals. Disagreements are logged and listed in the report without discarding source rows.

Layouts are classified from the table headers, not the Games year or sortable CSS class:

| Layout | Header rule |
|---|---|
| `type1` | A `Team` or `NOC` header and a `Rank` header |
| `type2` | A `Nation` header and a `Rank` header |
| `type3` | No `Rank` column |
| `unknown` | No recognized rule; logged as a page failure, never treated as type3 |

The offline cached run parsed 30 pages and 1,431 rows with zero live requests and no fetch/parse failures. It found 22 `type1` pages and 8 `type2` pages. For 1904, all 8 rows were retained; the totals row declares 8 entries and the medal sums agree. For 2024, 92 rows were parsed while its totals row says 91 NOCs. No medal-sum mismatch was reported, so the extra source row is retained rather than dropped.

The cached pages contained no explicit parenthetical NOC codes. The scraper now supplements `extract_noc_code` with the source-attributed, year-aware crosswalk in `data/reference/noc_code_crosswalk.csv`; the offline run resolved 1,431 of 1,431 rows. It requires an exact normalized name and applicable Games year, logs ambiguity, and never fuzzy-matches. This keeps extraction (`extract_noc_code`) distinct from sourced lookup (`lookup_noc_code`).

## Text functions

`src/text_features.py` keeps cleaning separate from source text:

- `strip_footnotes("Individual Neutral Athletes [ A ] [ B ]")` returns `"Individual Neutral Athletes"`.
- `strip_host_marker("United States ‡")` returns `"United States"`.
- `extract_noc_code("United States (USA)")` returns `"USA"`.
- `extract_noc_code("ROC (ROC)[a]")` returns `"ROC"`.
- `extract_noc_code("Japan *")` and `extract_noc_code("Soviet Union")` return `None`; names are never used to guess a code.
- `lookup_noc_code("Soviet Union", 1964)` returns `"URS"` from the historical crosswalk.
- `lookup_noc_code("Russian Empire", 1908)` returns `"RU1"`; the published historical code is three characters and includes a digit.
- `normalize_team_name("France (FRA)*")` returns `"France"`.

The same footnote and host-marker helpers remove only presentational marks from count strings. Historical-team detection remains a flag; the NOC lookup adds a code but does not rename the team or map it to a modern country.

## Ethical fetching and cache behavior

`fetch_page()` reads a non-empty cache file first. With `offline=True`, a missing cache raises an error and does not make an HTTP request. Live article requests pass through `_RobotsChecker.check`, which caches robots rules per domain and fails closed if robots.txt cannot be retrieved or the page is disallowed. `validate_email_config()` blocks live downloading while the configured User-Agent contains the contact placeholder. Live downloads are delayed and registered in the raw-file manifest; cached HTML under `data/raw/wikipedia/` remains source data.

## Helpful symbols

| Purpose | Symbol |
|---|---|
| Parse one HTML page | `parse_page` |
| Parsed output contract | `PARSED_COLUMNS` |
| Filter in-scope Games | `load_games_index` |
| Cache retrieval | `fetch_page`, `cache_path`, `is_cached` |
| robots.txt policy | `_RobotsChecker.check` |
| Email guard | `validate_email_config` |
| Offline/live orchestration | `scrape_stage` |
| Text extraction and cleaning | `strip_footnotes`, `strip_host_marker`, `extract_noc_code`, `normalize_team_name` |
| Year-aware NOC reference lookup | `lookup_noc_code` |

Run the cached workflow with:

```powershell
python -m src.pipeline --offline --stage scrape
```

## Oral-defense prompts

**Why keep both `team_raw` and `team_text_clean`?**  
The raw field preserves the source label for audit and later mapping. Cleaning creates a separate value without losing markers or provenance.

**Why are counts text instead of integers?**  
The scraper is an extraction stage. It strips presentational footnotes but leaves numeric conversion and validation to the downstream cleaning role.

**Why does `host_flag` not remove the marker from `team_raw`?**  
The flag records evidence from the original cell; the marker is removed only from `team_text_clean`.

**What does `noc_code` mean?**  
It preserves a code explicitly present in the cell; otherwise it uses an exact, year-valid match in the published IOC-code crosswalk. An unmatched or ambiguous name remains empty. This is a NOC-code lookup, not a mapping from a historical team to a modern country; that country mapping remains Role 4's responsibility.

**Why does Role 3 not create `medals_stacked.csv`?**  
That combined, downstream handoff belongs to Role 5. Role 3 writes auditable per-Games parsed files and the scrape-failure report.
