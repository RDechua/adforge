#!/usr/bin/env python3
"""Rank models from pairwise verdicts with a Bradley-Terry model and product-level bootstrap.

Input: CSV or Parquet, one row per verdict, with columns
    product_id  unit of resampling (verdicts on the same product move together)
    model_a     first model in canonical order
    model_b     second model
    outcome     'a', 'b', or 'tie'   (canonical, never 'left'/'right')

Output: JSON (--out) plus a markdown table on stdout.
    log_strength      BT log-strength, centered so the geometric-mean model is 0
    ci95              bootstrap 2.5/97.5 percentiles of log_strength
    win_prob_vs_avg   chance of beating a model of average strength
    p_rank1           share of bootstrap fits where the model ranked first

Ties count as half a win for each side. A small prior (--prior virtual tied
comparisons per model pair) keeps the fit defined when data is sparse.
Standard library only; Parquet input needs duckdb.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path


def read_rows(path: Path) -> list[dict]:
    if path.suffix == ".parquet":
        import duckdb  # project dependency

        con = duckdb.connect()
        cur = con.execute("select * from read_parquet(?)", [str(path)])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def clean(rows: list[dict]) -> list[tuple[str, str, str, str]]:
    out = []
    for r in rows:
        a, b = str(r["model_a"]), str(r["model_b"])
        o = str(r["outcome"]).strip().lower()
        if a == b:
            continue  # same-model pairs carry no ranking information
        if o not in {"a", "b", "tie"}:
            raise ValueError(f"outcome must be a, b or tie, got {r['outcome']!r}")
        out.append((str(r["product_id"]), a, b, o))
    if not out:
        raise ValueError("no usable cross-model verdicts")
    return out


def fit(verdicts, models, prior=1.0, tol=1e-10, max_iter=10_000):
    idx = {m: i for i, m in enumerate(models)}
    k = len(models)
    w = [[0.0] * k for _ in range(k)]  # w[i][j]: wins of i over j (ties = 0.5)
    n = [[0.0] * k for _ in range(k)]  # comparisons between i and j
    for _, a, b, o in verdicts:
        i, j = idx[a], idx[b]
        s = 1.0 if o == "a" else 0.0 if o == "b" else 0.5
        w[i][j] += s
        w[j][i] += 1.0 - s
        n[i][j] += 1.0
        n[j][i] += 1.0
    for i in range(k):
        for j in range(k):
            if i != j:
                w[i][j] += prior / 2.0
                n[i][j] += prior
    p = [1.0] * k
    for _ in range(max_iter):
        new = []
        for i in range(k):
            wins = sum(w[i])
            denom = sum(n[i][j] / (p[i] + p[j]) for j in range(k) if j != i)
            new.append(wins / denom if denom > 0 else p[i])
        g = math.exp(sum(math.log(x) for x in new) / k)  # geometric-mean normalization
        new = [x / g for x in new]
        done = max(abs(x - y) for x, y in zip(new, p, strict=True)) < tol
        p = new
        if done:
            break
    return {m: math.log(p[idx[m]]) for m in models}


def percentile(xs, q):
    xs = sorted(xs)
    pos = (len(xs) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def rank(verdicts, bootstrap: int = 1000, prior: float = 1.0, seed: int = 0) -> dict:
    """Point fit plus product-level bootstrap. verdicts: (product_id, model_a, model_b, outcome) tuples."""
    models = sorted({v[1] for v in verdicts} | {v[2] for v in verdicts})
    point = fit(verdicts, models, prior)

    by_product = defaultdict(list)
    for v in verdicts:
        by_product[v[0]].append(v)
    products = sorted(by_product)
    rng = random.Random(seed)
    samples = {m: [] for m in models}
    rank1 = {m: 0 for m in models}
    for _ in range(bootstrap):
        draw = [v for p in rng.choices(products, k=len(products)) for v in by_product[p]]
        s = fit(draw, models, prior)
        for m in models:
            samples[m].append(s[m])
        rank1[max(s, key=s.get)] += 1

    rows = []
    for m in sorted(models, key=point.get, reverse=True):
        rows.append(
            {
                "model": m,
                "log_strength": round(point[m], 4),
                "ci95": [round(percentile(samples[m], 0.025), 4), round(percentile(samples[m], 0.975), 4)]
                if bootstrap
                else None,
                "win_prob_vs_avg": round(1 / (1 + math.exp(-point[m])), 4),
                "p_rank1": round(rank1[m] / bootstrap, 4) if bootstrap else None,
            }
        )

    pairs = defaultdict(lambda: [0, 0.0])
    for _, a, b, o in verdicts:
        key = tuple(sorted((a, b)))
        s = 1.0 if o == "a" else 0.0 if o == "b" else 0.5
        pairs[key][0] += 1
        pairs[key][1] += s if a == key[0] else 1.0 - s
    pair_rows = [{"a": a, "b": b, "n": c, "a_win_rate": round(sw / c, 4)} for (a, b), (c, sw) in sorted(pairs.items())]

    return {
        "models": rows,
        "pairs": pair_rows,
        "n_verdicts": len(verdicts),
        "n_products": len(products),
        "bootstrap": bootstrap,
        "prior": prior,
        "seed": seed,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path)
    ap.add_argument("--bootstrap", type=int, default=1000)
    ap.add_argument("--prior", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    verdicts = clean(read_rows(args.input))
    result = rank(verdicts, args.bootstrap, args.prior, args.seed)
    if args.out:
        args.out.write_text(json.dumps(result, indent=2))

    print("| model | log-strength | 95% CI | P(beat avg) | P(rank 1) |")
    print("| --- | --- | --- | --- | --- |")
    for r in result["models"]:
        ci = f"[{r['ci95'][0]:+.2f}, {r['ci95'][1]:+.2f}]" if r["ci95"] else "-"
        p1 = f"{r['p_rank1']:.2f}" if r["p_rank1"] is not None else "-"
        print(f"| {r['model']} | {r['log_strength']:+.2f} | {ci} | {r['win_prob_vs_avg']:.2f} | {p1} |")
    print(
        f"\n{result['n_verdicts']} verdicts over {result['n_products']} products, {args.bootstrap} bootstrap resamples."
    )
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # output piped to head etc.
        sys.exit(0)
