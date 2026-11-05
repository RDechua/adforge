#!/usr/bin/env python3
"""Estimate the cost of one Modal GPU run before launching it, and gate it on a budget.

Example:
    python src/adforge/generate/estimate_cost.py --gpu L4 --requests 800 --out-tokens 80 --budget 5

Billed time = cold start + generation time x overhead, where generation time is
requests x out-tokens / tok-per-s. The default --tok-per-s is deliberately
pessimistic so first-run estimates come out high; after one real run, pass the
measured aggregate output tokens/second for that model x GPU cell.
Cost = billed seconds x (GPU rate + cores x CPU rate + GiB x memory rate),
using the newest row of the price table for that GPU (dbt/seeds/dim_gpu_price.csv).

Exit codes: 0 = within budget, 2 = over budget (do not launch), 1 = bad input.
Standard library only.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

PRICES = Path(__file__).resolve().parents[3] / "dbt" / "seeds" / "dim_gpu_price.csv"

DEFAULTS = {
    "out_tokens": 80.0,
    "tok_per_s": 250.0,
    "cold_start_s": 300.0,
    "overhead": 1.2,
    "cpu_cores": 4.0,
    "mem_gib": 32.0,
}


def load_price(path: Path, gpu: str) -> dict:
    today = date.today().isoformat()
    rows = [r for r in csv.DictReader(path.open()) if r["gpu"] == gpu and r["valid_from"] <= today]
    if not rows:
        names = sorted({r["gpu"] for r in csv.DictReader(path.open())})
        raise SystemExit(f"error: no price for GPU {gpu!r}; known: {', '.join(names)}")
    return max(rows, key=lambda r: r["valid_from"])


def estimate(
    gpu: str,
    requests: int,
    out_tokens: float | None = None,
    tok_per_s: float | None = None,
    cold_start_s: float | None = None,
    overhead: float | None = None,
    cpu_cores: float | None = None,
    mem_gib: float | None = None,
    prices: Path | None = None,
    budget: float | None = None,
) -> dict:
    """Estimated billed seconds and cost for one run. None means the default."""
    out_tokens = DEFAULTS["out_tokens"] if out_tokens is None else out_tokens
    tok_per_s = DEFAULTS["tok_per_s"] if tok_per_s is None else tok_per_s
    cold_start_s = DEFAULTS["cold_start_s"] if cold_start_s is None else cold_start_s
    overhead = DEFAULTS["overhead"] if overhead is None else overhead
    cpu_cores = DEFAULTS["cpu_cores"] if cpu_cores is None else cpu_cores
    mem_gib = DEFAULTS["mem_gib"] if mem_gib is None else mem_gib
    if requests <= 0 or tok_per_s <= 0:
        raise ValueError("requests and tok_per_s must be positive")

    p = load_price(prices or PRICES, gpu)
    gen_s = requests * out_tokens / tok_per_s * overhead
    billed_s = cold_start_s + gen_s
    rate = (
        float(p["usd_per_sec"])
        + cpu_cores * float(p["cpu_usd_per_core_sec"])
        + mem_gib * float(p["mem_usd_per_gib_sec"])
    )
    cost = billed_s * rate
    over = budget is not None and cost > budget
    return {
        "gpu": gpu,
        "modal_string": p["modal_string"],
        "price_valid_from": p["valid_from"],
        "requests": requests,
        "est_generation_s": round(gen_s, 1),
        "est_billed_s": round(billed_s, 1),
        "usd_per_hour_all_in": round(rate * 3600, 4),
        "est_cost_usd": round(cost, 4),
        "est_usd_per_1k_requests": round(cost / requests * 1000, 4),
        "budget_usd": budget,
        "verdict": "OVER_BUDGET" if over else "OK",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gpu", required=True, help="price-table name, e.g. L4, A100-80GB")
    ap.add_argument("--requests", type=int, required=True, help="number of prompts x variants")
    ap.add_argument(
        "--out-tokens", type=float, default=DEFAULTS["out_tokens"], help="average output tokens per request"
    )
    ap.add_argument(
        "--tok-per-s", type=float, default=DEFAULTS["tok_per_s"], help="aggregate output tokens/s"
    )
    ap.add_argument(
        "--cold-start-s", type=float, default=DEFAULTS["cold_start_s"], help="container start + load"
    )
    ap.add_argument(
        "--overhead", type=float, default=DEFAULTS["overhead"], help="prefill, batching gaps, retries"
    )
    ap.add_argument("--cpu-cores", type=float, default=DEFAULTS["cpu_cores"])
    ap.add_argument("--mem-gib", type=float, default=DEFAULTS["mem_gib"])
    ap.add_argument("--budget", type=float, default=None, help="USD; exit 2 if the estimate exceeds it")
    ap.add_argument(
        "--prices", type=Path, default=None, help="price CSV (default: dbt/seeds/dim_gpu_price.csv)"
    )
    ap.add_argument("--json", action="store_true", help="print JSON only")
    args = ap.parse_args()
    try:
        out = estimate(
            args.gpu,
            args.requests,
            args.out_tokens,
            args.tok_per_s,
            args.cold_start_s,
            args.overhead,
            args.cpu_cores,
            args.mem_gib,
            args.prices,
            args.budget,
        )
    except ValueError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(out))
    else:
        print(
            f"{out['gpu']} ({out['modal_string']}): ~{out['est_billed_s'] / 60:.1f} min billed, "
            f"~${out['est_cost_usd']:.2f} total, ~${out['est_usd_per_1k_requests']:.3f} per 1K requests "
            f"(all-in ${out['usd_per_hour_all_in']:.2f}/h, prices from {out['price_valid_from']})"
        )
        if args.budget is not None:
            print(f"budget ${args.budget:.2f}: {out['verdict']}")
    return 2 if out["verdict"] == "OVER_BUDGET" else 0


if __name__ == "__main__":
    sys.exit(main())
