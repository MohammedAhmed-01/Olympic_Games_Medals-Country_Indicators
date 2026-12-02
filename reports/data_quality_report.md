# Data Quality Report

## wb_population

- Shape: 266 rows x 70 columns
- Duplicate rows: 0
- Populated year coverage: 1960 to 2025

### Columns with highest missing share

| Column | Missing | Missing share |
|---|---:|---:|
| 1960 | 2 | 0.8% |
| 1961 | 2 | 0.8% |
| 1962 | 2 | 0.8% |
| 1963 | 2 | 0.8% |
| 1964 | 2 | 0.8% |

## wb_gdp

- Shape: 266 rows x 70 columns
- Duplicate rows: 0
- Populated year coverage: 1960 to 2025

### Columns with highest missing share

| Column | Missing | Missing share |
|---|---:|---:|
| 1960 | 114 | 42.9% |
| 1961 | 111 | 41.7% |
| 1962 | 109 | 41.0% |
| 1963 | 109 | 41.0% |
| 1964 | 109 | 41.0% |

## countries_api

- Profile unavailable: input file is pending.

## medals_parsed

- Shape: 1431 rows x 11 columns
- Games-year coverage: 1896 to 2024
- Duplicate `(games_year, team_raw)` rows: 0
- Missing `noc_code`: 0/1431 (0.0%)

### Columns with highest missing share

| Column | Missing | Missing share |
|---|---:|---:|
| rank_raw | 373 | 26.1% |
| games_year | 0 | 0.0% |
| team_raw | 0 | 0.0% |
| team_text_clean | 0 | 0.0% |
| noc_code | 0 | 0.0% |

### Numeric-looking checks for text medal counts

| Column | Populated | Numeric-looking | Other text |
|---|---:|---:|---:|
| gold | 1431 | 1431 | 0 |
| silver | 1431 | 1431 | 0 |
| bronze | 1431 | 1431 | 0 |
| total_raw | 1431 | 1431 | 0 |
