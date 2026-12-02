# Text Processing Report — Role 3: Scraping & Text Lead

Generated: 2026-12-02

## Overview

This report documents the text-processing rules in `src/text_features.py` and the parsed team labels from the offline cached-page run. The functions create clean copies; the original `team_raw` value remains unchanged.

## Public functions

| Function | Behavior | Example |
|---|---|---|
| `strip_footnotes(text)` | Removes bracket references and Unicode superscripts | `"Greece [a]"` → `"Greece"` |
| `strip_host_marker(text)` | Removes a host/special marker | `"France *"` → `"France"` |
| `extract_noc_code(text)` | Returns a three-uppercase-letter code in parentheses, otherwise `None` | `"United States (USA)"` → `"USA"` |
| `normalize_team_name(raw)` | NFC-normalizes, strips footnotes, parentheticals and special markers, then collapses whitespace | `"France (FRA)*"` → `"France"` |

`add_text_features(df, source_col="team_raw")` adds `team_normalized`, `noc_code`, `team_has_footnote`, `team_has_parenthetical_note`, `team_is_historical_candidate`, and `team_contains_special_marker`. The scraper writes the cleaned name as `team_text_clean` and records special markers in `host_flag`; it preserves all medal counts as text.

The NOC-code examples describe the function contract. No parenthetical NOC code was present in the team labels from this cached-page run, so no `noc_code` value was extracted from those rows.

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

Counts below are computed by applying `add_text_features` to the per-Games files in `data/interim/medals_parsed/`.

| Feature | Rows affected |
|---|---:|
| Parsed team rows | 1,431 |
| Footnote marker present | 5 |
| Parenthetical group present | 0 |
| Special marker present (`host_flag` source) | 165 |
| Historical-team candidate | 72 |
| NOC code extracted | 0 |

Examples observed in the cached pages include `Greece *` (host/special marker), `Greece [a]` (footnote), and `Individual Neutral Athletes [ A ] [ B ]` (footnotes). The clean-copy functions remove these markers without replacing historical team identities.

## Feature columns

| Column | Type | Description |
|---|---|---|
| `team_normalized` | string | Clean team label |
| `noc_code` | string or missing | Explicit code extracted from parentheses |
| `team_has_footnote` | boolean | Bracket or superscript marker detected |
| `team_has_parenthetical_note` | boolean | Any parenthetical group detected |
| `team_is_historical_candidate` | boolean | Team matches a historical-name heuristic |
| `team_contains_special_marker` | boolean | Star, dagger or related marker detected |

## Limitations

- Historical-team detection is a flag only; Role 4 owns authoritative country mapping.
- `noc_code` is not inferred when a source label lacks an explicit parenthetical code.
- The marker detector also flags special symbols; it does not independently establish host status.
- Current offline team labels contained no parenthetical group, so that feature and extracted NOC codes are empty in these parsed rows.
