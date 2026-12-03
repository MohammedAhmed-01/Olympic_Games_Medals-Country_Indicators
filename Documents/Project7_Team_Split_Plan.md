# Team Work-Split Plan
## Project 7: Olympic Games Medals & Country Indicators
*Data Wrangling | End-to-End Course Project | Team of 6*

**6** owners (one stage each) | **11** handoff gates | **10** validation checks | **6** figures

---

## Contents
1. How the split works
2. The team
3. Who starts first, and who waits for whom
4. Workload balance
5. Handoff gates
6. Interface contract
7. Member sections (R1 to R6)
8. Validation checks
9. The six figures
10. Grading coverage matrix
11. Team rules
12. Checklist before the defense
13. Things to confirm yourselves

---

## 1. How the split works
The work is divided by **pipeline stage**, not by arbitrary pieces. Each member owns one complete stage, from its inputs to its outputs, and hands the next person a file with an agreed structure. The six roles are the six official roles in the course pack, so the defense question about "the part you own" lands on the right person.

> **Five principles**
> 1. **Everyone starts working at once.** Even when the data a member needs has not arrived yet, they build tools or prototype on a sample.
> 2. **Handoffs happen at gates.** A gate is a specific file, with specific columns, accepted against a specific test. Never "almost done".
> 3. **Regular integration run.** On a fixed recurring schedule, R6 runs the whole pipeline on a clean copy and anything broken is fixed before further work builds on it.
> 4. **Difficulty is balanced by points.** Each task is scored 1 to 8; every member's total is 26 or 27.
> 5. **Buddy review.** Everyone reviews someone else's code and can explain it. The defense is individual, with the code open.

## 2. The team
| ID | Member name | Role | Stage owned |
|---|---|---|---|
| **R1** | .............................. | Files & Profiling Lead | Files, profiling, data quality |
| **R2** | .............................. | API & Integration Lead | REST Countries API and merges |
| **R3** | .............................. | Scraping & Text Lead | Scraping and text features |
| **R4** | .............................. | Cleaning Lead | Cleaning and team mapping |
| **R5** | .............................. | Dates & Transformation Lead | Reshaping, analysis, figures |
| **R6** | .............................. | Validation & Publishing Lead | Validation and publishing |

## 3. Who starts first, and who waits for whom
The **critical path** (the chain that delays everyone if it slips):

```
R6 (skeleton) -> R1 (index + WB) -> R3 (scraper) -> R4 (cleaning) -> R5 (stack) -> R2 (merges) -> R5 (analysis) -> R6 (publish)
```

Because of this, R6, R1 and R3 get top priority at the start, while R2, R4 and R5 begin with independent work until what they need arrives. Nobody waits idle.

| Order | Owner | Waits for | Meanwhile works on (without being blocked) |
|---|---|---|---|
| 1 | **R6** | Nothing | Skeleton, config, logging and a pipeline stub. Everyone is waiting for this, so it should be finished first. |
| 1 | **R1** | R6 (skeleton only) | `games_index` first (R3 needs it), then `register_file()`, then downloading the World Bank files. |
| 1 | **R3** | R1 (`games_index`) | The ethical fetcher and cache, tested on the 2024 medal-table page (its link is in the pack) until `games_index` arrives. |
| 1 | **R2** | R6 (skeleton) | The whole REST Countries job (fetch, retry, flatten). Completely independent. |
| 2 | **R4** | R1 (World Bank raw files), R3 (parsed files) | `cleaning_utils` (log_step and reject_rows), because R3 and R5 will need them; then the missing-value policy draft and World Bank cleaning. |
| 2 | **R5** | R1 (World Bank raw files), R4 (cleaned World Bank files) | Studies the World Bank layout, builds the reshape and the year logic (held_year) on the raw file, and builds `plot_utils`. |

> **Kickoff meeting (about 2 hours, everyone)**
> - Agree on the Interface Contract (section 6).
> - Receive the personal twist from the instructor and record it in `config.yaml`.
> - Split the Trello cards (T1.1 to T6.10).
> - Everyone creates a branch with their own name.
> - Fix a recurring time for the integration run.

## 4. Workload balance
Each task is scored from 1 (simple) to 8 (the hardest part of the project). R3 and R1 carry their load early in the chain because their stages are upstream; R5 and R6 carry theirs late because their stages are downstream. Across the whole project the load is equal.

| ID | Role | Points | Where the pressure sits |
|---|---|---|---|
| **R1** | Files & Profiling Lead | 26 | Opening the project (index, manifest, World Bank) and closing it (reconciliation, fresh-copy test). Steady profiling in between. |
| **R2** | API & Integration Lead | 27 | The API job and merge tooling first; the merges and Egypt case study once clean data exists. Supports R4 in between. |
| **R3** | Scraping & Text Lead | 26 | Heaviest at the start (the hardest parsers), then lighter, acting as reviewer for R4 and R5. |
| **R4** | Cleaning Lead | 27 | Peaks when parsed data arrives (mapping, fuzzy review, dedup); afterwards handles feedback from validation. |
| **R5** | Dates & Transformation Lead | 26 | Prototypes early on samples; peaks when merged data arrives (analysis and figures). |
| **R6** | Validation & Publishing Lead | 27 | Skeleton at the start, checks built as stages arrive, and publishing at the end. |

## 5. Handoff gates
A gate means the file is ready, tested, merged to the main branch, and the receiver has confirmed "received and working". If a gate is going to slip, say so in the group the same day.

| Gate | From → To | File | Accepted when |
|---|---|---|---|
| **G0** | R6 → everyone | Skeleton, config, logging | Clone, `pip install` and `python -m src.pipeline --help` all work |
| **G1** | R1 → R3, R2, R5 | `games_index.csv` and `register_file()` | Every URL opens; columns match the contract |
| **G2** | R1 → R4, R5 | Raw World Bank files and MANIFEST | Registered with sha256; year columns are numeric |
| **G3** | R2 → R4, R5 | `countries_api.csv` | `cca3` is unique; empty `cioc` values are documented |
| **G4** | R4 → R5 | `wb_*_clean_wide.csv` | No regional totals; rejected rows are logged |
| **G5** | R3 → R4, R1 | `medals_parsed/games_*.csv` | For every Games in scope: a file, or a failure row with a reason |
| **G6** | R4 → R5, R2 | `medals_clean/*` and `team_mapping.csv` | Every team has a mapping_type; every fuzzy match is reviewed |
| **G7** | R5 → R2 | `medals_stacked.csv` and `indicators_long.csv` | `total_calc` exists; `year` is int |
| **G8** | R2 → R5, R6 | `medals_by_games_team.csv` | Row count after the merge equals before; log is complete |
| **G9** | R5 → R6 | `efficiency_ranking.csv` and 6 figures | Figures are generated by the pipeline |
| **G10** | everyone → R1 | Final copy | Fresh-copy test passes |

## 6. Interface contract
Each member delivers the file with **exactly these column names**. Any change is announced in the group first. All files are UTF-8, column names are snake_case, and `country_code` is the ISO alpha-3 code (for example `EGY`).

| File | Owner | Columns |
|---|---|---|
| `interim/games_index.csv` | R1 | `games_year, held_year, games_name, url, status, include_in_scope, notes` |
| `interim/wb_population_raw.csv`, `wb_gdp_raw.csv` | R1 | Wide: `Country Name, Country Code, Indicator…, 1960 … 2024` |
| `interim/countries_api.csv` | R2 | `cca3, cca2, cioc, name_common, name_official, region, subregion` |
| `interim/wb_*_clean_wide.csv` | R4 | Same as raw, after removing aggregates |
| `interim/medals_parsed/games_<year>.csv` | R3 | `games_year, rank_raw, team_raw, team_text_clean, noc_code, gold, silver, bronze, total_raw, host_flag, source_layout` |
| `interim/team_mapping.csv` | R4 | `team_original, noc_code, games_years, country_code, mapping_type, note` |
| `interim/fuzzy_review.csv` | R4 | `team, candidate, score, decision, reviewer` |
| `interim/medals_clean/games_<year>.csv` | R4 | `games_year, team_original, team_clean, country_code, mapping_type, rank_raw, gold, silver, bronze (int), total_raw, host_flag` |
| `interim/indicators_long.csv` | R5 | `country_code, year, population, gdp_usd` |
| `interim/medals_stacked.csv` | R5 | medals_clean columns plus `held_year, total_calc, indicator_available` |
| `final/medals_by_games_team.csv` | R2 | medals_stacked plus `name_common, region, subregion, population, gdp_usd` |
| `final/egypt_case_study.csv` | R2 | `games_year, team_original, gold, silver, bronze, total_calc, population, gdp_usd` |
| `final/efficiency_ranking.csv` | R5 | `country_code, name_common, games_year, total_calc, medals_per_million, medals_per_billion_gdp, rank` |

> **Note on counts.** R3 delivers gold, silver, bronze and total as **text** (after footnote cleaning). R4 converts them to numbers and rejects what does not convert, with a reason. This makes the check "total = gold + silver + bronze" compare the scraped value with the computed one for real.

---

## 7. Member sections
Each section lists when the member starts, what they receive and deliver, the files they own, their tasks in order (the IDs can be used directly as Trello cards), the definition of done, and defense preparation.

### R1: Files & Profiling Lead
**Stage:** Discovery, file ingestion, profiling, data-quality evidence, reproducibility

*You are the first person to open the data and the last to close the project. At the start you unblock everyone (games index, manifest helper, World Bank files); at the end you prove that the project runs from a clean copy.*

| | |
|---|---|
| **Starts** | Immediately, in parallel with R6 |
| **Receives** | - R6: repo skeleton and config (G0)<br>- R2, R3, R4: raw and rejected row counts for every source |
| **Delivers** | - `games_index.csv` and `register_file()` to R3, R2, R5 (G1)<br>- Raw World Bank files and MANIFEST to R4, R5 (G2)<br>- `row_counts.csv` and data-quality report to R6 for the README |
| **Difficulty** | 26 points |

**Files you own**
- `src/ingest_worldbank.py`
- `src/manifest.py` (register_file, verify_manifest)
- `src/profiling.py`
- `src/reconcile.py`
- `data/raw/MANIFEST.csv`
- `data/interim/games_index.csv`
- `reports/source_evaluation.md`
- `reports/data_quality_report.md`
- `reports/row_counts.csv`

**Tasks in order**

| ID | Task and details | Depends on | Done when | Pts |
|---|---|---|---|---|
| **T1.1** | **games_index.csv.** One row per Summer Olympics in scope. Columns: `games_year, held_year, games_name, url, status, include_in_scope, notes`. Mark cancelled Games (1916, 1940, 1944) and the 1906 intercalated Games, record that Tokyo 2020 was held in 2021 (`held_year` differs from `games_year`), and flag pages whose medal table is not on a standalone page. | R6 skeleton | Loads with pandas; every URL opens; scope decisions are written to config (R6). | 2 |
| **T1.2** | **manifest.py.** `register_file(path, source_url, retrieved_at_utc, rows, notes)` computes the sha256 and appends a MANIFEST row. `verify_manifest()` recomputes hashes and fails on any mismatch. | R6 skeleton | R2 and R3 use it for every raw file. Tested by changing one byte of a scratch file. | 3 |
| **T1.3** | **ingest_worldbank.py.** Download both World Bank bulk files by code (Population SP.POP.TOTL, GDP NY.GDP.MKTP.CD), plus the country metadata file if the archive has one. Save the originals untouched in `data/raw/` and read them skipping the metadata lines (the pack says 4). Output stays wide. | T1.2 | Both files in MANIFEST; year columns are numeric; wide CSVs in interim. | 3 |
| **T1.4** | **source_evaluation.md.** For each of the 3 sources: reliability, readability, cleanliness, longevity, the real defects you observed, and why it was chosen. | T1.3, first cached pages from R3 | Three sources documented with concrete examples, not generic text. | 2 |
| **T1.5** | **profiling.py and the “before” data-quality report.** Missingness, duplicates, ranges and plots for World Bank population, World Bank GDP, `countries_api` and `medals_parsed`. Every number comes from code. | Each source’s gate | One command regenerates the report with real numbers for every source. | 4 |
| **T1.6** | **Sample mode.** Define the `--sample N` convention for every downloader (the instructor may ask for a 10-record download), implement it for World Bank, and make sure R2 and R3 implement it too. | — | `python -m src.pipeline --download --sample 10` works for all three sources. | 2 |
| **T1.7** | **“After cleaning” data-quality report** with before/after comparison in the same report. | G6, G7 | Same plots before and after, side by side. | 3 |
| **T1.8** | **reconcile.py → row_counts.csv.** Per source: raw, rejected, final and the difference. The pipeline fails if raw ≠ final + rejected. | R4 rejected files, R2 merge logs | Table feeds the README “Row counts” section; difference is zero. | 3 |
| **T1.9** | **Fresh-copy test.** New clone, new virtualenv, offline, one command. Final row count and columns must match the README, and `verify_manifest()` must pass. | Everything else | Passes twice in a row on two different machines. | 3 |
| **T1.10** | **README sections:** Sources and Row counts. | T1.4, T1.8 | Both sections written and reviewed by R6. | 1 |

**Definition of done for the role**
- Every raw file has a MANIFEST row with sha256 and a UTC timestamp.
- No file in `data/raw/` is edited after registration.
- Every source has profiling both before and after cleaning, generated by code.
- The reconciliation really fails when a row goes missing (test it by deleting one on purpose).

**Defense preparation**

> **Official question:** No dedicated question among the official six, so expect a variation on your own code.
> **Open in your code:** `ingest_worldbank.py` (the skiprows logic) and `manifest.py` (the hash computation).

Variations you may be asked:
- Why skip the metadata lines in the World Bank file, and what happens to column types if you do not? (Change skiprows and re-run only that stage.)
- Pick a raw file, compute its hash and compare it with the manifest.
- Why do Games before 1960 have no population or GDP, and where does that show in your profiling?

**Common pitfalls**
- Forgetting to register API responses and cached Wikipedia pages (R2 and R3 call register_file, you verify they did).
- Hashing a file after line endings changed; always hash the original bytes.
- Typing numbers into the report by hand.

---

### R2: API & Integration Lead
**Stage:** REST Countries ingestion, every merge, Egypt case study

*Your work has two phases. First a small, independent API job and the merge tooling, plus help for R4 on country codes. Later, once the data is clean, you perform the merges that tie the whole project together.*

| | |
|---|---|
| **Starts** | Immediately |
| **Receives** | - R6: skeleton and config (G0)<br>- R1: `register_file()` (G1)<br>- R4: clean medals and team mapping (G6)<br>- R5: stacked medals and indicators (G7) |
| **Delivers** | - `countries_api.csv` to R4, R5 (G3)<br>- `merge_checked()` to the whole team<br>- `medals_by_games_team.csv` to R5, R6 (G8)<br>- `egypt_case_study.csv` to R5 |
| **Difficulty** | 27 points |

**Files you own**
- `src/http_utils.py`
- `src/fetch_restcountries.py`
- `src/integrate.py`
- `data/interim/countries_api.csv`
- `data/final/medals_by_games_team.csv`
- `data/final/egypt_case_study.csv`
- `reports/integration_report.md`
- `reports/teams_without_country.csv`

**Tasks in order**

| ID | Task and details | Depends on | Done when | Pts |
|---|---|---|---|---|
| **T2.1** | **http_utils.get_json().** Timeout, retries with exponential backoff, per-attempt logging, raw response saved and registered in the manifest. All values come from config. | R1 manifest | If the API refuses 5 times in a row, the pipeline stops with a clear message instead of continuing with partial data. | 3 |
| **T2.2** | **fetch_restcountries.py.** Request only the needed `fields` (name, cca2, cca3, cioc, region, subregion). Check the API docs, because the endpoint format can change. | T2.1 | Raw JSON saved and registered; `--sample` works. | 2 |
| **T2.3** | **Flatten.** Unpack the nested name into `name_common` and `name_official`, leave empty `cioc` as missing, and check that `cca3` is unique. | T2.2 | `countries_api.csv` has the contract columns. | 2 |
| **T2.4** | **merge_checked(left, right, on, expected, name).** Checks cardinality (for example `validate="many_to_one"`), logs left_rows, right_rows, matched, left_only, right_only and rows_after in a structured log, and raises if the cardinality is not the expected one. With unit tests. | — | Tests cover one-to-one, many-to-one, and a duplicate-key case that must fail. | 4 |
| **T2.5** | **Support R4’s mapping.** Prepare a reference table `cioc ↔ cca3 ↔ names` and report empty or duplicated codes to R4. | `countries_api.csv` | R4 can link an NOC code to a country without guessing. | 2 |
| **T2.6** | **Merge 1:** medals ⟕ countries on `country_code` (many-to-one). **Merge 2:** result ⟕ indicators on (`country_code`, `held_year` → `year`) (many-to-one). Both go through `merge_checked`. | G6, G7 | Row count after a left merge equals the count before; the log appears in the report. | 4 |
| **T2.7** | **teams_without_country.csv.** Every team with no current country (per R4’s mapping), with the years it competed. | T2.6 | Generated by code; matches rows with `mapping_type = no_current_country`. | 2 |
| **T2.8** | **egypt_case_study.csv.** Egypt at every Games: gold, silver, bronze, total, population and GDP, including the United Arab Republic period mapped to Egypt by R4’s table. | T2.6 | One row per Games Egypt entered; numbers match the source table. | 3 |
| **T2.9** | **integration_report.md.** Generated from the merge logs: keys, cardinality, match counts, row counts before and after. | T2.6 | No hand-typed numbers. | 2 |
| **T2.10** | **Figure 3.** Matched rows versus left-only and right-only rows in the main merge (sorted bar chart with title and axis labels). | T2.6 | Saved automatically to `reports/figures`. | 2 |
| **T2.11** | **Sample mode** for REST Countries and your **README section** (APIs and merge decisions). | — | `--sample` works; section reviewed. | 1 |

**Definition of done for the role**
- All settings (timeout, retries, base_url, fields) live in `config.yaml`, not in code.
- Every merge logs cardinality and counts before and after.
- A merge with a duplicated key on the right side raises an error (proved by a test).
- Figure 3 is drawn from the merge log, not from typed numbers.

**Defense preparation**

> **Official question:** Q5: Why ask the countries API for only some fields?
> **Open in your code:** `fetch_restcountries.py` (the fields parameter) and `http_utils.py` (retry and timeout).

Variations you may be asked:
- If the API refuses 5 times in a row, what does the pipeline do?
- Show the main merge: how many rows matched, how many came from one side only, and where is that logged?
- Change `expected` from many_to_one to one_to_one and show what fails.

**Common pitfalls**
- Joining on `year` instead of `held_year`, so Tokyo 2020 gets 2020 data.
- Assuming `cioc` exists for every country.
- Merging before checking that the key is unique on the country side.

---

### R3: Scraping & Text Lead
**Stage:** Wikipedia medal-table scraping and text features (regex), the hardest part of the project

*Your output sets the pace for R4, who is waiting for the parsed files. That is why you start immediately and why the parsers are your first priority. Once they are delivered you become a reviewer for R4 and R5.*

| | |
|---|---|
| **Starts** | Immediately, with the fetcher (before `games_index` arrives) |
| **Receives** | - R1: `games_index.csv` and `register_file()` (G1)<br>- R4: `reject_rows()` from cleaning_utils |
| **Delivers** | - `medals_parsed/games_<year>.csv` for every Games to R4, R1 (G5)<br>- `text_features.py` to R4 |
| **Difficulty** | 26 points |

**Files you own**
- `src/scrape_medals.py`
- `src/text_features.py`
- `tests/test_scraper.py`
- `tests/test_text_features.py`
- `tests/fixtures/` (one saved HTML page per layout)
- `data/raw/wikipedia/` (cache)
- `data/interim/medals_parsed/games_<year>.csv`
- `data/rejected/scrape_failures.csv`

**Tasks in order**

| ID | Task and details | Depends on | Done when | Pts |
|---|---|---|---|---|
| **T3.1** | **Ethical fetcher.** `fetch_page(url)`: robots.txt check (`urllib.robotparser`), descriptive User-Agent with a contact email, at least 1 second between requests, each page downloaded once and cached with a date, every later run reads the cache only. Register each page in the manifest. | R1 manifest | On a second run the number of live requests is 0 (visible in the log). | 4 |
| **T3.2** | **Layout detection.** `detect_layout(tables)` classifies each Games page by layout (columns, rank ties, host-marker style). An unknown layout is logged and does not stop the run. | First pages in the cache | Every Games in scope has a layout assigned in an internal table. | 3 |
| **T3.3** | **The parsers.** One function per layout, all returning **exactly the same columns**: `games_year, rank_raw, team_raw, team_text_clean, noc_code, gold, silver, bronze, total_raw, host_flag, source_layout`. Use pandas.read_html or bs4/lxml. Rank ties are kept as scraped. Counts stay as text after footnote cleaning; R4 converts them to numbers. | T3.1, T3.2 | Each Games produces a parsed file with identical columns and the row count is logged. | 8 |
| **T3.4** | **text_features.py.** `strip_footnotes`, `strip_host_marker`, `extract_noc_code` (3-letter regex), `normalize_team_name`. The original text stays in `team_raw`. | Samples of parsed data | Each function has a docstring and tests on real examples from the pages. | 4 |
| **T3.5** | **Tests (pytest).** A fixture page per layout, a test that every parser returns the same columns, and regex cases. This is required for the “tested text and pattern features” grading item. | T3.3, T3.4 | `pytest` is green and runs from the pipeline. | 3 |
| **T3.6** | **Failure handling.** A missing page or unknown layout becomes a row in `scrape_failures.csv` with a `reject_reason`, and the pipeline continues. | R4 reject_rows | One failed page never stops the run, and it is counted in the row counts. | 2 |
| **T3.7** | **Sample mode.** `--sample 2` fetches only two Games. | — | Runs without problems on a small sample. | 1 |
| **T3.8** | **README section** (Scraping and Text), then act as buddy reviewer for R4 and R5 and help R4 with odd layouts. | — | Section reviewed; review comments recorded on PRs. | 1 |

**Definition of done for the role**
- Every page is downloaded once and reruns read the cache.
- Every parser returns the same columns (checked by an automated test).
- The regex functions have tests on real examples.
- Games in scope = parsed files + rows in scrape_failures; nothing silently disappears.

**Defense preparation**

> **Official question:** Q2: Two tables have different layouts. Show how both end up with the same columns.
> **Open in your code:** `detect_layout`, two parsers side by side, and the same-columns test.

Variations you may be asked:
- Show a page where the parser failed and what happened to it.
- How do you strip a host marker and a footnote from a team name? Live example.
- Where in the code do you wait between requests, and how do you know a rerun never touches the live site?

**Common pitfalls**
- Relying on column position instead of column names.
- Converting counts to int inside the scraper (that is R4’s job), so rows are lost without anyone noticing.
- Forgetting rank ties.
- The table you need is not always the first one on the page; select it by its columns.

---

### R4: Cleaning Lead
**Stage:** Missing-value policy, historical team mapping, fuzzy review, dedup, changelog, rejected rows

*You own the quality core of the project. You begin with small tools everyone needs (changelog and reject helpers), then clean the World Bank files, and once R3 delivers you build the historical mapping and hand over `medals_clean`, which everything downstream relies on.*

| | |
|---|---|
| **Starts** | Immediately with the utilities; main work begins after G2 and G5 |
| **Receives** | - R1: raw World Bank files (G2)<br>- R2: `countries_api.csv` and the cioc crosswalk (G3)<br>- R3: `medals_parsed` (G5) |
| **Delivers** | - `cleaning_utils.py` to everyone<br>- `wb_*_clean_wide.csv` to R5 (G4)<br>- `team_mapping.csv` and `medals_clean/` to R5, R2 (G6)<br>- Figures 1 and 2 |
| **Difficulty** | 27 points |

**Files you own**
- `src/cleaning_utils.py` (log_step, reject_rows)
- `src/clean.py`
- `src/team_mapping.py`
- `data/interim/team_mapping.csv`
- `data/interim/fuzzy_review.csv`
- `data/interim/wb_*_clean_wide.csv`
- `data/interim/medals_clean/games_<year>.csv`
- `data/rejected/*.csv`
- `reports/cleaning_changelog.csv`

**Tasks in order**

| ID | Task and details | Depends on | Done when | Pts |
|---|---|---|---|---|
| **T4.1** | **cleaning_utils.py.** `log_step(step, column, rule, rows_affected, before, after)` appends to `cleaning_changelog.csv`; `reject_rows(df, reason, source)` saves to `data/rejected` with a `reject_reason` column. | R6 skeleton | R3 and R5 use both without modification. | 3 |
| **T4.2** | **Missing-value policy**, written and implemented. Suggested starting point to adjust: missing or non-numeric medal counts are rejected with a reason; missing population or GDP stays NaN (no filling, no interpolation); zero is not missing (a real zero is different from an absent value); Games before World Bank coverage are NaN and documented. | — | Policy is in a file, applied in code and linked to changelog rows. | 3 |
| **T4.3** | **Clean the World Bank wide files.** Remove regional totals (for example with the country metadata file, where an empty Region marks an aggregate, or a reviewed list of codes), send them to rejected with reason `aggregate`, and standardise country codes. | R1 raw files | `wb_*_clean_wide.csv` has no aggregates and the rejected count is logged. | 3 |
| **T4.4** | **Team inventory.** Every unique pair `(noc_code, team_text_clean)` across all Games with counts and years. | Sample from R3 | Inventory is regenerated by code. | 2 |
| **T4.5** | **Historical team mapping.** Columns `team_original, noc_code, games_years, country_code, mapping_type, note`. Types: `same`, `renamed` (for example United Arab Republic → Egypt), `successor`, `no_current_country`. Cases to discuss as a team: Soviet Union, Unified Team, ROC, East and West Germany, Czechoslovakia, Yugoslavia. Suggested rule: map to a current country only when there is a clear single successor, and write the reason for every decision. Two other members review the table. | R3 parsed, R2 crosswalk | Every team in the inventory has a row and a mapping_type. | 5 |
| **T4.6** | **Matching order.** (1) `noc_code` ↔ `cioc` from the API, (2) the manual mapping table, (3) fuzzy name match for the rest (`difflib`, threshold in config). Every fuzzy match is written to `fuzzy_review.csv` (name, candidate, score, decision, reviewer) and none is used before it is reviewed. | T4.4, T4.5 | The threshold has a written reason; the review file shows both accepted and rejected examples. | 5 |
| **T4.7** | **Numeric coercion and dedup.** Convert gold, silver, bronze to int (failures go to rejected). Duplicate `(games_year, team)` handled by a documented rule. Mixed teams and the Refugee or Independent teams stay as `no_current_country` instead of being dropped. | T4.6 | No duplicate (Games, team) after cleaning. | 2 |
| **T4.8** | **Complete the changelog** and make rejected rows reconcile with R1’s row counts. | R1 reconcile | Every step that changed rows has a changelog line and the numbers match. | 1 |
| **T4.9** | **Figure 1:** share of missing values per column before and after cleaning. **Figure 2:** main numeric column before and after (suggestion: population before and after removing aggregates). | T4.3, T4.7 | Both are generated by the pipeline, sorted, titled and labelled. | 2 |
| **T4.10** | **README section:** Key cleaning decisions (5 to 8, each with its reason, including the missing-value rule and the fuzzy threshold). | — | Decisions match the changelog. | 1 |

**Definition of done for the role**
- Every dropped row exists in `data/rejected` with a reason.
- raw = final + rejected for every source (R1 verifies).
- Every fuzzy match is reviewed and recorded.
- The original team name is preserved at every stage.

**Defense preparation**

> **Official question:** Q1: How did you handle the Soviet Union and the Unified Team in your mapping?
> **Open in your code:** The relevant rows of `team_mapping.csv` and the matching order in `team_mapping.py`.

Variations you may be asked:
- Show a fuzzy match you accepted: its score and its review.
- Change the threshold and re-run only the matching stage: what changed?
- Why did you not map ROC or the Unified Team the same way as United Arab Republic?

**Common pitfalls**
- Automatically mapping to a successor country with no written decision.
- Fuzzy matching without review (silent errors nobody notices).
- Dropping rows without a rejected file or a reason.
- Cleaning numbers so that NaN quietly becomes 0.

---

### R5: Dates & Transformation Lead
**Stage:** Reshaping, year alignment, analysis and the project-specific figures

*You start early with work that does not depend on scraping (World Bank reshape and year logic) and build the stacking code and figures on a small sample. When the real data arrives, the work is mostly re-running what you have already tested.*

| | |
|---|---|
| **Starts** | Immediately, with the reshape prototype and year logic |
| **Receives** | - R1: `games_index.csv` (G1)<br>- R4: `wb_*_clean_wide.csv` (G4) and `medals_clean` (G6)<br>- R2: merged dataset (G8) |
| **Delivers** | - `indicators_long.csv` and `medals_stacked.csv` to R2 (G7)<br>- `efficiency_ranking.csv` and 3 figures to R6 (G9)<br>- `plot_utils.py` to R4 and R2 |
| **Difficulty** | 26 points |

**Files you own**
- `src/transform.py`
- `src/analysis.py`
- `src/plot_utils.py`
- `src/figures.py`
- `data/interim/indicators_long.csv`
- `data/interim/medals_stacked.csv`
- `data/final/efficiency_ranking.csv`
- `data/rejected/invalid_dates.csv`
- `reports/visualization_notes.md`
- `reports/figures/`

**Tasks in order**

| ID | Task and details | Depends on | Done when | Pts |
|---|---|---|---|---|
| **T5.1** | **Reshape World Bank.** `wide_to_long()` turns one column per year into one row per (country_code, year) for population and GDP, then combines them into `indicators_long.csv`. Log the shape before and after every step (a likely defense question). | G4 | Shapes before and after are logged and dtypes are correct (year is int). | 4 |
| **T5.2** | **Year alignment.** Each Games has `games_year` and `held_year`; indicator joins use `held_year`. Years are converted with explicit rules and failures go to `invalid_dates.csv`. Games before World Bank coverage get `indicator_available = False`. | G1 | No implicit year conversion; invalid rows are counted in row counts. | 3 |
| **T5.3** | **Stack.** Combine all `medals_clean` files into one table and add `total_calc = gold + silver + bronze` (keep scraped `total_raw` beside it). Write it first against parsed data as a sample. | G6 for the real version | Row count equals the sum of the per-Games files and is logged. | 4 |
| **T5.4** | **analysis.py.** `medals_per_million = total_calc / (population / 1e6)` and `medals_per_billion_gdp = total_calc / (gdp / 1e9)`, guarded against zero and NaN. Documented decisions: ranking for one Games or cumulative, and a minimum for tiny countries. Output: `efficiency_ranking.csv`. | G8 | All columns computed; NaN stays NaN (never 0). | 4 |
| **T5.5** | **plot_utils.py.** Shared helpers: title, axis labels with units, sorted categories, no pie charts, save to `reports/figures`, all with `DataFrame.plot` and numbers from the pipeline. | — | R4 and R2 use it for their figures. | 2 |
| **T5.6** | **Three project figures.** (1) Egypt’s medals across all Games (bar). (2) Medals against GDP for one recent Games on log scales (scatter; exclude zero values because log is undefined for them, and say so in the notes). (3) Top 15 countries by medals per million (horizontal bars). Build a first version on sample data early. | G8, `egypt_case_study` | All three are generated automatically with log scale on the required axes. | 6 |
| **T5.7** | **visualization_notes.md.** A 1 to 2 sentence finding under each of the 6 figures (R4 and R2 send you their findings). | All figures | Findings come from pipeline numbers. | 2 |
| **T5.8** | **README section:** Figures. | T5.7 | Reviewed. | 1 |

**Definition of done for the role**
- Every figure has a title, labelled axes with units and sorted categories, and no pie charts.
- Every number in the notes comes from code.
- No join on the wrong year (Tokyo 2020 is the test case).
- Missing population or GDP is never turned into 0.

**Defense preparation**

> **Official question:** Q3: Why do you need population for the Games year and not the latest year? Q6: Why a log scale on the scatter?
> **Open in your code:** `assign_years` (held_year) and the scatter in `figures.py`.

Variations you may be asked:
- Show the shape of the World Bank file before and after the reshape.
- This Games got no population: why, and how does that affect the ranking?
- Change the Games year used for the scatter and regenerate only that figure.

**Common pitfalls**
- Comparing 1900 medals with 2024 population.
- Log scale with zero values (inf, or a row silently removed).
- Computing per million on `total_raw` instead of `total_calc`.
- Egypt in 1960 (United Arab Republic) disappearing from the figure if the mapping is not used.

---

### R6: Validation & Publishing Lead
**Stage:** Skeleton, config, logging, pipeline.py, validation, README, data dictionary, schedule plan

*You are the first to finish (the skeleton opens the road for everyone) and the last (the final delivery). In between you run the regular integration build and write validation checks as outputs appear, instead of waiting for the final data.*

| | |
|---|---|
| **Starts** | Immediately, and first: everyone is waiting for the skeleton |
| **Receives** | - Every member: their files and any new config keys<br>- R1: `row_counts.csv`<br>- Everyone: README sections |
| **Delivers** | - Skeleton, config and logging to everyone (G0)<br>- `pipeline.py`, kept up to date as stages arrive<br>- `validation_report.md`<br>- README, data dictionary and `schedule.md` (final delivery) |
| **Difficulty** | 27 points |

**Files you own**
- `config.yaml` and `src/config.py`
- `src/logging_setup.py`
- `src/pipeline.py`
- `src/validate.py`
- `requirements.txt`
- `README.md`
- `data/final/data_dictionary.csv`
- `schedule.md`
- `reports/validation_report.md`
- `logs/pipeline.log`

**Tasks in order**

| ID | Task and details | Depends on | Done when | Pts |
|---|---|---|---|---|
| **T6.1** | **Skeleton.** Exactly the pack’s structure (folders and empty files), a `.gitignore`, and `requirements.txt` with pinned versions (pandas, requests, beautifulsoup4, lxml, openpyxl, matplotlib, pyyaml, pytest). | — | Any member can clone, `pip install -r requirements.txt` and run. | 3 |
| **T6.2** | **config.yaml and config.py.** Paths, the personal twist (range of Games from the instructor), scraper settings (user_agent, delay, cache_dir), API settings (base_url, timeout, retries, backoff), thresholds (fuzzy, minimum medals), `figure_games_year`. Each member adds their keys through a PR. | — | No hard-coded value remains in the code. | 2 |
| **T6.3** | **logging_setup.** `logs/pipeline.log` plus console, every timestamp in UTC. | — | Each step logs a UTC timestamp. | 1 |
| **T6.4** | **pipeline.py.** One command runs the stages in order (ingest → scrape → clean → transform → integrate → analysis → validate → figures). Modes: `--offline` (default, from saved raw only), `--download`, `--stage <name>` (re-run a single stage from saved data, which the instructor may request), `--sample N`. | All members | `python -m src.pipeline` runs on a clean copy at every integration run. | 4 |
| **T6.5** | **validate.py.** A check registry (each check has a name, passed, failing_rows) and the 10 checks in section 8, written as the data arrives against the contract. Outputs `validation_report.md` and failing-row files. | Gates (sample first) | At least 8 checks pass, and each has a deliberately failing test proving it works. | 6 |
| **T6.6** | **Regular integration run, PR review and Trello.** On a fixed recurring schedule, run the full pipeline on a clean copy and report what works and what broke. Review PRs and check that commits are spread across all 6 members. | All members | A short run report each time (working / broken where). | 3 |
| **T6.7** | **data_dictionary.csv.** For every column in the final dataset: name, type, description, source, example, allowed values. | Final dataset | Every final column appears in the dictionary (automated check). | 3 |
| **T6.8** | **README (2 to 3 pages).** The 8 official sections in order: Question, Sources, How to run, Row counts, Key cleaning decisions, Figures, Limitations, Team roles. Merge each member’s part and review it. | Member sections | The “How to run” command works exactly as written. | 3 |
| **T6.9** | **schedule.md.** Cron or Task Scheduler plan and the retry plan. | — | Written and consistent with config. | 1 |
| **T6.10** | **Final check.** Row count and columns of the final dataset match the README (together with R1). | T1.9 | Exact match. | 1 |

**Definition of done for the role**
- `python -m src.pipeline` runs offline from a clean copy with a single command.
- The log is entirely in UTC.
- Every check has a line in the validation report (passed / failing_rows).
- The README is at most 3 pages and matches reality.

**Defense preparation**

> **Official question:** Q4: How do you check that total equals gold plus silver plus bronze, and what did you find?
> **Open in your code:** The total check in `validate.py` and its failing-rows file.

Variations you may be asked:
- Run only the validation stage from the saved data.
- If a check fails, what does the pipeline do, and why?
- Show the log and point at a UTC timestamp.

**Common pitfalls**
- Building validation only at the end (build it as stages arrive, on sample data).
- Stale numbers in the README.
- A run command that depends on a notebook or on a path from your machine.

---

## 8. Validation checks
At least 8 checks are required. These are 10; each one produces a name, passed and failing_rows in `validation_report.md`. R6 builds them and the others feed them.

| # | Check | Data checked | Fed by |
|---|---|---|---|
| 1 | `total_raw` = `gold + silver + bronze` (scraped vs computed) | medals_stacked | R3 (total_raw), R5 (total_calc) |
| 2 | No negative medal counts | medals_stacked | R4 |
| 3 | Each (Games, team) appears once | medals_stacked | R4 (dedup) |
| 4 | Every `games_year` exists in games_index with a held status | medals_stacked | R1 |
| 5 | Every team has a `country_code` or is flagged `no_current_country` | medals_clean | R4 |
| 6 | Population greater than zero where present | indicators_long | R4, R5 |
| 7 | GDP greater than zero where present | indicators_long | R4, R5 |
| 8 | No duplicate (country_code, year) in indicators | indicators_long | R5 |
| 9 | No regional aggregates in the final dataset | final | R4 |
| 10 | raw = final + rejected for every source | row_counts.csv | R1 |

## 9. The six figures
| Figure | Owner | Chart type |
|---|---|---|
| Egypt's medals across all Games | R5 | Bar chart |
| Medals against GDP for one recent Games, log scale | R5 | Scatter |
| Top 15 countries by medals per million people | R5 | Horizontal bars, sorted |
| Share of missing values per column, before and after cleaning | R4 | Horizontal bars |
| Main numeric column before and after cleaning | R4 | Histogram or box plot |
| Rows matched vs rows from one side only in the main merge | R2 | Bar chart |

All figures use pandas plotting, are produced by the pipeline, have a title, axis labels with units and sorted categories, and no pie charts. R5 collects them in `figures.py` and writes the notes (each member sends the finding for their figure).

> **Team decision.** The pack names R5 as the owner of all 6 figures. This plan gives Figures 1 and 2 to R4 and Figure 3 to R2 to spread the load. If you prefer to follow the pack literally, move them all to R5 and give R5 less elsewhere. Decide this at the kickoff.

## 10. Grading coverage matrix
The team submission is worth 5 marks and each item is all-or-nothing, so every point inside an item must be satisfied.

| Item | Requirement | Owner |
|---|---|---|
| Ingestion & provenance | All 3 sources fetched by code from public links; raw snapshots; manifest with hashes | R1 (World Bank, manifest), R2 (API), R3 (Wikipedia) |
|  | API retries and timeouts | R2 |
|  | Ethical scraper with cached pages | R3 |
| Profiling & cleaning | Quality report with real numbers | R1 |
|  | Written missing-value policy; reviewed fuzzy matches | R4 |
|  | Changelog and rejected rows reconcile with row counts | R4 and R1 |
| Dates, transformation & text | Explicit year conversion with invalid values logged; tidy reshaping | R5 |
|  | Text and pattern features with tests | R3 |
| Integration & validation | Every merge checks cardinality and match counts, with row counts before and after | R2 |
|  | At least 8 validation checks with a pass/fail report | R6 |
| Visualization & publishing | At least 6 pandas figures with notes | R5 (plus R4 and R2) |
|  | One-command run from a fresh copy | R6, tested by R1 |
|  | Logging, config, README, data dictionary | R6 |

**Project-specific deliverables:** the historical team mapping table (R4), the medals dataset by Games and team (R2, built from R5 and R4), and the efficiency ranking (R5).

**Defense questions by owner**

| Official question | Owner | Notes |
|---|---|---|
| Q1  Soviet Union and Unified Team | R4 | Matching and mapping |
| Q2  Different layouts, same columns | R3 | Scraper |
| Q3  Population for the Games year | R5 | Year alignment |
| Q4  total = gold + silver + bronze | R6 | Validation |
| Q5  Why request only some API fields | R2 | API |
| Q6  Log scale on the scatter | R5 | Figures |
| No official question for R1 | R1 | Gets a variation: skiprows, manifest hash, missing coverage before 1960 |

## 11. Team rules
- **Trello.** Every task (T1.1 to T6.10) is a card. Columns: Backlog, In progress, Review, Done, Blocked. A Blocked card says who it waits for and which file.
- **Git.** One branch per member, a pull request before merging, and a different member reviews it. Small, regular commits from all 6 members across the whole semester (one big commit at the end is a red flag).
- **Raw is sacred.** Never edit a file in `data/raw/` after it is registered; any re-download is registered again.
- **Contract changes** are announced in the group before they are made.
- **Numbers come from code.** No hand-typed number in any report or in the README.
- **Buddy review.** R1↔R6, R2↔R5, R3↔R4. Everyone must be able to explain their buddy's code.
- **Dead source.** If a source stops working, switch to an equivalent one and document it in `source_evaluation.md` (no penalty).
- **Defense questions are individual.** At least one is about your own part; the other can come from anywhere.

## 12. Checklist before the defense
- [ ] The MANIFEST hashes match the files (the instructor re-hashes two of them).
- [ ] The pipeline runs with one command, offline, from the saved raw data, and the row count and columns match the README.
- [ ] raw = final + rejected for every source.
- [ ] Everyone can trace 3 random final rows back to their raw records and every changelog step that touched them.
- [ ] You can change a setting and re-run a single stage (`--stage`) from saved data.
- [ ] You can run the download step on a 10-record sample (`--sample 10`).
- [ ] The 6 figures are generated automatically and each has a note.
- [ ] Commits from all 6 members are visible and spread across the semester.

## 13. Things to confirm yourselves
- **The personal twist.** Ask the instructor immediately; it sets the range of Games and so the workload of R3 and R4.
- **Tokyo 2020 was held in 2021.** Verify `held_year`; it affects the join with population and GDP.
- **World Bank data starts around 1960.** Games before that have no per-million or per-GDP values. State this in Limitations rather than guessing.
- **Wikipedia pages.** Check the medal-table page name for every Games yourselves. Some older Games may have the table inside the Games page itself, and layouts differ.
- **Download links and API endpoints** (World Bank bulk files, REST Countries) can change format. Check the docs before fixing them in config.
- **Historical mapping decisions** (Soviet Union, Unified Team, ROC and others) belong to the whole team, not only to R4. Discuss them and write down the reason.
