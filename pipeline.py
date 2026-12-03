
from pathlib import Path
from threading import Lock
import json

import pandas as pd

from congress import parse_bill_id, bill_page_url



DATA_DIR = Path(__file__).resolve().parent / "data"

BILLS_FILE = DATA_DIR / "bills.csv"
EXPLANATIONS_FILE = DATA_DIR / "explanations.json"

SAVE_LOCK = Lock()


COLUMNS = [
    "bill_id",
    "title",
    "congress",
    "bill_type",
    "chamber",
    "introduced_date",
    "latest_action_date",
    "latest_action",
    "status",
    "simple_explanation",
    "source_url"
]


def transform_bills(bills):
    """Transform retrieved legislative data into a clean DataFrame."""

    if not bills:
        return pd.DataFrame(columns=COLUMNS)

    
    raw_df = pd.json_normalize(bills)

    
    df = pd.DataFrame(index=raw_df.index)

    df["bill_id"] = raw_df["id"]
    df["title"] = raw_df.get("title", "")
    df["congress"] = raw_df["congress"]

    
    df["bill_type"] = raw_df["bill"].apply(
        lambda value: parse_bill_id(value)[0]
    )

    
    df["chamber"] = df["bill_type"].apply(
        lambda value: "House" if value.startswith("h") else "Senate"
    )

    
    df["introduced_date"] = raw_df.get("introduced")
    df["latest_action_date"] = raw_df.get(
        "latest_action.actionDate"
    )
    df["latest_action"] = raw_df.get(
        "latest_action.text"
    )

    df["status"] = raw_df.get("status")
    df["simple_explanation"] = raw_df.get(
        "simple_explanation"
    )

    
    df["source_url"] = raw_df.apply(
        lambda row: bill_page_url(
            int(row["congress"]),
            *parse_bill_id(row["bill"])
        ),
        axis=1
    )

    
    for column in ["introduced_date", "latest_action_date"]:
        df[column] = pd.to_datetime(
            df[column],
            errors="coerce"
        ).dt.strftime("%Y-%m-%d")

    
    text_columns = [
        "title",
        "latest_action",
        "status",
        "simple_explanation"
    ]

    for column in text_columns:
        df[column] = (
            df[column]
            .fillna("Not available")
            .astype(str)
            .str.strip()
        )

    
    df = df.drop_duplicates(
        subset=["bill_id"],
        keep="last"
    )

    return df[COLUMNS].reset_index(drop=True)


def save_bills(bills):
    """Save cleaned legislative data to a reusable CSV file."""

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    new_df = transform_bills(bills)

    with SAVE_LOCK:
        
        if BILLS_FILE.exists():
            existing_df = pd.read_csv(BILLS_FILE)
        else:
            existing_df = pd.DataFrame(columns=COLUMNS)

        if new_df.empty:
            return existing_df

        
        combined_df = pd.concat(
            [existing_df, new_df],
            ignore_index=True
        )

        
        combined_df = combined_df.drop_duplicates(
            subset=["bill_id"],
            keep="last"
        )

        combined_df = combined_df.reset_index(drop=True)

        
        combined_df.to_csv(
            BILLS_FILE,
            index=False
        )

    return combined_df


def save_explanation(data):
    """Save a full AI-generated legislative explanation."""

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    bill = data["bill"]
    explanation = data["explanation"]

    
    bill_id = (
        f"{bill['congress']}-"
        f"{bill['type']}{bill['number']}"
    )

    record = {
        "bill_id": bill_id,
        "title": bill["title"],
        "congress": bill["congress"],
        "bill_type": bill["type"],
        "source_url": bill_page_url(
            bill["congress"],
            bill["type"],
            bill["number"]
        ),
        "explanation": explanation
    }

    with SAVE_LOCK:
        
        if EXPLANATIONS_FILE.exists():
            with open(
                EXPLANATIONS_FILE,
                "r",
                encoding="utf-8"
            ) as file:
                explanations = json.load(file)
        else:
            explanations = {}

        
        explanations[bill_id] = record

        
        with open(
            EXPLANATIONS_FILE,
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                explanations,
                file,
                indent=4,
                ensure_ascii=False
            )

    return record
