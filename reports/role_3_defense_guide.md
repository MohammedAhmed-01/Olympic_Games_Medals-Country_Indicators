# Role 3 Oral Defense Guide — Scraping & Text

## What the role delivers

Role 3 reads cached Wikipedia Summer Olympics medal-table HTML and writes one parsed CSV per Games year:

- `data/interim/medals_parsed/games_<year>.csv`
- `data/rejected/scrape_failures.csv` for Games pages that could not be fetched or parsed
- `reports/scraping_report.md`

Role 3 does **not** write `medals_stacked.csv`; Role 5 owns that later handoff.

## Parsed schema

Each parsed file uses `PARSED_COLUMNS`:

| Column | Meaning |
|---|---|
| `games_year`, `held_year`, `games_name` | Official Games identity and actual held year |
| `rank_raw` | Rank as text from the source table |
| `team_raw` | Original team-cell text, including visible markers |
| `team_text_clean` | Separate normalized copy of the team label |
| `gold`, `silver`, `bronze`, `total` | Medal counts preserved as text |
| `noc_code` | Three uppercase letters found in parentheses, otherwise empty |
| `host_flag` | Whether the original team label contains a host/special marker |
| `source_url`, `layout_type` | Source provenance and detected table era |

Preserving the values as text lets Role 4 inspect and validate source values before numeric conversion. `team_raw` is not overwritten by cleaning.

## How parsing works

`parse_page(html, meta)` locates a medal table by its Gold, Silver and Bronze headers, maps its logical columns, accounts for cells spanning rows, and returns a DataFrame in `PARSED_COLUMNS` order. Totals rows are excluded. When a totals row declares an entry count, the parser compares it with parsed rows and logs a warning on disagreement.

The layout label uses the Games year and observed table eras:

| Layout | Games-year period |
|---|---|
| `type3` | Early tables, before 1960 |
| `type2` | Mid-era tables, 1960 through 1996 |
| `type1` | Modern tables, 2000 onward |

The cached-page run produced all three layout labels. One observed source inconsistency remains: the 2024 page has 92 distinct parsed team rows while its totals row says 91 entries. Its additional row is Individual Neutral Athletes. The parsed medal sums match the page totals, so the row is retained rather than dropped to force the summary count to match. The 1904 cached page has eight parsed rows and its totals row also says eight entries.

## Text functions

`src/text_features.py` keeps cleaning separate from the source text:

- `strip_footnotes("Individual Neutral Athletes [ A ]")` returns `"Individual Neutral Athletes"`.
- `strip_host_marker("France *")` returns `"France"`.
- `extract_noc_code("United States (USA)")` returns `"USA"`; `"Australia (host)"` returns `None`.
- `normalize_team_name("France (FRA)*")` returns `"France"`.

The text functions are also tested with footnotes in count cells (for example `"12 [b]"` becomes `"12"`). `has_special_marker` supplies the parsed `host_flag`; historical-team detection is a flag only and does not assign a modern country code.

## Ethical fetching and cache behavior

`fetch_page()` reads a non-empty cache file first. With `offline=True`, a missing cache raises an error and does not make an HTTP request. Live article requests pass through `_RobotsChecker.check`, which caches robots rules per domain and fails closed if robots.txt cannot be retrieved or the page is disallowed. `validate_email_config()` blocks live downloading while the configured User-Agent still contains the contact placeholder. Live downloads are delayed and registered in the raw-file manifest; cached HTML under `data/raw/wikipedia/` is treated as source data and is not modified by this workflow.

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
| Text cleaning and feature helpers | `strip_footnotes`, `strip_host_marker`, `extract_noc_code`, `normalize_team_name` |

Run the cached workflow with:

```powershell
python -m src.pipeline --offline --stage scrape
```

## Oral-defense prompts

**Why keep both `team_raw` and `team_text_clean`?**
The raw field preserves the source label for audit and later mapping. Cleaning creates a separate value without losing markers or provenance.

**Why are counts text instead of integers?**
The scraper is an extraction stage. It strips presentational footnotes but leaves conversion and numeric validation to the downstream cleaning role.

**Why does `host_flag` not remove the marker from `team_raw`?**
The flag records evidence from the original cell; the marker is removed only from `team_text_clean`.

**What does `noc_code` mean?**
It captures an explicit three-letter uppercase code in parentheses when one appears in the source text. It is not a country mapping and is not inferred when absent.

**Why is the 2024 totals warning retained?**
The cached page has one more distinct team row than the summary declares, but the additional Individual Neutral Athletes row is present in the source table and the parsed medal sums match the totals. Dropping that row would lose source data.

**Why does Role 3 not create `medals_stacked.csv`?**
That combined, downstream handoff belongs to Role 5. Role 3 writes auditable per-Games parsed files and the scrape-failure report.
