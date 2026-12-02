# Source Evaluation

## Wikipedia Summer Olympics medal tables

**Reliability.** The cached pages provide the historical Games-year medal tables used by this project, but they are community-maintained rather than a versioned official data API. The offline run parsed all 30 in-scope cached pages and recorded no page failures. Totals-row checks make discrepancies visible instead of altering source data.

**Readability.** Table headings are readable, but structures vary. Header-based parsing classified 22 pages as `type1` (Team/NOC plus Rank) and 8 as `type2` (Nation plus Rank); the test fixtures also cover `type3` tables without Rank. The parser writes the same 11-column schema regardless of source layout.

**Cleanliness and observed defects.** Code-derived profiling found 5 team labels with footnote markers and 165 with special markers; those marks remain in `team_raw` and are represented separately in clean text and flags. No cached team cell contained an explicit parenthetical NOC code. A separate exact, year-aware published crosswalk now resolves all 1,431 parsed rows; the 1908 and 1912 Russian Empire entries use the source's alphanumeric code `RU1`. The 2024 table yielded 92 rows while its totals row says 91 NOCs; medal sums did not produce a warning, and all rows were retained. The 1904 page produced 8 rows, matching its declared count, with no medal-sum discrepancy. These observations are recorded in `reports/scraping_report.md` and `reports/data_quality_report.md`.

**Longevity.** The project stores a cached HTML page per Games year and records source metadata on live download. This supports repeatable offline parsing. Wikipedia markup may still change, so header-based layout handling, failure records, totals checks, and fixtures are important safeguards.

**Why chosen.** Per-Games tables provide medal results with historical team identities needed for the project time series. A local cache, a stable parsed schema, and explicit handling of markers and totals support an auditable workflow. The supplemental code crosswalk is described below.

## Published IOC country-code list (supplemental reference)

**Reliability.** The project stores a UTF-8 snapshot in `data/reference/noc_code_crosswalk.csv`, sourced from the published [List of IOC country codes](https://en.wikipedia.org/wiki/List_of_IOC_country_codes). It includes current and historical team codes; year-specific Games pages are recorded as source URLs for labels whose code depends on the Games edition.

**Readability and cleanliness.** The reference is flattened to `team_name`, `noc_code`, year bounds, priority, source URL, and source note. The parser performs exact normalized-name and year-range matching, uses the highest-priority applicable entry, and logs conflicts instead of guessing. It does not alter `team_raw` or map historical teams to modern countries.

**Observed limitations.** The list is a secondary compilation, and historical aliases may use different codes by year. The scraper prefers the year-specific source entry; unresolved names and conflicts stay blank. The historical `RU1` value is retained as a three-character code even though it contains a digit.

**Why chosen.** The reference covers legacy designations absent from a current-country API, including URS, GDR, EUN, AIN, and ZZX. A separate snapshot makes the exact code assignment repeatable offline and leaves downstream country integration to Role 4.

## REST Countries v3.1

**Reliability.** The configured `/all` endpoint returns current country records and is requested with an explicit field list. The code validates that `cca3` exists and is unique, and preserves a raw JSON response when one is downloaded. The current workspace has no `data/raw/restcountries_all.json` or `data/interim/countries_api.csv`, so API availability and a production crosswalk could not be observed in this offline run.

**Readability.** The response is nested JSON. Ingestion flattens it into `cca3`, `cca2`, `cioc`, common and official names, region, and subregion, while the crosswalk report separates missing and duplicate IOC codes.

**Cleanliness and observed defects.** There is no local API dataset from which to compute a real missing-`cioc` count or report current NOC-to-`cioc` mismatches. The transformation keeps absent `cioc` values missing rather than deriving them from ISO codes; unit fixtures exercise this behavior, but those fixtures are not a production count. When parsed medal files and API data are available, the crosswalk report lists scraped `noc_code` values absent from `cioc` with their observed Games years.

**Longevity.** Endpoint and requested fields are configured, and the complete raw response is retained for repeatability. The API remains an external dependency whose availability and schema may change; offline processing requires a saved response.

**Why chosen.** It supplies current country identifiers and regional metadata, including `cioc` when the service provides one. The explicit crosswalk exposes code gaps for reviewed mapping without silently assigning historical teams to modern countries.

## World Bank population and GDP

The official bulk CSV ZIP endpoints provide population (`SP.POP.TOTL`) and GDP (`NY.GDP.MKTP.CD`). Offline ingestion skips the configured metadata rows, removes empty `Unnamed` columns, and writes the full country metadata table for downstream mapping. The generated population and GDP tables each contain 266 rows and 70 columns. The series begins in 1960, so earlier held Games have no observations; missing country-year values remain missing rather than being imputed.
