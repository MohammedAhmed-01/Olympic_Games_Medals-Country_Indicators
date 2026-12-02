# Source Evaluation

## Wikipedia Summer Olympics medal tables

**Reliability.** The pages provide medal-table data for each Games and preserve historical team labels. They are community-maintained rather than a versioned official data API, so totals are checked against parsed rows and the raw HTML is cached with source provenance.

**Readability.** Medal tables expose recognizable team, rank and medal headings, but their structure varies by period. The offline run classified 13 pages as `type3`, 10 as `type2`, and 7 as `type1`; the parser keeps the same output schema for all three.

**Cleanliness and observed defects.** The run parsed 1,431 rows across the in-scope Games from cache. Text-feature code found footnote markers in 5 team labels and special markers in 165; these remain visible in `team_raw` and are represented separately in clean text and flags. The team labels contained no parenthetical NOC codes, so `noc_code` was empty in this run. The 2024 HTML contains 92 distinct team rows while its totals row says 91 entries. The extra row is Individual Neutral Athletes; parsed medal sums match the page totals, so the row is retained and a warning is recorded. The 1904 page produced 8 rows and its totals row also says 8 entries.

**Longevity.** The project stores one cache file per Games year and records source metadata when files are downloaded. This enables repeatable offline parsing, while layout detection and tests protect against known historical variations. A future change to Wikipedia markup may still require parser updates.

**Why chosen.** Per-Games tables provide medal results with historical team identities needed for the project’s time series. The local cache, common parsed schema, and explicit handling of footnotes and totals make the source workable for an auditable scrape.

## REST Countries

**Reliability.** The ingestion code targets REST Countries v3.1 with an explicit field list. It validates `cca3` presence and uniqueness and records the raw response when a download is performed. This evaluation was offline: the workspace has no `data/raw/restcountries_all.json`, `data/interim/countries_api.csv`, or `reports/country_crosswalk_report.md`, so a response or current API availability could not be inspected.

**Readability.** The API returns nested JSON; the project flattens it into `cca3`, `cca2`, `cioc`, common and official names, region, and subregion columns. The crosswalk report is designed to expose missing or duplicated IOC codes for manual review.

**Cleanliness and observed defects.** The code preserves missing `cioc` values instead of guessing and distinguishes `missing_cioc` from `duplicate_cioc`. No local API snapshot or crosswalk report is present, so there is no observed missing-`cioc` count to report; supplying a number here would not be evidence-based. Historical IOC team codes are not expected to resolve to current country records and are left for Role 4’s reviewed mapping.

**Longevity.** The selected endpoint and response contract are isolated in configuration and checked during ingestion. As an external API, its availability or schema may change; a retained raw response and contract checks support reproducibility but cannot guarantee future service compatibility.

**Why chosen.** It supplies current country identifiers and regional metadata in a structured format, including an explicit IOC code where provided. The crosswalk makes the gap between IOC and ISO country codes visible without silently inferring historical mappings.

## World Bank population and GDP

The official bulk CSV ZIP endpoints provide population (`SP.POP.TOTL`) and GDP (`NY.GDP.MKTP.CD`). The ingestion code skips the configured metadata rows, removes empty `Unnamed` columns, and keeps regional/global aggregate entities separate for later validation. The retained interim tables contain 266 rows and 70 columns each after the empty column is removed. The series begins in 1960, so earlier held Games have no observations in these inputs; missing country-year values remain missing rather than being imputed.
