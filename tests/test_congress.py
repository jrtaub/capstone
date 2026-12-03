
import pytest

from congress import (
    parse_bill_id,
    package_to_bill,
    html_to_text,
    is_official
)


def test_parse_house_bill():
    assert parse_bill_id("H.R. 1234") == ("hr", 1234)


def test_parse_senate_bill():
    assert parse_bill_id("S. 55") == ("s", 55)


def test_parse_bill_with_spaces():
    assert parse_bill_id("  HR 1234  ") == ("hr", 1234)


def test_invalid_bill_id():
    with pytest.raises(ValueError):
        parse_bill_id("invalid bill")


def test_package_to_bill():
    assert package_to_bill("BILLS-119hr1967ih") == (
        119, "hr", 1967
    )


def test_invalid_package():
    assert package_to_bill("invalid-package") is None


def test_html_to_text():
    assert html_to_text("<p>Hello world</p>") == "Hello world"


def test_html_entities():
    assert html_to_text("Education &amp; Technology") == (
        "Education & Technology"
    )


def test_remove_scripts():
    assert html_to_text(
        "<script>alert('test')</script><p>Hello</p>"
    ) == "Hello"


def test_official_link():
    assert is_official("https://www.congress.gov")


def test_unofficial_link():
    assert not is_official("https://example.com")


def test_insecure_link():
    assert not is_official("http://www.congress.gov")


def test_fake_government_link():
    assert not is_official(
        "https://www.congress.gov.example.com"
    )
