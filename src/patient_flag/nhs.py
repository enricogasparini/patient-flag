"""NHS number validation.

An NHS number is ten digits whose final digit is a modulus-11 check digit. This
catches transposition and typo errors that a bare length/digit check misses,
which matters in a healthcare context where the identifier selects a patient.
"""

from __future__ import annotations


def is_valid_nhs_number(value: str) -> bool:
    """Return True if ``value`` is a structurally valid 10-digit NHS number.

    Validates length, that all characters are digits, and the modulus-11 check
    digit. (A valid structure does not imply the number is allocated to a real
    patient.)
    """
    # isdigit() alone also accepts characters such as "²", which int() rejects.
    if not (value.isascii() and value.isdigit() and len(value) == 10):
        return False
    digits = [int(c) for c in value]
    weighted = sum(d * w for d, w in zip(digits[:9], range(10, 1, -1), strict=False))
    remainder = weighted % 11
    check = 11 - remainder
    if check == 11:
        check = 0
    if check == 10:  # 10 is not a valid check digit; the number is invalid
        return False
    return check == digits[9]
