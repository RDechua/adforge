import subprocess
import sys

from adforge.generate.estimate_cost import PRICES, estimate


def test_estimate_math():
    out = estimate(
        "L4", 100, out_tokens=50, tok_per_s=100, cold_start_s=60, overhead=1.0, cpu_cores=0, mem_gib=0
    )
    assert out["est_billed_s"] == 110.0
    assert out["est_cost_usd"] == round(110 * 0.000222, 4)


def test_over_budget_exits_2():
    script = PRICES.parents[2] / "src" / "adforge" / "generate" / "estimate_cost.py"
    cmd = [sys.executable, str(script), "--gpu", "A100-80GB", "--requests", "100000"]
    assert subprocess.run([*cmd, "--budget", "0.01"], capture_output=True).returncode == 2
    assert subprocess.run([*cmd, "--budget", "1000"], capture_output=True).returncode == 0
