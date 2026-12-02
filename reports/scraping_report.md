# Scraping Report — Role 3: Scraping & Text Lead

Generated: 2026-12-02T13:52:50Z

## Summary

| Metric | Value |
|--------|-------|
| Games pages in scope | 30 |
| Pages read from cache | 30 |
| Pages downloaded (live) | 0 |
| Pages failed | 0 |
| Total medal rows parsed | 1431 |
| Distinct Games years parsed | 30 |
| Live requests this run | 0 |

## Table Layouts Detected

| Layout | Pages |
|--------|------:|
| type1 | 7 |
| type2 | 10 |
| type3 | 13 |

## Rows Parsed per Games Year

| games_year | rows |
|------------|-----:|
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

## Totals-row discrepancies

- 2024: parsed 92 rows; the Totals row declares 91 entries.

## Layout Descriptions

- **type1** — Modern medal tables (2000 onward).
- **type2** — Mid-era medal tables (1960–1996).
- **type3** — Early medal tables (1896–1956).

## Known Limitations

- Medal counts remain text; Role 4 performs numeric conversion and validation.
- Totals rows are excluded and their declared NOC/entry count is checked against parsed rows.
- Team labels retain their source spelling; normalized text, NOC code and host marker are separate fields.
- Cached HTML is read without making network requests in offline mode.
