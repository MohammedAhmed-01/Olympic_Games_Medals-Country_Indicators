"""Cleaning utilities placeholder for R4."""




import pandas as pd


def normalize_text(value):
    
    if pd.isna(value):
        return pd.NA

    value = str(value).strip()
    return pd.NA if value == "" else value


def normalize_text_columns(df, columns):
    
    df = df.copy()

    for col in columns:
        if col in df.columns:
            df[col] = df[col].map(normalize_text)

    return df


def normalize_medal(value):
    
    if pd.isna(value):
        return pd.NA

    value = str(value).strip().lower()

    medal_map = {
        "gold": "Gold",
        "silver": "Silver",
        "bronze": "Bronze",
    }

    return medal_map.get(value, pd.NA)


def clean_year_column(df, year_col="year"):
  
    df = df.copy()

    if year_col not in df.columns:
        raise KeyError(f"Required column not found: {year_col}")

    df[year_col] = pd.to_numeric(df[year_col], errors="coerce")
    df[year_col] = df[year_col].astype("Int64")

    return df


def remove_exact_duplicates(df):
   
    before = len(df)
    cleaned = df.drop_duplicates().copy()
    removed = before - len(cleaned)

    return cleaned, removed


def validate_required_columns(df, required_columns):
    
    missing = [col for col in required_columns if col not in df.columns]

    if missing:
        raise ValueError(f"Missing required columns: {missing}")


def quality_report(df):
  
    return pd.DataFrame({
        "column": df.columns,
        "missing_values": [df[col].isna().sum() for col in df.columns],
        "missing_percent": [
            round(df[col].isna().mean() * 100, 2)
            for col in df.columns
        ],
        "data_type": [str(df[col].dtype) for col in df.columns],
        "unique_values": [df[col].nunique(dropna=True) for col in df.columns],
    })


def validate_medal_values(df, medal_col="medal"):
    
    allowed = {"Gold", "Silver", "Bronze"}

    if medal_col not in df.columns:
        raise KeyError(f"Required column not found: {medal_col}")

    invalid = (
        df[medal_col].dropna()
        .loc[lambda s: ~s.isin(allowed)]
        .unique()
        .tolist()
    )

    return invalid

