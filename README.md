# Project 7: Olympic Games Medals & Country Indicators

## Question

## Sources

| Source | URL | Data and retrieval method | Observed quality limits |
|---|---|---|---|
| Wikipedia Summer Olympics medal tables | `https://en.wikipedia.org/wiki/{year}_Summer_Olympics_medal_table` | One cached HTML page per Games; offline parsing writes `data/interim/medals_parsed/games_<year>.csv`. Live requests use the robots checker and configured delay. | The offline run parsed 1,431 rows across 30 Games pages. Header-derived layouts differed (22 `type1`, 8 `type2`); visible footnotes and host markers occur in team cells. The 2024 totals row says 91 NOCs while 92 rows parse; 1904 parses 8 rows and agrees with its declared count. No cell contained an explicit parenthetical NOC code; codes were resolved from the separate exact-name/year reference crosswalk. |
| World Bank bulk CSV | `https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?downloadformat=csv` and `https://api.worldbank.org/v2/country/all/indicator/NY.GDP.MKTP.CD?downloadformat=csv` | ZIP archives are retained under `data/raw/`; offline ingestion skips the configured metadata lines, removes empty unnamed columns, and writes interim tables plus `wb_country_metadata.csv`. | The retained tables each have 266 rows and 70 columns. The series begins in 1960; missing values are retained rather than imputed. |
| REST Countries v3.1 | `https://restcountries.com/v3.1/all?fields=name,cca2,cca3,cioc,region,subregion` | `--download` stores the complete JSON response; flattening writes the country and crosswalk CSVs. Offline mode requires the saved response. | No local REST Countries response or flattened output is present in this workspace, so this offline run cannot report current missing-`cioc` counts. The code preserves missing `cioc` and does not infer it. |

See [`reports/source_evaluation.md`](reports/source_evaluation.md) for the source assessment and observed defects.

The auxiliary [NOC code crosswalk](data/reference/noc_code_crosswalk.csv) is a source-attributed snapshot of the published IOC country-code list, with year-specific event-page entries for ambiguous historical labels. The scraper uses exact normalized team-name and Games-year matches only; it does not fuzzy-match or infer codes. The crosswalk resolves all 1,431 parsed rows in the current cached scope, including the historical code `RU1`.

## How to run

Install the pinned dependencies, then run from the repository root:

```powershell
python -m pip install -r requirements.txt
python -m src.pipeline --help
python -m src.pipeline --offline --stage ingest
python -m src.pipeline --download --sample 10 --stage ingest
```

Role 2 (API & integration) commands:

```powershell
python -m src.pipeline --download --stage ingest              # World Bank + REST Countries (full)
python -m src.pipeline --offline --stage ingest               # reuse saved raw files, no network
python -m src.pipeline --download --sample 10 --stage ingest  # REST Countries sample -> countries_api_sample.csv
python -m src.pipeline --offline --stage integrate            # merges, Egypt case study, report, Figure 3
python -m pytest tests/test_http_utils.py tests/test_fetch_restcountries.py tests/test_integrate.py
```

`--sample N` means each downloader processes the first N country rows in its interim output; None means the full dataset. Raw downloads remain complete.

REST Countries sample mode: the raw JSON is always stored in full, but only the first N countries are written, to `data/interim/countries_api_sample.csv` (and `country_crosswalk_sample.csv`). The production `countries_api.csv` is never replaced by a sample run. `integrate --sample N` uses the first N medal rows and writes below `data/final/sample/` and `reports/sample/`.

## REST Countries API (R2)

- Endpoint: `https://restcountries.com/v3.1/all?fields=name,cca2,cca3,cioc,region,subregion` (v3.1 requires `fields` on `/all`, maximum 10). Base URL, fields, timeout, retries and backoff are read from `config.yaml` (`api.*`).
- Raw response: `data/raw/restcountries_all.json`, registered in `data/raw/MANIFEST.csv`.
- Output: `data/interim/countries_api.csv` with columns `cca3, cca2, cioc, name_common, name_official, region, subregion`. `cca3` must be unique (otherwise ingestion fails). Missing `cioc` stays empty/NaN and is never guessed.
- Retries: `api.retries` is the maximum number of attempts; before attempt n (n >= 2) the code waits `backoff_factor * 2^(n-2)` seconds. Timeouts, connection errors, HTTP 5xx/408/425/429 and invalid JSON are retried; other 4xx errors fail at once. After the last attempt `HTTPFetchError` is raised and the pipeline stops rather than continue with incomplete data.

## Country-code mapping (R2 -> R4)

- `data/interim/country_crosswalk.csv` (cioc, cca3, cca2, names, `status`, `notes`) is the reference table for R4's historical team mapping. `status` is `ok`, `missing_cioc` or `duplicate_cioc`; see `reports/country_crosswalk_report.md`.
- Historical IOC teams (e.g. URS, GDR, EUN) are not in the API. R3 assigns an NOC code only from the source cell or exact year-aware reference crosswalk; R4 still decides whether and how a historical team maps to a current country in `team_mapping.csv` (`mapping_type`, including `no_current_country`).

## Integration (R2)

Inputs (must exist): `data/interim/medals_stacked.csv`, `countries_api.csv`, `indicators_long.csv`, `games_index.csv` (plus `team_mapping.csv` only if medals have no `country_code` yet). If any are missing the stage lists them and exits with code 2 (single stage) or is skipped with an error (full run).

| Merge | Keys | Cardinality |
|---|---|---|
| medals_stacked LEFT JOIN countries_api | `country_code` = `cca3` | many_to_one |
| result LEFT JOIN indicators_long | `country_code` + `held_year` = `year` | many_to_one |

Both use `merge_checked()`, which rejects duplicate right keys, never lets missing keys match, and keeps the left row count.

`held_year` (not `games_year`) is used for World Bank years because Tokyo 2020 was held in 2021.

Outputs: `data/final/medals_by_games_team.csv`, `reports/teams_without_country.csv`, `data/final/egypt_case_study.csv`, `reports/integration_report.md`, `reports/figures/figure_3_merge_counts.png` (all generated from the merge log in `data/interim/merge_log.json`). The final table preserves the `medals_stacked` columns and adds `name_common`, `region`, `subregion`, `population`, and `gdp_usd`.

## Row counts

The validation stage writes `reports/row_counts.csv` with columns `source, raw, final, rejected, difference`. Pending sources whose downstream outputs are unavailable are logged and skipped; no counts are fabricated.

| Source | Raw rows | Final rows | Rejected rows | Difference |
|---|---:|---:|---:|---:|
| wb_population | 266 | 266 | 0 | 0 |
| wb_gdp | 266 | 266 | 0 | 0 |

<!-- final-table-contract
path=data/final/medals_by_games_team.csv
rows=pending
columns=pending
-->

The final-table contract remains pending until the R4/R5 cleaning and stacking outputs are available. Run `python scripts/fresh_copy_test.py` after those dependencies are delivered to compare the generated final table with this block.

## Key cleaning decisions

## Figures

## Limitations

## Team roles
