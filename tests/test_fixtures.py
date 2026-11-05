import json

from adforge import fixtures
from adforge.settings import FIXTURE_DIR


def test_committed_fixture_matches_generator(tmp_path):
    for path in fixtures.write(tmp_path):
        assert path.read_text() == (FIXTURE_DIR / path.name).read_text(), path.name


def test_fixture_has_edge_cases():
    products = [json.loads(line) for line in (FIXTURE_DIR / "meta_All_Beauty.jsonl").read_text().splitlines()]
    reviews = [json.loads(line) for line in (FIXTURE_DIR / "All_Beauty.jsonl").read_text().splitlines()]
    assert any(p["price"] == "None" for p in products)
    assert any("Brand" not in p["details"] for p in products)
    assert any(p["features"] == [] for p in products)
    assert any("<b>" in " ".join(p["description"]) for p in products)
    assert any("@example.com" in r["text"] for r in reviews)
    assert any(r["rating"] > 5 for r in reviews)
