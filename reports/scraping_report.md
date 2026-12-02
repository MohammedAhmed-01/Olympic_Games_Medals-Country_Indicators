# Scraping Report — Role 3: Scraping & Text Lead

Generated: 2026-11-30T20:17:25Z

## Summary

| Metric | Value |
|--------|-------|
| Games pages in scope | 30 |
| Pages read from cache | 0 |
| Pages downloaded (live) | 30 |
| Pages failed | 0 |
| Total medal rows extracted | 1431 |
| Distinct Games years | 30 |
| Layout types detected | 1 (type1) |

## Table Layouts Detected

| Layout | Pages |
|--------|-------|
| type1 | 1431 |

## Rows Extracted per Games Year

| games_year | rows |
|------------|------|
| 1896 | 11 |
| 1900 | 19 |
| 1904 | 8 |
| 1908 | 19 |
| 1912 | 19 |
| 1920 | 22 |
| 1924 | 27 |
| 1928 | 33 |
| 1932 | 28 |
| 1936 | 32 |
| 1948 | 38 |
| 1952 | 43 |
| 1956 | 38 |
| 1960 | 44 |
| 1964 | 41 |
| 1968 | 44 |
| 1972 | 48 |
| 1976 | 41 |
| 1980 | 36 |
| 1984 | 47 |
| 1988 | 52 |
| 1992 | 64 |
| 1996 | 79 |
| 2000 | 80 |
| 2004 | 74 |
| 2008 | 87 |
| 2012 | 86 |
| 2016 | 86 |
| 2020 | 93 |
| 2024 | 92 |

## Layout Descriptions

- **type1** — Modern wikitable sortable (≈ 2000–present). Columns: Rank, Team (NOC), Gold, Silver, Bronze, Total.
- **type2** — Mid-era plain wikitable (≈ 1960–1996). Columns: Rank, Nation, Gold, Silver, Bronze, Total.
- **type3** — Early-era plain wikitable (≈ 1896–1956). Columns: Nation, Gold, Silver, Bronze, Total (Rank may be absent).

## Known Limitations

- Rows with zero medals in all three columns are dropped (they would inflate team counts).
- The "Totals" summary row at the bottom of each table is excluded.
- NOC codes in parentheses (e.g. '(USA)') are stripped; `team_original` retains the linked team name from Wikipedia.
- Some early Games (1896–1912) may have footnotes in the team column that require manual review by Role 4.
- Live scraping requires a real email address in config.yaml → scraper.user_agent.
- This report reflects the last run only; re-run to update counts.