"""Local validation and canonical links for public tire identifiers.

Identifiers are strict ASCII digit strings: whitespace is never trimmed away and
leading zeros are significant data. Validation is local-only; a valid identifier
still requires the single upstream exact-match lookup.
"""

from __future__ import annotations

import re
from typing import Any

from fastmcp.exceptions import ToolError

GTIN_LENGTHS = frozenset({8, 12, 13, 14})
EPREL_ID_RE = re.compile(r"[1-9][0-9]{0,11}")
EPREL_PRODUCT_URL = "https://eprel.ec.europa.eu/screen/product/tyres/"


def _ascii_digits(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and all("0" <= ch <= "9" for ch in value)


def _gtin_check_digit(body: str) -> int:
    """GS1 mod-10 check digit for the digits preceding the final digit."""
    total = sum(
        int(digit) * (3 if index % 2 == 0 else 1)
        for index, digit in enumerate(reversed(body))
    )
    return (10 - total % 10) % 10


def validate_gtin(value: Any) -> str:
    """Return a valid GTIN-8/UPC-A/EAN-13/GTIN-14 unchanged, or reject it.

    Leading zeros are preserved. Single-repeating-digit values are rejected:
    some pass the checksum mechanically, but upstream treats them as
    placeholders rather than assigned product identifiers.
    """
    if (
        not _ascii_digits(value)
        or len(value) not in GTIN_LENGTHS
        or len(set(value)) == 1
        or _gtin_check_digit(value[:-1]) != int(value[-1])
    ):
        raise ToolError(
            "gtin must be 8, 12, 13 or 14 ASCII digits with a valid GS1 "
            "check digit; preserve leading zeros and do not pass a repeating-digit placeholder."
        )
    return value


def validate_eprel_id(value: Any) -> str:
    """Return a strict EPREL registration number unchanged, or reject it."""
    if not isinstance(value, str) or not EPREL_ID_RE.fullmatch(value):
        raise ToolError(
            "eprel_id must be 1 to 12 ASCII digits, positive and without leading zeros."
        )
    return value


def gtin_digit_format(value: Any) -> bool:
    """Whether a catalog value has the digit/length shape of a GTIN."""
    return _ascii_digits(value) and len(value) in GTIN_LENGTHS


def same_gtin_with_zero_padding(left: str, right: str) -> bool:
    """Compare GTIN digit strings modulo equivalent leading zero padding."""
    return left.lstrip("0") == right.lstrip("0")


def canonical_eprel_url(eprel_id: Any) -> str:
    """Build the only EPREL product URL this server surfaces for a registration."""
    return f"{EPREL_PRODUCT_URL}{validate_eprel_id(eprel_id)}"
