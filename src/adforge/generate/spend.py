"""Actual Modal spend for this project, from the workspace billing report.

Costs come per app per hour. Each generation session records its Modal app ID, so
app costs can be attributed to runs; anything else (weight downloads, failed
attempts) is reported as overhead.

    uv run python -m adforge.generate.spend --since 2026-11-05
"""

import argparse
import json
from datetime import UTC, datetime

import modal

from adforge.settings import get_settings

APP_NAMES = {"adforge-gen", "adforge-probe"}


def billing_items(since: datetime) -> list[dict]:
    items = modal.Workspace.from_context().billing.report(start=since, resolution="h")
    return [
        {"app_id": i.object_id, "app_name": i.description, "hour": str(i.interval_start), "cost_usd": float(i.cost)}
        for i in items
        if i.description in APP_NAMES
    ]


def run_app_ids() -> dict[str, str]:
    """Modal app ID -> run_id, from every run's sessions file."""
    out = {}
    for path in get_settings().runs_dir.glob("*/sessions.jsonl"):
        for line in path.read_text().splitlines():
            session = json.loads(line)
            if session.get("modal_app_id"):
                out[session["modal_app_id"]] = path.parent.name
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", required=True, help="YYYY-MM-DD (UTC)")
    args = ap.parse_args()
    since = datetime.fromisoformat(args.since).replace(tzinfo=UTC)
    items = billing_items(since)
    apps = run_app_ids()
    by_run: dict[str, float] = {}
    for item in items:
        key = apps.get(item["app_id"], "overhead")
        by_run[key] = by_run.get(key, 0.0) + item["cost_usd"]
    for run_id, cost in by_run.items():
        path = get_settings().runs_dir / run_id / "run.json"
        if run_id != "overhead" and path.exists():
            run = json.loads(path.read_text())
            run["actual_cost_usd"] = round(cost, 6)
            path.write_text(json.dumps(run, indent=2))
    total = sum(by_run.values())
    report = {"since": args.since, "total_usd": round(total, 4), "by_run": {k: round(v, 4) for k, v in by_run.items()}}
    out = get_settings().reports_dir / "spend_gpu.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
