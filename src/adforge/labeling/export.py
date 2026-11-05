"""Label exports and quality stats.

    uv run python -m adforge.labeling.export
writes, under exports/ (git-ignored):
    labels.csv            every label, one row per submission (operator_id = pass)
    labels_repeats.csv    the repeated items only, pass 2 written under the original item_id,
                          so agreement.py sees pass 1 and pass 2 as two coders on the same items
    human_verdicts.csv    pass-1 eval labels as (product_id, model_a, model_b, outcome) for rankings
"""

import csv
import io
import sqlite3
import statistics

from adforge.labeling.db import connect
from adforge.settings import get_settings

LABEL_COLUMNS = [
    "item_id", "operator_id", "outcome", "side", "is_gold", "gold_correct", "duration_ms",
    "guideline_version", "flag_unsupported_a", "flag_unsupported_b", "flag_policy_a", "flag_policy_b",
    "submitted_at", "product_id", "gen_a_id", "gen_b_id", "kind", "repeat_of",
]  # fmt: skip

LABELS_QUERY = """
    select l.item_id, l.pass as operator_id, l.outcome, l.side, i.kind = 'gold' as is_gold, l.gold_correct,
           l.duration_ms, l.guideline_version, l.flag_unsupported_a, l.flag_unsupported_b, l.flag_policy_a,
           l.flag_policy_b, l.submitted_at, i.product_id, i.gen_a_id, i.gen_b_id, i.kind, i.repeat_of
    from labels l join items i using (item_id)
    order by l.label_id
"""


def to_csv(columns: list[str], rows: list) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows([[row[c] for c in columns] for row in rows])
    return buf.getvalue()


def labels_csv(con: sqlite3.Connection) -> str:
    return to_csv(LABEL_COLUMNS, con.execute(LABELS_QUERY).fetchall())


def repeats_csv(con: sqlite3.Connection) -> str:
    rows = con.execute(
        """
        select r.repeat_of as item_id, 'pass1' as operator_id, l1.outcome, l1.side, l1.duration_ms
        from items r join labels l1 on l1.item_id = r.repeat_of and l1.pass = 'pass1'
        where r.kind = 'repeat'
          and exists (select 1 from labels l2 where l2.item_id = r.item_id and l2.pass = 'pass2')
        union all
        select r.repeat_of, 'pass2', l2.outcome, l2.side, l2.duration_ms
        from items r join labels l2 on l2.item_id = r.item_id and l2.pass = 'pass2'
        where r.kind = 'repeat'
        order by 1, 2
        """
    ).fetchall()
    return to_csv(["item_id", "operator_id", "outcome", "side", "duration_ms"], rows)


def verdicts_csv(con: sqlite3.Connection) -> str:
    rows = con.execute(
        """
        select i.product_id, i.model_a, i.model_b, l.outcome, i.item_id
        from labels l join items i using (item_id)
        where i.kind = 'eval' and l.pass = 'pass1'
        order by i.product_id
        """
    ).fetchall()
    return to_csv(["product_id", "model_a", "model_b", "outcome", "item_id"], rows)


def stats(con: sqlite3.Connection) -> dict:
    out = {}
    for pass_name in ("pass1", "pass2"):
        rows = con.execute(
            "select l.*, i.kind from labels l join items i using (item_id) where l.pass = ?", [pass_name]
        ).fetchall()
        gold = [r["gold_correct"] for r in rows if r["kind"] == "gold"]
        picks = [r["side"] for r in rows if r["side"] != "tie"]
        out[pass_name] = {
            "labels": len(rows),
            "gold_n": len(gold),
            "gold_accuracy": round(sum(gold) / len(gold), 3) if gold else None,
            "left_share": round(picks.count("left") / len(picks), 3) if picks else None,
            "tie_share": round(sum(r["side"] == "tie" for r in rows) / len(rows), 3) if rows else None,
            "median_seconds": round(statistics.median(r["duration_ms"] for r in rows) / 1000, 1) if rows else None,
        }
    return out


def main() -> None:
    settings = get_settings()
    con = connect(settings.data_dir / "labels.sqlite")
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    for name, text in (
        ("labels.csv", labels_csv(con)),
        ("labels_repeats.csv", repeats_csv(con)),
        ("human_verdicts.csv", verdicts_csv(con)),
    ):
        (settings.exports_dir / name).write_text(text)
        print(f"wrote {settings.exports_dir / name} ({text.count(chr(10)) - 1} rows)")


if __name__ == "__main__":
    main()
