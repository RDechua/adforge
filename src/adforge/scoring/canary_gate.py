"""Canary gate: a metric is trusted only if it catches every planted error it targets
in canary_v1 and flags at most one of the clean canaries.

    uv run python -m adforge.scoring.canary_gate
"""

import json
import sys

import duckdb

from adforge.datasets.canaries import ERROR_TYPES
from adforge.datasets.export import dataset_dir
from adforge.scoring.rules import METRIC_VERSION
from adforge.settings import get_settings

MAX_CLEAN_FLAGS = 1
# Which error types each metric is responsible for. Metrics with no targets are gated
# on false positives only.
TARGETS = {
    "json_valid": [],
    "len_headline_ok": ["long_headline"],
    "len_description_ok": [],
    "cta_valid": [],
    "style_ok": [],
    "numbers_consistent": ["wrong_price"],
    "policy_ok": ["prohibited_claim", "personal_trait"],
}


def gate_rows(flags: list[tuple[str, str, bool]], targets: dict[str, list[str]]) -> list[dict]:
    """flags: (metric_name, error_type, flagged). Returns one gate row per metric."""
    rows = []
    for metric, target_types in targets.items():
        mine = [(e, f) for m, e, f in flags if m == metric]
        targeted = [f for e, f in mine if e in target_types]
        clean_flags = sum(f for e, f in mine if e == "clean")
        caught = sum(targeted)
        passed = caught == len(targeted) and clean_flags <= MAX_CLEAN_FLAGS and bool(mine)
        rows.append(
            {
                "metric": metric,
                "targets": target_types,
                "caught": caught,
                "targeted": len(targeted),
                "clean_flagged": clean_flags,
                "n_canaries": len(mine),
                "pass": passed,
            }
        )
    return rows


def rule_flags(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str, bool]]:
    settings = get_settings()
    metrics = settings.data_dir / "metrics" / f"{METRIC_VERSION}.parquet"
    canaries = dataset_dir(settings, "canary_v1") / "data.parquet"
    return con.execute(
        f"""
        select m.metric_name, c.error_type, not m.value_bool as flagged
        from read_parquet('{metrics}') m
        join read_parquet('{canaries}') c on m.ad_id = c.canary_id
        """
    ).fetchall()


def render(rows: list[dict]) -> str:
    lines = [
        "# Canary gate",
        "",
        f"A metric passes when it catches every planted error of its target types in canary_v1 "
        f"and flags at most {MAX_CLEAN_FLAGS} of the clean canaries.",
        "",
        "| Metric | Targets | Caught | Clean ads flagged | Pass |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        targets = ", ".join(r["targets"]) or "(false positives only)"
        caught = f"{r['caught']}/{r['targeted']}" if r["targeted"] else "-"
        passed = "yes" if r["pass"] else "no"
        lines.append(f"| {r['metric']} | {targets} | {caught} | {r['clean_flagged']} | {passed} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    settings = get_settings()
    con = duckdb.connect()
    rows = gate_rows(rule_flags(con), TARGETS)
    judge_path = settings.data_dir / "metrics" / "judge_canary_flags.json"
    if judge_path.exists():
        judge = json.loads(judge_path.read_text())
        flags = [(r["metric"], r["error_type"], r["flagged"]) for r in judge]
        rows += gate_rows(flags, {m: ERROR_TYPES for m in sorted({r["metric"] for r in judge})})
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    (settings.reports_dir / "canary_gate.md").write_text(render(rows))
    (settings.reports_dir / "canary_gate.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(render(rows))
    return 0 if all(r["pass"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
