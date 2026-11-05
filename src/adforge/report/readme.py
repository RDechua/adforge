"""Render README.md and docs/PROJECT_REPORT.md from Jinja templates and results.json,
so no number in either document is typed by hand.

The prose is written for this run; every number in it comes from results.json, and a
template fails on any missing field instead of printing a blank.
"""

from pathlib import Path

import jinja2

from adforge import config

HERE = Path(__file__).parent
TEMPLATE = HERE / "README.md.j2"
# Output path (relative to the repo root) -> template.
DOCUMENTS = {"README.md": TEMPLATE, "docs/PROJECT_REPORT.md": HERE / "PROJECT_REPORT.md.j2"}

FUNNEL_STEPS = {
    "products": "Listings in the two categories",
    "english_title": "Has an English title",
    "allowed_type": "Not a gift card, bundle, digital code, or subscription",
    "min_features": "At least 3 features",
    "price": "Price above $0",
    "min_ratings": "At least 20 ratings",
    "brand": "Has a brand",
    "brief_length": "Brief of 300 to 1,200 characters",
    "eligible": "Duplicate titles dropped (eligible)",
}


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def usd(x: float | None) -> str:
    return "-" if x is None else f"${x:.2f}"


def num(x: int) -> str:
    return f"{x:,}"


def ci(pair: list[float] | None, fmt: str = "{:.0%}") -> str:
    return "-" if not pair else f"{fmt.format(pair[0])} to {fmt.format(pair[1])}"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def by_model(rows: list[dict]) -> dict[str, dict]:
    return {x["model"]: x for x in rows}


def facts(r: dict) -> dict:
    """The numbers the prose cites, picked out of results.json."""
    display = {k: v["display_name"] for k, v in config.load("experiments")["models"].items()}
    names = {h["model"]: display.get(h["model"], h["model"]) for h in r["head_to_head"]}
    ranked = sorted(r["head_to_head"], key=lambda h: -h["win_rate"])
    cells = sorted(r["gpu_cells"], key=lambda c: c["usd_per_1k_all_in"])
    gate = r["canary_gate"]
    q = r["rater"]
    return {
        "name": names,
        "top": ranked[0]["model"],
        "other": ranked[-1]["model"],
        "h2h": by_model(r["head_to_head"]),
        "board": by_model(r["leaderboard"]),
        "rates": by_model(r["rates"]),
        "cheapest": cells[0],
        "priciest": cells[-1],
        "startup_share": 1 - cells[0]["usd_per_1k_steady"] / cells[0]["usd_per_1k_all_in"],
        "n_models": len({c["model"] for c in cells}),
        "n_gpus": len({c["gpu"] for c in cells}),
        "headline_rule": next(x for x in r["rules_vs_human"] if x["rule"] == "len_headline_ok"),
        "n_rules": sum(not g["metric"].startswith("judge") for g in gate),
        "gate_passed": sum(g["pass"] for g in gate),
        "gate_n": len(gate),
        "n_canaries": max(g["n_canaries"] for g in gate),
        "judge_model": config.load("judge")["model"],
        "judge": by_model(r["judge_head_to_head"]),
        "rules_passed": sum(g["pass"] for g in gate if not g["metric"].startswith("judge")),
        "judge_rows": [g for g in gate if g["metric"].startswith("judge")],
        "gold_right": round(q["gold_accuracy"] * q["gold_n"]),
        "repeats_same": round(q["self_agreement"] * q["repeat_items"]),
    }


def model_table(r: dict, names: dict[str, str]) -> str:
    """One column per model: the headline comparison."""
    models = [h["model"] for h in r["head_to_head"]]
    h2h, judge, board, rates = (by_model(r[k]) for k in ("head_to_head", "judge_head_to_head", "leaderboard", "rates"))
    l4 = {c["model"]: c for c in r["gpu_cells"] if c["gpu"] == "L4"}
    rows = [
        ["Human win rate (95% CI)", *(f"**{pct(h2h[m]['win_rate'])}** ({ci(h2h[m]['ci95'])})" for m in models)],
        ["Judge win rate (95% CI)", *(f"{pct(judge[m]['win_rate'])} ({ci(judge[m]['ci95'])})" for m in models)],
        ["Ranked first in bootstrap resamples", *(pct(board[m]["p_rank1"]) for m in models)],
        ["Headline within 30 characters", *(pct(rates[m]["headline_ok"]) for m in models)],
        ["Description within 90 characters", *(pct(rates[m]["description_ok"]) for m in models)],
        ["Unsupported claim (judge)", *(pct(rates[m]["hallucination"]) for m in models)],
        ["Policy or format problem (judge)", *(pct(rates[m]["policy_judge"]) for m in models)],
        ["Cost per 1,000 ads on L4, all-in", *(usd(l4[m]["usd_per_1k_all_in"]) for m in models)],
    ]
    return table(["", *(names.get(m, m) for m in models)], rows)


def funnel_table(r: dict) -> str:
    funnel = r["data"]["funnel"]
    start = funnel["products"]
    return table(
        ["Step (cumulative)", "Products left", "Share of listings"],
        [[label, num(funnel[key]), pct(funnel[key] / start)] for key, label in FUNNEL_STEPS.items()],
    )


def gpu_table(r: dict) -> str:
    return table(
        ["Model", "GPU", "Verified device", "Output tok/s", "Cold start (s)", "$ / 1K ads all-in",
         "$ / 1K ads generating"],
        [[c["model"], c["gpu"], c["device"], f"{c['tok_per_s']:.0f}", f"{c['cold_start_s']:.0f}",
          f"${c['usd_per_1k_all_in']:.2f}", f"${c['usd_per_1k_steady']:.3f}"] for c in r["gpu_cells"]],
    )  # fmt: skip


def rates_table(r: dict) -> str:
    return table(
        ["Model", "Ads", "Format OK", "Headline OK", "Description OK", "Unsupported numbers", "Policy (rules)",
         "Judged ads", "Unsupported claim (judge)", "Policy (judge)"],
        [[x["model"], str(x["n_ads"]), pct(x["format_ok"]), pct(x["headline_ok"]), pct(x["description_ok"]),
          pct(x["unsupported_numbers"]), pct(x["policy_rules"]), str(x["n_judged"]), pct(x["hallucination"]),
          pct(x["policy_judge"])] for x in r["rates"]],
    )  # fmt: skip


def gate_table(r: dict) -> str:
    return table(
        ["Metric", "Targets", "Caught", "Clean flagged", "Pass"],
        [[g["metric"], ", ".join(g["targets"]) or "false positives only",
          f"{g['caught']}/{g['targeted']}" if g["targeted"] else "-", str(g["clean_flagged"]),
          "yes" if g["pass"] else "no"] for g in r["canary_gate"]],
    )  # fmt: skip


def render(r: dict) -> str:
    """The detailed tables and lines at the end of the README's results section."""
    parts = []
    if r["gpu_cells"]:
        parts += ["**Throughput and cost on the eval set**", gpu_table(r)]
    if r["rates"]:
        parts += ["**Ad quality rates on the eval set**", rates_table(r)]
    j = r["judge_vs_human"]
    if j and j["n_pairs"]:
        parts.append(
            f"**Judge vs human:** agreement {pct(j['agreement'])} on {j['n_pairs']} eval pairs, "
            f"Cohen's kappa {j['kappa']:.2f}; {pct(j['decisive_agreement'])} on the {j['n_decisive']} pairs where "
            f"both picked a winner. The judge changed its verdict when the ads swapped places on "
            f"{pct(j['position_inconsistency'])} of {j['n_judged_pairs']} judged pairs."
        )
    q = r["rater"]
    if q:
        parts.append(
            f"**Rater quality:** {q['labels']} labels; gold accuracy {pct(q['gold_accuracy'])} on {q['gold_n']} hidden "
            f"gold pairs; blind re-rate agreement {pct(q['self_agreement'])} (Krippendorff's alpha "
            f"{q['self_alpha'] if q['self_alpha'] is not None else '-'}) on {q['repeat_items']} repeats; "
            f"left-side share {pct(q['left_share'])}; median {q['median_seconds']} s per pair."
        )
    if r["canary_gate"]:
        parts += ["**Canary gate** (each metric must catch its planted errors and flag at most 1 clean ad)",
                  gate_table(r)]  # fmt: skip
    spend = r["spend_usd"]
    parts.append(f"**Spend:** GPU {usd(spend['gpu'])}, judge {usd(spend['judge'])}. "
                 f"Generated from commit `{r['git_sha'][:7]}`.")  # fmt: skip
    return "\n\n".join(parts)


def write(out: Path, results: dict, template: Path = TEMPLATE) -> None:
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, keep_trailing_newline=True, autoescape=False)
    env.filters.update(pct=pct, usd=usd, num=num, ci=ci)
    f = facts(results)
    tables = {
        "models": model_table(results, f["name"]),
        "funnel": funnel_table(results),
        "gpu": gpu_table(results),
        "rates": rates_table(results),
        "gate": gate_table(results),
        "detail": render(results),
    }
    text = env.from_string(template.read_text()).render(r=results, f=f, t=tables)
    out.write_text(text)
