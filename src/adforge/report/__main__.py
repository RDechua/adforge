"""Regenerate results.json, the charts, the consistency report, the README, and the project report.

make report
"""

import json
import subprocess
import sys

from adforge.report import figures, readme
from adforge.report.results import build, models_under_test
from adforge.settings import REPO_ROOT, get_settings


def main() -> None:
    settings = get_settings()
    reports = settings.reports_dir
    reports.mkdir(parents=True, exist_ok=True)
    repeats = settings.exports_dir / "labels_repeats.csv"
    if repeats.exists():
        script = REPO_ROOT / "src" / "adforge" / "labeling" / "agreement.py"
        subprocess.run(
            [sys.executable, str(script), str(repeats), "--out", str(reports / "consistency.json")],
            check=True,
            capture_output=True,
        )

    results = build(settings)
    models = models_under_test(settings)
    fig_dir = reports / "figures"
    written = [
        figures.frontier(results, models, fig_dir / "frontier.png"),
        figures.leaderboard(results, models, fig_dir / "leaderboard.png"),
        figures.cost_per_cell(results, models, fig_dir / "cost_per_1k.png"),
        figures.rule_rates(results, models, fig_dir / "length_compliance.png"),
        figures.judge_vs_human((results["judge_vs_human"] or {}).get("matrix", {}), fig_dir / "judge_vs_human.png"),
    ]
    (reports / "results.json").write_text(json.dumps(results, indent=2, default=str) + "\n")
    print(f"wrote {reports / 'results.json'}")
    for path in filter(None, written):
        print(f"wrote {path}")
    if not settings.is_fixture:
        for out, template in readme.DOCUMENTS.items():
            readme.write(REPO_ROOT / out, results, template)
            print(f"wrote {out}")


if __name__ == "__main__":
    main()
