# Decisions

- The personal twist range is unknown, so `twist.games_range.start` and `.end` remain `null`. `games_index.csv` contains all Summer Games and is generated with all held Games in scope until the range is supplied.
- The scraper contact email is unknown, so `scraper.user_agent` contains an explicit placeholder rather than a fabricated address.
- World Bank official API bulk CSV endpoints were used: `https://api.worldbank.org/v2/country/all/indicator/{indicator}?downloadformat=csv`.
- `--sample N` keeps the first N country rows in interim outputs while the raw ZIP and extracted CSV remain complete.
- The 1906 Games are marked `intercalated`; 1916, 1940, and 1944 are marked `cancelled`.

## R2 (API & integration)

- `api.retries` is interpreted as the maximum number of attempts; backoff is `backoff_factor * 2^(attempt-2)`.
- REST Countries v3.1 `/all` needs the `fields` parameter, so it is built from `api.fields`.
- Sample runs write `*_sample` files / `sample/` subfolders and never replace production outputs.
- `country_code` in medals is joined to REST Countries `cca3`; the Games-to-`held_year` lookup comes from `games_index.csv`.
- In offline ingest, a missing saved REST Countries file is logged as an error (not raised) so the existing R1 offline ingest still succeeds; the integrate stage then reports the missing input.
