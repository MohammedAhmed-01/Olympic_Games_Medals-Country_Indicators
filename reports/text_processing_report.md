# Text Processing Report — Role 3: Scraping & Text Lead

Generated: 2026-12-02

## Overview

This report documents the text-processing rules in `src/text_features.py`, the exact code lookup in `src/noc_crosswalk.py`, and the per-Games parsed team labels from the offline cached-page run. The functions create clean copies; the original `team_raw` value remains unchanged.

## Public text and NOC lookup functions

| Function | Behavior | Example |
|---|---|---|
| `strip_footnotes(text)` | Removes bracket references and Unicode superscripts | `"Greece [a]"` → `"Greece"` |
| `strip_host_marker(text)` | Removes a host/special marker | `"United States ‡"` → `"United States"` |
| `extract_noc_code(text)` | Returns a three-uppercase-letter code in parentheses, otherwise `None` | `"United States (USA)"` → `"USA"` |
| `lookup_noc_code(team_name, games_year)` | Exact, year-aware lookup in the published NOC reference; `None` if unmatched or ambiguous | `("Soviet Union", 1964)` → `"URS"` |
| `normalize_team_name(raw)` | NFC-normalizes, strips footnotes, parentheticals and special markers, then collapses whitespace | `"France (FRA)*"` → `"France"` |

`add_text_features(df, source_col="team_raw")` adds `team_normalized`, an explicitly extracted `noc_code`, `team_has_footnote`, `team_has_parenthetical_note`, `team_is_historical_candidate`, and `team_contains_special_marker`. The scraper preserves that explicit code when present; otherwise it uses `lookup_noc_code` against `data/reference/noc_code_crosswalk.csv`. Medal counts stay as text.

No parenthetical NOC code appeared in the cached pages. The new crosswalk resolves exact team-name and Games-year matches only; it does not fuzzy-match names or assign a code when the reference is ambiguous. The resolved parsed output has 1,431 of 1,431 `noc_code` values, including historical values such as `URS`, `EUN`, `ZZX`, and `RU1`. Parser fixtures also verify explicit source examples such as `United States (USA)`, `ROC (ROC)[a]`, `France (FRA)*`, and `Mixed team (ZZX)`.

## Normalisation order

| Step | Rule | Purpose |
|---|---|---|
| 1 | NFC Unicode normalization | Compose combining characters |
| 2 | Replace non-breaking and invisible spaces | Remove invisible separators |
| 3 | Strip bracket footnotes and Unicode superscripts | Remove citation references |
| 4 | Strip parenthetical groups | Remove NOC codes or notes from the clean copy |
| 5 | Strip host/special markers | Remove stars and dagger-style marks from the clean copy |
| 6 | Collapse and trim whitespace | Produce consistent spacing |

The raw team text and raw medal-count strings are not modified in place.

## Parsed feature counts

The following values were recomputed by applying `add_text_features` to the 30 per-Games CSVs in `data/interim/medals_parsed/`.

| Feature | Rows affected |
|---|---:|
| Parsed team rows | 1,431 |
| Footnote marker present | 5 |
| Parenthetical group present | 0 |
| Special marker present (`host_flag` source) | 165 |
| Historical-team candidate | 72 |
| Explicit NOC code extracted | 0 |
| NOC code resolved from exact crosswalk | 1,431 |
| Parsed rows with a NOC code | 1,431 |

Examples observed in the cached pages include `United States ‡` (special marker), `France *` (host marker), and `Individual Neutral Athletes [ A ] [ B ]` (footnotes). The clean-copy functions remove these markers without replacing historical team identities.

## Parsed and feature columns

The scraper's parsed schema includes `games_year`, `rank_raw`, `team_raw`, `team_text_clean`, `noc_code`, `gold`, `silver`, `bronze`, `total_raw`, `host_flag`, and `source_layout`.

| Feature column | Type | Description |
|---|---|---|
| `team_normalized` | string | Clean team label from `add_text_features` |
| `noc_code` | string or missing | Explicit code when present; otherwise exact year-aware crosswalk match |
| `team_has_footnote` | boolean | Bracket or superscript marker detected |
| `team_has_parenthetical_note` | boolean | Any parenthetical group detected |
| `team_is_historical_candidate` | boolean | Team matches a historical-name heuristic |
| `team_contains_special_marker` | boolean | Star, dagger or related marker detected |

## Limitations

- Historical-team detection is a flag only; Role 4 owns authoritative country mapping.
- `extract_noc_code` returns `None` when a source label lacks an explicit parenthetical code; the scraper then performs a separate exact crosswalk lookup.
- The reference includes the historical `RU1` code, which is three alphanumeric characters; the text extractor's regex remains limited to three uppercase letters.
- The marker detector also flags special symbols; it does not independently establish host status.
- Current offline team labels contained no parenthetical group or NOC code.
