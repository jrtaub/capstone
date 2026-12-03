
import json

import pandas as pd
import pytest

import pipeline


@pytest.fixture
def sample_bills():
    """Create sample legislative data for testing."""

    return [
        {
            "id": "119-hr1234",
            "bill": "hr1234",
            "congress": 119,
            "title": "Example Education Bill",
            "introduced": "2025-03-01",
            "latest_action": {
                "actionDate": "2025-03-05",
                "text": "Referred to committee"
            },
            "status": "Introduced",
            "simple_explanation": "Supports education."
        },
        {
            "id": "119-s55",
            "bill": "s55",
            "congress": 119,
            "title": "Example Technology Bill",
            "introduced": "2025-04-01",
            "latest_action": {
                "actionDate": "2025-04-05",
                "text": "Referred to committee"
            },
            "status": None,
            "simple_explanation": None
        }
    ]


@pytest.fixture
def temporary_output(tmp_path, monkeypatch):
    """Redirect pipeline exports to a temporary folder."""

    monkeypatch.setattr(
        pipeline, "DATA_DIR", tmp_path
    )

    monkeypatch.setattr(
        pipeline, "BILLS_FILE",
        tmp_path / "bills.csv"
    )

    monkeypatch.setattr(
        pipeline, "EXPLANATIONS_FILE",
        tmp_path / "explanations.json"
    )

    return tmp_path


def test_transform_bills(sample_bills):
    df = pipeline.transform_bills(sample_bills)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 2
    assert list(df.columns) == pipeline.COLUMNS


def test_chamber_assignment(sample_bills):
    df = pipeline.transform_bills(sample_bills)

    assert df.loc[0, "chamber"] == "House"
    assert df.loc[1, "chamber"] == "Senate"


def test_date_formatting(sample_bills):
    df = pipeline.transform_bills(sample_bills)

    assert df.loc[0, "introduced_date"] == "2025-03-01"
    assert df.loc[0, "latest_action_date"] == "2025-03-05"


def test_invalid_date(sample_bills):
    sample_bills[0]["introduced"] = "invalid date"

    df = pipeline.transform_bills(sample_bills)

    assert pd.isna(df.loc[0, "introduced_date"])


def test_missing_values(sample_bills):
    df = pipeline.transform_bills(sample_bills)

    assert df.loc[1, "status"] == "Not available"
    assert df.loc[1, "simple_explanation"] == "Not available"


def test_duplicate_removal(sample_bills):
    sample_bills.append(sample_bills[0].copy())

    df = pipeline.transform_bills(sample_bills)

    assert len(df) == 2
    assert df["bill_id"].is_unique


def test_source_url(sample_bills):
    df = pipeline.transform_bills(sample_bills)

    assert df.loc[0, "source_url"] == (
        "https://www.congress.gov/bill/"
        "119th-congress/house-bill/1234"
    )


def test_empty_input():
    df = pipeline.transform_bills([])

    assert df.empty
    assert list(df.columns) == pipeline.COLUMNS


def test_save_bills(sample_bills, temporary_output):
    pipeline.save_bills(sample_bills)

    csv_file = temporary_output / "bills.csv"

    assert csv_file.exists()

    saved_df = pd.read_csv(csv_file)

    assert len(saved_df) == 2
    assert list(saved_df.columns) == pipeline.COLUMNS


def test_save_bills_no_duplicates(
    sample_bills, temporary_output
):
    pipeline.save_bills(sample_bills)
    pipeline.save_bills(sample_bills)

    saved_df = pd.read_csv(
        temporary_output / "bills.csv"
    )

    assert len(saved_df) == 2
    assert saved_df["bill_id"].is_unique


def test_save_explanation(temporary_output):
    data = {
        "bill": {
            "congress": 119,
            "type": "hr",
            "number": 1234,
            "title": "Example Education Bill"
        },
        "explanation": {
            "plain_summary": "This bill supports education."
        }
    }

    pipeline.save_explanation(data)

    json_file = temporary_output / "explanations.json"

    assert json_file.exists()

    with open(json_file, encoding="utf-8") as file:
        saved_data = json.load(file)

    assert "119-hr1234" in saved_data

    assert saved_data["119-hr1234"]["explanation"][
        "plain_summary"
    ] == "This bill supports education."
