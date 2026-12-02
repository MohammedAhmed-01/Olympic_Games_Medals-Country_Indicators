# Project 7: Olympic Games Medals & Country Indicators

## Question

## Sources

| Source | Data used | Local handling and known quality limits |
|---|---|---|
| Wikipedia Summer Olympics medal tables | Games-year team medal tables | Cached HTML is parsed offline into `data/interim/medals_parsed/games_<year>.csv`. Table structures span three detected eras; source footnotes and markers are retained in `team_raw` and represented separately. The cached 2024 table has a totals-row entry-count mismatch documented in `reports/scraping_report.md`. |
| World Bank bulk CSV | Population (`SP.POP.TOTL`) and GDP (`NY.GDP.MKTP.CD`) | Raw ZIPs are retained under `data/raw/`; ingestion skips metadata lines and removes empty unnamed columns. The series begins in 1960, and missing values are not imputed. |
| REST Countries v3.1 | Current ISO/IOC country codes and regional metadata | The response is flattened to `countries_api.csv`; `cca3` uniqueness is checked and missing `cioc` values are preserved rather than inferred. There is no local REST Countries snapshot in this workspace, so its live response and missing-code counts are not included in the offline evaluation. |

See [`reports/source_evaluation.md`](reports/source_evaluation.md) for the source assessment and observed defects.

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
- Historical IOC teams (e.g. URS, GDR, EUN) are not in the API and are not guessed here; R4 decides them in `team_mapping.csv` (`mapping_type`, including `no_current_country`).

## Integration (R2)

Inputs (must exist): `data/interim/medals_stacked.csv`, `countries_api.csv`, `indicators_long.csv`, `games_index.csv` (plus `team_mapping.csv` only if medals have no `country_code` yet). If any are missing the stage lists them and exits with code 2 (single stage) or is skipped with an error (full run).

| Merge | Keys | Cardinality |
|---|---|---|
| medals_stacked LEFT JOIN countries_api | `country_code` = `cca3` | many_to_one |
| result LEFT JOIN indicators_long | `country_code` + `held_year` = `year` | many_to_one |

Both use `merge_checked()`, which rejects duplicate right keys, never lets missing keys match, and keeps the left row count.

`held_year` (not `games_year`) is used for World Bank years because Tokyo 2020 was held in 2021.

Outputs: `data/final/medals_by_games_team.csv`, `reports/teams_without_country.csv`, `data/final/egypt_case_study.csv`, `reports/integration_report.md`, `reports/figures/figure_3_merge_counts.png` (all generated from the merge log in `data/interim/merge_log.json`).

## Row counts

The validation stage writes `reports/row_counts.csv`. Counts are included only when both the raw archive and ingested table are available; downstream sources that are still pending are logged and skipped.

| Source | Raw rows | Ingested/final rows | Rejected rows |
|---|---:|---:|---:|
| population | 266 | 266 | 0 |
| gdp | 266 | 266 | 0 |

## Key cleaning decisions

## Figures

## Limitations

## Team roles
