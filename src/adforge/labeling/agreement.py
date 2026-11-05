#!/usr/bin/env python3
"""Label quality report: Krippendorff's alpha (nominal) plus per-operator QA.

Input: CSV or Parquet export from the labeling app, one row per submitted label:
    item_id       the pair being judged (identical for every operator who saw it)
    operator_id
    outcome       canonical verdict 'a' | 'b' | 'tie'
                  (map the on-screen side back to the canonical pair order first;
                  raw 'left'/'right' choices are NOT comparable across operators)
Optional columns (used when present):
    is_gold       true/false or 1/0
    gold_correct  true/false or 1/0 (gold rows only)
    side          on-screen pick 'left' | 'right' | 'tie' (for position bias)
    duration_ms   time on task

Gold rows are excluded from alpha unless --include-gold (they are not a
representative sample of items). If an operator labeled an item twice, the
last row wins. Standard library only; Parquet input needs duckdb.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from itertools import combinations
from pathlib import Path

TRUE = {"1", "true", "t", "yes", "y"}


def read_rows(path: Path) -> list[dict]:
    if path.suffix == ".parquet":
        import duckdb

        cur = duckdb.connect().execute("select * from read_parquet(?)", [str(path)])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def as_bool(v) -> bool | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in TRUE


def krippendorff_nominal(units: dict[str, list[str]]) -> tuple[float | None, int]:
    """units: item -> one value per coder. Returns (alpha, number of pairable units)."""
    o = defaultdict(float)
    pairable = 0
    for values in units.values():
        m = len(values)
        if m < 2:
            continue
        pairable += 1
        for i, j in ((i, j) for i in range(m) for j in range(m) if i != j):
            o[(values[i], values[j])] += 1.0 / (m - 1)
    cats = sorted({c for c, _ in o} | {k for _, k in o})
    n_c = {c: sum(o[(c, k)] for k in cats) for c in cats}
    n = sum(n_c.values())
    disagree = sum(v for (c, k), v in o.items() if c != k)
    expected = sum(n_c[c] * n_c[k] for c in cats for k in cats if c != k)
    if n <= 1 or expected == 0:
        return None, pairable  # undefined: no overlap, or only one category used
    return 1.0 - (n - 1) * disagree / expected, pairable


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("--include-gold", action="store_true")
    ap.add_argument("--too-fast-ms", type=int, default=3000)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    rows = read_rows(args.input)
    for r in rows:
        r["outcome"] = str(r["outcome"]).strip().lower()
        if r["outcome"] not in {"a", "b", "tie"}:
            raise ValueError(f"outcome must be a, b or tie (canonical), got {r['outcome']!r}")
        r["is_gold"] = as_bool(r.get("is_gold")) or False

    latest = {}
    for r in rows:  # last label per (item, operator) wins
        latest[(str(r["item_id"]), str(r["operator_id"]))] = r["outcome"]
    gold_items = {str(r["item_id"]) for r in rows if r["is_gold"]}
    units = defaultdict(list)
    for (item, _op), outcome in latest.items():
        if args.include_gold or item not in gold_items:
            units[item].append(outcome)
    alpha, pairable = krippendorff_nominal(units)

    pair_total = pair_agree = 0
    for values in units.values():
        for x, y in combinations(values, 2):
            pair_total += 1
            pair_agree += x == y

    per_op = defaultdict(list)
    for r in rows:
        per_op[str(r["operator_id"])].append(r)
    operators = []
    for op, rs in sorted(per_op.items()):
        gold = [r for r in rs if r["is_gold"] and as_bool(r.get("gold_correct")) is not None]
        sides = [
            str(r.get("side", "")).lower() for r in rs if str(r.get("side", "")).lower() in {"left", "right"}
        ]
        durs = [float(r["duration_ms"]) for r in rs if r.get("duration_ms") not in (None, "")]
        operators.append(
            {
                "operator_id": op,
                "n_labels": len(rs),
                "gold_n": len(gold),
                "gold_accuracy": round(sum(as_bool(r["gold_correct"]) for r in gold) / len(gold), 4)
                if gold
                else None,
                "left_share_excl_ties": round(sides.count("left") / len(sides), 4) if sides else None,
                "median_seconds": round(statistics.median(durs) / 1000, 2) if durs else None,
                "too_fast_share": round(sum(d < args.too_fast_ms for d in durs) / len(durs), 4)
                if durs
                else None,
            }
        )

    all_sides = [
        str(r.get("side", "")).lower() for r in rows if str(r.get("side", "")).lower() in {"left", "right"}
    ]
    result = {
        "krippendorff_alpha_nominal": round(alpha, 4) if alpha is not None else None,
        "pairable_items": pairable,
        "pairwise_percent_agreement": round(pair_agree / pair_total, 4) if pair_total else None,
        "n_labels": len(rows),
        "gold_excluded_from_alpha": not args.include_gold,
        "left_share_excl_ties": round(all_sides.count("left") / len(all_sides), 4) if all_sides else None,
        "operators": operators,
    }
    if args.out:
        args.out.write_text(json.dumps(result, indent=2))

    a = result["krippendorff_alpha_nominal"]
    pa = result["pairwise_percent_agreement"]
    shown = a if a is not None else "undefined"
    print(f"Krippendorff's alpha (nominal): {shown} over {pairable} items with 2+ labels")
    print(f"Pairwise percent agreement: {pa if pa is not None else '-'}")
    print("\n| operator | labels | gold acc | left share | median s | too fast |")
    print("| --- | --- | --- | --- | --- | --- |")

    def fmt(v):
        return "-" if v is None else v

    for o in operators:
        print(
            f"| {o['operator_id']} | {o['n_labels']} | {fmt(o['gold_accuracy'])} | "
            f"{fmt(o['left_share_excl_ties'])} | {fmt(o['median_seconds'])} | {fmt(o['too_fast_share'])} |"
        )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
