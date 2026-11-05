import duckdb
import pytest

from adforge.ingest.scrub import EMAIL, PHONE, URL, scrub, scrub_sql

CASES = [
    ("Write to jane.doe+x@mail.example.org today", "Write to [removed] today"),
    ("See https://example.com/a?b=1 for photos", "See [removed] for photos"),
    ("Visit www.example.com now", "Visit [removed] now"),
    ("Call 555-123-4567 please", "Call [removed] please"),
    ("Call (555) 123-4567 please", "Call [removed] please"),
    ("Call +1 555 123 4567 please", "Call [removed] please"),
    ("Holds 8 oz and costs $12.99 for 2 packs", "Holds 8 oz and costs $12.99 for 2 packs"),
    ("Rated 4.5 by 1,200 buyers", "Rated 4.5 by 1,200 buyers"),
]


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_scrub_python(text, expected):
    assert scrub(text) == expected


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_scrub_duckdb_matches_python(text, expected):
    con = duckdb.connect()
    assert con.execute(f"select {scrub_sql('?')}", [text]).fetchall()[0][0] == expected


def test_each_pattern_on_its_own():
    import re

    assert re.fullmatch(EMAIL, "a.b@c.io")
    assert re.fullmatch(URL, "http://x.y/z")
    assert re.fullmatch(PHONE, "555.123.4567")
    assert scrub(None) is None
