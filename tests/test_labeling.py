import json
import re

import pytest
from fastapi.testclient import TestClient

from adforge.labeling import app as app_module
from adforge.labeling.app import canonical
from adforge.labeling.db import connect
from adforge.labeling.export import labels_csv, repeats_csv, stats, verdicts_csv

AD = {"headline": "H", "description": "D", "cta": "Shop now"}
ITEMS = [
    # item_id, kind, repeat_of, gold_outcome, left_is_a, queue_pos
    ("e1", "eval", None, None, 1, 0),
    ("g1", "gold", None, "b", 0, 1),
    ("e2", "eval", None, None, 0, 2),
    ("r1", "repeat", "e1", None, 0, 3),
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    con = connect(tmp_path / "labels.sqlite")
    for item_id, kind, repeat_of, gold, left_is_a, pos in ITEMS:
        con.execute(
            "insert into items values (?, 'p1', 'ga', 'gb', 'm1', 'm2', ?, ?, ?, 'BRIEF', ?, ?, ?, ?)",
            [item_id, kind, repeat_of, gold, json.dumps(AD), json.dumps(AD), left_is_a, pos],
        )
    con.commit()
    monkeypatch.setattr(app_module, "db", lambda: connect(tmp_path / "labels.sqlite"))
    return TestClient(app_module.app), tmp_path


@pytest.mark.parametrize(
    ("side", "left_is_a", "outcome"),
    [
        ("left", True, "a"),
        ("left", False, "b"),
        ("right", True, "b"),
        ("right", False, "a"),
        ("tie", True, "tie"),
    ],
)
def test_canonical(side, left_is_a, outcome):
    assert canonical(side, left_is_a) == outcome


def current_item(html: str) -> str:
    return re.search(r'action="/label/(\w+)"', html).group(1)


def test_full_session(client):
    http, tmp_path = client
    page = http.get("/").text
    started = re.search(r'name="started_at" value="([^"]+)"', page).group(1)
    seen = []
    for side, flag in [("left", {}), ("left", {"left_policy": "true"}), ("tie", {})]:
        item_id = current_item(page)
        seen.append(item_id)
        page = http.post(f"/label/{item_id}", data={"side": side, "started_at": started, **flag}).text
    assert seen == ["e1", "g1", "e2"]
    assert "Part 1 done" in page  # break before the repeats
    page = http.get("/card?go=1").text
    assert current_item(page) == "r1" and "Part 2" in page
    page = http.post("/label/r1", data={"side": "right", "started_at": started}).text
    assert "All done" in page
    # A double submit is ignored.
    http.post("/label/r1", data={"side": "left", "started_at": started})

    con = connect(tmp_path / "labels.sqlite")
    rows = {r["item_id"]: r for r in con.execute("select * from labels").fetchall()}
    assert len(rows) == 4
    assert rows["e1"]["outcome"] == "a"  # left, left_is_a
    assert rows["g1"]["outcome"] == "b" and rows["g1"]["gold_correct"] == 1  # left, left_is_b
    assert rows["g1"]["flag_policy_b"] == 1 and rows["g1"]["flag_policy_a"] == 0
    assert rows["r1"]["outcome"] == "a"  # right with left_is_b: same ad as pass 1, sides swapped
    assert "pass2" in labels_csv(con)
    repeats = repeats_csv(con).splitlines()
    assert repeats[1:] == [
        f"e1,pass1,a,left,{rows['e1']['duration_ms']}",
        f"e1,pass2,a,right,{rows['r1']['duration_ms']}",
    ]
    assert verdicts_csv(con).count("\n") == 3  # header + two eval items
    s = stats(con)
    assert s["pass1"]["gold_accuracy"] == 1.0 and s["pass1"]["left_share"] == 1.0
