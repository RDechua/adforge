"""Render the README's results section from results.json, between two marker comments,
so no number in the README is ever typed by hand."""

from pathlib import Path

START = "<!-- results:start -->"
END = "<!-- results:end -->"


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100 * x:.0f}%"


def ci(pair: list[float] | None, fmt: str = "{:.0%}") -> str:
    return "-" if not pair else f"{fmt.format(pair[0])} to {fmt.format(pair[1])}"


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def render(r: dict) -> str:
    parts = []
    if r["head_to_head"]:
        parts.append("**Head to head (human labels, pass 1, gold pairs excluded)**\n")
        parts.append(table(
            ["Model", "Products", "Win rate", "95% CI (product bootstrap)"],
            [[h["model"], str(h["n_products"]), pct(h["win_rate"]), ci(h["ci95"])] for h in r["head_to_head"]],
        ))  # fmt: skip
    if r["gpu_cells"]:
        parts.append("**Throughput and cost on the eval set**\n")
        parts.append(table(
            ["Model", "GPU", "Verified device", "Output tok/s", "Cold start (s)", "$ / 1K ads all-in",
             "$ / 1K ads steady"],
            [[c["model"], c["gpu"], c["device"], f"{c['tok_per_s']:.0f}", f"{c['cold_start_s']:.0f}",
              f"${c['usd_per_1k_all_in']:.2f}", f"${c['usd_per_1k_steady']:.3f}"] for c in r["gpu_cells"]],
        ))  # fmt: skip
    if r["rates"]:
        parts.append("**Ad quality rates on the eval set**\n")
        parts.append(table(
            ["Model", "Ads", "Format OK", "Unsupported numbers", "Policy (rules)", "Hallucination (judge)",
             "Policy (judge)"],
            [[x["model"], str(x["n_ads"]), pct(x["format_ok"]), pct(x["unsupported_numbers"]), pct(x["policy_rules"]),
              pct(x["hallucination"]), pct(x["policy_judge"])] for x in r["rates"]],
        ))  # fmt: skip
    j = r["judge_vs_human"]
    if j and j["n_pairs"]:
        parts.append(
            f"**Judge vs human:** agreement {pct(j['agreement'])} on {j['n_pairs']} eval pairs, "
            f"Cohen's kappa {j['kappa']:.2f}; the judge changed its verdict when the ads swapped places on "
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
        parts.append("**Canary gate** (each metric must catch its planted errors and flag at most 1 clean ad)\n")
        parts.append(table(
            ["Metric", "Targets", "Caught", "Clean flagged", "Pass"],
            [[g["metric"], ", ".join(g["targets"]) or "false positives only",
              f"{g['caught']}/{g['targeted']}" if g["targeted"] else "-", str(g["clean_flagged"]),
              "yes" if g["pass"] else "no"] for g in r["canary_gate"]],
        ))  # fmt: skip
    spend = r["spend_usd"]
    gpu = "-" if spend["gpu"] is None else f"${spend['gpu']:.2f}"
    parts.append(f"**Spend:** GPU {gpu}, judge ${spend['judge']:.2f}. Generated from commit `{r['git_sha'][:7]}`.")
    return "\n\n".join(parts)


def update(readme: Path, results: dict) -> None:
    text = readme.read_text()
    if START not in text or END not in text:
        raise ValueError(f"{readme} needs {START} and {END} markers")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    readme.write_text(f"{head}{START}\n{render(results)}\n{END}{tail}")
