"""Team mapping placeholder for R4."""



from pathlib import Path
import pandas as pd


MAPPING_FILE = Path("data/interim/team_mapping.csv")

REQUIRED_MAPPING_COLUMNS = [
    "team_original",
    "noc_code",
    "country_code",
    "mapping_type",
    "note",
]


def load_team_mapping(path=MAPPING_FILE):
    
    mapping = pd.read_csv(path)

    missing = [
        col for col in REQUIRED_MAPPING_COLUMNS
        if col not in mapping.columns
    ]

    if missing:
        raise ValueError(f"Missing mapping columns: {missing}")

    mapping["noc_code"] = mapping["noc_code"].astype("string").str.strip()
    mapping["country_code"] = (
        mapping["country_code"].astype("string").str.strip()
    )

    allowed_types = {
        "same",
        "renamed",
        "successor",
        "no_current_country",
    }

    invalid_types = set(mapping["mapping_type"].dropna()) - allowed_types

    if invalid_types:
        raise ValueError(f"Invalid mapping types: {invalid_types}")

    return mapping


def build_mapping_lookup(mapping):
   
    lookup = {}

    for noc, group in mapping.groupby("noc_code", dropna=True):
        country_codes = group["country_code"].dropna().unique().tolist()
        mapping_types = group["mapping_type"].dropna().unique().tolist()

        
        if len(country_codes) > 1 or len(mapping_types) > 1:
            raise ValueError(
                f"Ambiguous mapping for NOC {noc}. "
                
            )

        country_code = country_codes[0] if country_codes else pd.NA
        mapping_type = mapping_types[0] if mapping_types else pd.NA

        lookup[noc] = {
            "country_code": country_code,
            "mapping_type": mapping_type,
        }

    return lookup


def apply_team_mapping(
    df,
    mapping_path=MAPPING_FILE,
    noc_col="noc_code",
):
    if noc_col not in df.columns:
        raise KeyError(f"NOC column not found: {noc_col}")

    mapping = load_team_mapping(mapping_path)
    lookup = build_mapping_lookup(mapping)

    result = df.copy()
    result[noc_col] = result[noc_col].astype("string").str.strip()

    result["country_code"] = result[noc_col].map(
        lambda code: lookup.get(code, {}).get("country_code", pd.NA)
    )

    result["mapping_type"] = result[noc_col].map(
        lambda code: lookup.get(code, {}).get("mapping_type", pd.NA)
    )

    result["mapping_status"] = result["mapping_type"].notna().map({
        True: "mapped_or_reviewed",
        False: "unmatched",
    })

    return result


if __name__ == "__main__":
    mapping = load_team_mapping()
    print("Mapping rows:", len(mapping))
    print("Unique NOC codes:", mapping["noc_code"].nunique())
    print("\nMapping types:")
    print(mapping["mapping_type"].value_counts(dropna=False))
