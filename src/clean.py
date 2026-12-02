"""Cleaning pipeline placeholder for R4."""



from pathlib import Path
import pandas as pd

from cleaning_utils import (
    normalize_text_columns,
    normalize_medal,
    clean_year_column,
    remove_exact_duplicates,
    validate_required_columns,
    validate_medal_values,
    quality_report,
)

from team_mapping import apply_team_mapping


INPUT_DIR = Path("data/interim/medals_parsed")
OUTPUT_DIR = Path("data/processed")
REPORT_DIR = Path("reports")

REQUIRED_COLUMNS = ["noc_code", "year", "medal"]


def clean_one_file(input_path):
    """Clean one parsed Olympic medal CSV."""
    df = pd.read_csv(input_path)

    validate_required_columns(df, REQUIRED_COLUMNS)

    # Standardize text fields where present.
    text_columns = [
        col for col in ["noc_code", "team_name", "medal"]
        if col in df.columns
    ]
    df = normalize_text_columns(df, text_columns)

    # Standardize medal categories.
    df["medal"] = df["medal"].map(normalize_medal)

    # Standardize year.
    df = clean_year_column(df, "year")

    # Remove exact duplicate records only.
    df, duplicates_removed = remove_exact_duplicates(df)

    # Apply historical team mapping.
    df = apply_team_mapping(df, noc_col="noc_code")

    # Keep valid medal categories; report unexpected values.
    invalid_medals = validate_medal_values(df, "medal")

    return df, duplicates_removed, invalid_medals


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    input_files = sorted(INPUT_DIR.glob("*.csv"))

    if not input_files:
        raise FileNotFoundError(
            f"No CSV files found in {INPUT_DIR}"
        )

    all_cleaned = []
    run_summary = []

    for input_path in input_files:
        cleaned, duplicates_removed, invalid_medals = clean_one_file(
            input_path
        )

        output_path = OUTPUT_DIR / f"{input_path.stem}_cleaned.csv"
        cleaned.to_csv(output_path, index=False)

        all_cleaned.append(cleaned)

        run_summary.append({
            "file": input_path.name,
            "rows_after_cleaning": len(cleaned),
            "exact_duplicates_removed": duplicates_removed,
            "invalid_medal_values": str(invalid_medals),
            "output_file": str(output_path),
        })

        print(f"Processed: {input_path.name}")
        print(f"Rows after cleaning: {len(cleaned)}")
        print(f"Exact duplicates removed: {duplicates_removed}")
        print(f"Invalid medal values: {invalid_medals}")
        print("-" * 40)

    # Combine editions into one cleaned dataset.
    combined = pd.concat(all_cleaned, ignore_index=True)

    combined_path = OUTPUT_DIR / "all_medals_cleaned.csv"
    combined.to_csv(combined_path, index=False)

    # Save run summary and data-quality report.
    summary_df = pd.DataFrame(run_summary)
    summary_df.to_csv(REPORT_DIR / "cleaning_run_summary.csv", index=False)

    quality_report(combined).to_csv(
        REPORT_DIR / "cleaned_data_quality_report.csv",
        index=False,
    )

    print("Combined output:", combined_path)
    print("Total cleaned rows:", len(combined))
    print("Cleaning pipeline completed.")


if __name__ == "__main__":
    main()
