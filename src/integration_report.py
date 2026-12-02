"""Integration report and Figure 3, generated from the structured merge log (R2, T2.9, T2.10)."""

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .logging_setup import get_logger  # noqa: E402


LOGGER = get_logger("integration_report")
MAIN_MERGE = "medals_stacked_x_countries_api"


def write_integration_report(merge_log: list[dict[str, Any]], unmatched: pd.DataFrame, path: Path) -> None:
    """Write reports/integration_report.md using only numbers taken from ``merge_log``."""
    if not merge_log:
        raise ValueError("Merge log is empty; nothing to report")
    lines = ["# Integration Report", "",
             "Generated automatically from the merge log; no numbers are typed by hand.", "",
             "## Merge summary", "",
             "| Merge | Keys | Expected | Left rows | Right rows | Matched | Left-only | Right-only | Rows before | Rows after |",
             "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for m in merge_log:
        lines.append(
            f"| {m['name']} | {', '.join(m['keys'])} | {m['expected']} | {m['left_rows']} | {m['right_rows']} | "
            f"{m['matched_rows']} | {m['left_only_rows']} | {m['right_only_rows']} | {m['left_rows']} | {m['rows_after']} |"
        )
    lines += ["", "## Unmatched country information", ""]
    if unmatched.empty:
        lines.append("Every medal row received country metadata.")
    else:
        lines.append(f"{int(unmatched['rows'].sum())} medal rows have no REST Countries metadata "
                     "(missing country_code, or a code absent from the API):")
        lines += ["", "| " + " | ".join(unmatched.columns) + " |", "|" + "---|" * len(unmatched.columns)]
        for row in unmatched.itertuples(index=False):
            lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in row) + " |")
    lines += ["", "## Integration decisions", "",
              "- Both merges are left merges through `merge_checked()`; every medal row is preserved.",
              "- Medals join countries on `country_code` = REST Countries `cca3` (many-to-one).",
              "- Indicators join on `country_code` and `held_year` = World Bank `year` (many-to-one). "
              "`held_year` is used instead of `games_year` because Tokyo 2020 was held in 2021.",
              "- Rows with a missing key never match; missing metadata and indicators stay NaN.",
              "- Left-only rows in the indicator merge mean no World Bank value for that country/year "
              "(e.g. historical teams, years before 1960).",
              "- No country mappings are guessed; teams without a current country are listed in "
              "`data/final/teams_without_country.csv`.", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    LOGGER.info("Wrote %s", path)


def write_figure_3(merge_log: list[dict[str, Any]], path: Path) -> None:
    """Sorted bar chart of matched / left-only / right-only rows for the main (medals x countries) merge."""
    if not merge_log:
        raise ValueError("Merge log is empty; cannot draw Figure 3")
    main = next((m for m in merge_log if m["name"] == MAIN_MERGE), merge_log[0])
    counts = {"Matched": main["matched_rows"], "Left-only": main["left_only_rows"],
              "Right-only": main["right_only_rows"]}
    ordered = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    fig, ax = plt.subplots(figsize=(7, 4.5))
    bars = ax.bar([k for k, _ in ordered], [v for _, v in ordered], color="#4C78A8")
    ax.bar_label(bars, padding=2)
    ax.set_title(f"Merge row counts: {main['name']}")
    ax.set_xlabel("Merge outcome")
    ax.set_ylabel("Number of rows")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    LOGGER.info("Wrote %s", path)
