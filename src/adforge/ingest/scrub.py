"""Patterns that remove contact details from review text.

The same pattern strings run in DuckDB (RE2) at ingestion and in Python tests, so
they stick to syntax both engines share.
"""

import re

REPLACEMENT = "[removed]"

EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
URL = r"(https?://|www\.)[^\s]+"
# US-style numbers: 555-123-4567, (555) 123-4567, 555.123.4567, +1 555 123 4567
PHONE = r"(\+?1[\s.-]?)?\(?[0-9]{3}\)?[\s.-]?[0-9]{3}[\s.-][0-9]{4}"

PATTERNS = {"email": EMAIL, "url": URL, "phone": PHONE}


def scrub(text: str | None) -> str | None:
    if text is None:
        return None
    for pattern in PATTERNS.values():
        text = re.sub(pattern, REPLACEMENT, text)
    return text


def scrub_sql(column: str) -> str:
    """DuckDB expression applying the same replacements as scrub()."""
    expr = column
    for pattern in PATTERNS.values():
        expr = f"regexp_replace({expr}, '{pattern}', '{REPLACEMENT}', 'g')"
    return expr
