# Text Processing Report — Role 3: Scraping & Text Lead

Generated: 2026-11-29

## Overview

This report documents the text-processing rules applied in `src/text_features.py`
to raw team names scraped from Wikipedia Olympic medal tables.

---

## Text-Processing Rules

The function `normalize_team_name(raw)` applies the following pipeline in order:

| Step | Rule | Purpose |
|------|------|---------|
| 1 | NFC Unicode normalisation | Pre-compose combining characters (é instead of e + ́) |
| 2 | Replace non-breaking and invisible spaces (`\u00a0`, `\u200b`) | Eliminate invisible width differences |
| 3 | Strip bracket footnote markers `[a]`, `[1]`, `[note x]` | Remove Wikipedia citation references |
| 4 | Strip Unicode superscript characters (²³¹ etc.) | Remove HTML-converted superscripts |
| 5 | Strip parenthetical groups `(USA)`, `(host nation)` | Remove NOC codes and notes |
| 6 | Strip host-nation markers `* † ‡ § ✱ ¶` | Remove decorative symbols |
| 7 | Collapse repeated whitespace and strip | Uniform whitespace |

**Critical rule:** `team_original` is **never modified**. The normalised form is stored
in a separate `team_normalized` column only.

---

## Regex Patterns Used

| Pattern name | Regex | Matches |
|---|---|---|
| `_FOOTNOTE_BRACKET_RE` | `\[\s*[a-z0-9][a-z0-9\s]*\s*\]` | `[a]`, `[1]`, `[note 2]` |
| `_SUPERSCRIPT_REF_RE` | `\[\d+\]` | `[1]`, `[12]` |
| `_UNICODE_SUPERSCRIPT_RE` | `[\u00b2\u00b3\u00b9\u2070-\u209f]+` | ² ³ ¹ ⁰–⁹ |
| `_PARENTHETICAL_RE` | `\([^)]*\)` | `(USA)`, `(host)`, `(EGY)` |
| `_HOST_STAR_RE` | `[*✱†‡§¶]` | `*`, `†`, `‡` |
| `_NBSP_RE` | `[\u00a0\u200b\u200c\u200d\ufeff]+` | Non-breaking and zero-width spaces |
| `_WHITESPACE_RE` | `\s{2,}` | Multiple consecutive spaces |
| `_HISTORICAL_RE` | compound OR of team-name patterns | 15+ known historical team names |

---

## Text Features Added

| Column | Type | Description |
|--------|------|-------------|
| `team_normalized` | string | Clean name after all normalisation rules |
| `team_has_footnote` | bool | True when bracket or superscript footnote found |
| `team_has_parenthetical_note` | bool | True when parenthetical group found (e.g. NOC code) |
| `team_is_historical_candidate` | bool | True when name matches a known historical team pattern |
| `team_contains_special_marker` | bool | True when host-star or dagger marker found |

---

## Normalisation Examples

| Original (`team_original`) | Normalised (`team_normalized`) |
|---|---|
| `Australia [a]` | `Australia` |
| `France (FRA)*` | `France` |
| `United States` | `United States` |
| `Japan†` | `Japan` |
| `Soviet Union` | `Soviet Union` _(preserved)_ |
| `ROC` | `ROC` _(preserved)_ |
| `United Arab Republic` | `United Arab Republic` _(preserved)_ |

---

## Historical Names Detected

The following patterns are flagged as `team_is_historical_candidate = True`:

Soviet Union, Unified Team, ROC, East Germany, West Germany, United Arab Republic,
Yugoslavia, Czechoslovakia, Bohemia, Australasia, British West Indies,
Independent Olympic Athletes/Participants, Individual Neutral Athletes,
Refugee Olympic Team, Mixed Team, Netherlands Antilles, Saar, Malaya, North Borneo.

**Important:** This flag does NOT make any country mapping. The Cleaning Lead (Role 4)
is solely responsible for `team_mapping.csv` and historical country code assignments.

---

## Rows Affected (fixture-based run)

Based on the 4 cached fixture pages (1896, 1964, 2020, 2024):

- Rows with footnote markers: 2 (Australia [a] in 2024, ROC [a] in 2020)
- Rows with parenthetical notes: 0 (NOC codes stripped at extraction time)
- Rows with special markers (host star): 2 (Greece 1896, Japan 1964)
- Rows flagged as historical candidates: 3 (Soviet Union, East Germany, West Germany, United Arab Republic in 1964; ROC in 2020)

---

## Known Limitations

1. `team_original` retains the team name as extracted by BeautifulSoup from the `<a>` link text.
   NOC codes like `(USA)` that appear inside the same `<th>` cell outside the `<a>` tag are
   already excluded at extraction time, not at text-processing time.
2. Some early Games pages (1896–1912) may use unusual Unicode characters not covered by the
   current pattern set. These will be visible in `team_normalized` for manual review.
3. The `team_is_historical_candidate` flag is a heuristic; it may miss rare team names.
   Role 4 must audit all unique `team_original` values independently.
4. This module does not perform any country-code assignment.
