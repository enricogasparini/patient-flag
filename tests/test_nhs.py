"""Tests for NHS number validation (modulus-11)."""

import pytest

from patient_flag.nhs import is_valid_nhs_number


@pytest.mark.parametrize("value", ["9449306753", "9434765919"])
def test_valid_nhs_numbers(value):
    assert is_valid_nhs_number(value) is True


@pytest.mark.parametrize(
    "value",
    [
        "9449306754",  # 10 digits, wrong check digit
        "9434765918",  # wrong check digit
        "123",  # too short
        "94493067530",  # too long
        "944930675a",  # non-digit
        "",  # empty
        "944930675²",  # a digit to isdigit(), but not to int()
        "٩٤٤٩٣٠٦٧٥٣",  # a valid number in Arabic-Indic digits
    ],
)
def test_invalid_nhs_numbers(value):
    assert is_valid_nhs_number(value) is False
