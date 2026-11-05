"""Charts for the readout, written as PNGs to reports/figures/.

Models keep the same color in every chart (fixed order, never by rank); GPUs are told
apart by marker shape and direct labels, so no chart relies on color alone.
"""

from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
GRID = "#e4e3df"
SERIES = ["#2a78d6", "#eb6834"]  # validated categorical slots 1 and 2
BLUES = ["#e6effb", "#9ec5f4", "#5598e7", "#256abf", "#104281"]
MARKERS = {"L4": "o", "A100-80GB": "s", "A100-40GB": "D", "mock": "^"}


def style(ax, title: str, xlabel: str = "", ylabel: str = "") -> None:
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", color=INK, fontsize=12, pad=10)
    ax.set_xlabel(xlabel, color=INK_SECONDARY)
    ax.set_ylabel(ylabel, color=INK_SECONDARY)
    ax.tick_params(colors=INK_SECONDARY, length=0)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)


def new_figure(width: float = 7, height: float = 4):
    fig, ax = plt.subplots(figsize=(width, height), dpi=150)
    fig.patch.set_facecolor(SURFACE)
    return fig, ax


def save(fig, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
    return path


def color_for(models: list[str]) -> dict[str, str]:
    return {m: SERIES[i % len(SERIES)] for i, m in enumerate(models)}


def frontier(results: dict, models: list[str], out: Path) -> Path | None:
    """Cost per 1K ads (all-in) against each model's human win rate, one dot per model x GPU."""
    rates = {h["model"]: h for h in results["head_to_head"] if h["win_rate"] is not None}
    cells = [c for c in results["gpu_cells"] if c["model"] in rates]
    if not cells:
        return None
    colors = color_for(models)
    fig, ax = new_figure()
    for c in cells:
        h = rates[c["model"]]
        low, high = h["ci95"]
        x, y = c["usd_per_1k_all_in"], h["win_rate"]
        ax.errorbar(x, y, yerr=[[y - low], [high - y]], color=colors[c["model"]], linewidth=1.5, capsize=0)
        ax.scatter(x, y, s=70, color=colors[c["model"]], marker=MARKERS.get(c["gpu"], "o"), zorder=3,
                   edgecolors=SURFACE, linewidths=2)  # fmt: skip
        ax.annotate(f"{c['model']} · {c['gpu']}", (x, y), xytext=(8, 6), textcoords="offset points",
                    color=INK, fontsize=9)  # fmt: skip
    ax.axhline(0.5, color=INK_SECONDARY, linewidth=1, linestyle=(0, (3, 3)))
    ax.set_ylim(0, 1)
    ax.set_xlim(0, max(c["usd_per_1k_all_in"] for c in cells) * 1.35)  # room for the labels
    style(ax, "Cost vs quality", "USD per 1,000 ads (all-in, incl. cold start)", "Human win rate (95% CI)")
    return save(fig, out)


def leaderboard(results: dict, models: list[str], out: Path) -> Path | None:
    board = results["leaderboard"]
    if not board:
        return None
    colors = color_for(models)
    fig, ax = new_figure(7, 1.2 + 0.6 * len(board))
    for i, row in enumerate(reversed(board)):
        low, high = row["ci95"]
        ax.plot([low, high], [i, i], color=colors.get(row["model"], INK), linewidth=2, solid_capstyle="round")
        ax.scatter(row["log_strength"], i, s=70, color=colors.get(row["model"], INK), zorder=3,
                   edgecolors=SURFACE, linewidths=2)  # fmt: skip
    ax.axvline(0, color=INK_SECONDARY, linewidth=1, linestyle=(0, (3, 3)))
    ax.set_yticks(range(len(board)), [r["model"] for r in reversed(board)])
    ax.set_ylim(-0.6, len(board) - 0.4)
    style(ax, "Bradley-Terry strength from human labels", "Log-strength (0 = average), 95% product bootstrap")
    return save(fig, out)


def cost_per_cell(results: dict, models: list[str], out: Path) -> Path | None:
    cells = results["gpu_cells"]
    if not cells:
        return None
    colors = [color_for(models).get(c["model"], INK) for c in cells]
    fig, ax = new_figure(7, 1.5 + 0.55 * len(cells))
    labels = [f"{c['model']} · {c['gpu']}" for c in cells]
    steady = [c["usd_per_1k_steady"] for c in cells]
    rest = [max(0.0, c["usd_per_1k_all_in"] - c["usd_per_1k_steady"]) for c in cells]
    rows = range(len(cells))
    # Solid: time spent generating. Hatched, same hue: startup, weight loading, and idle time.
    ax.barh(rows, steady, height=0.6, color=colors, edgecolor=SURFACE, linewidth=1)
    ax.barh(rows, rest, left=steady, height=0.6, color=SURFACE, edgecolor=colors, hatch="///", linewidth=1)
    for i, c in enumerate(cells):
        # "\$" keeps matplotlib from reading a pair of dollar signs as math.
        ax.annotate(f"\\${c['usd_per_1k_all_in']:.2f} all-in, \\${c['usd_per_1k_steady']:.2f} generating",
                    (c["usd_per_1k_all_in"], i), xytext=(6, 0), textcoords="offset points", va="center",
                    color=INK, fontsize=9)  # fmt: skip
    ax.set_yticks(list(rows), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, max(c["usd_per_1k_all_in"] for c in cells) * 1.95)
    legend = [
        plt.Rectangle((0, 0), 1, 1, color=INK_SECONDARY, label="generating"),
        plt.Rectangle((0, 0), 1, 1, facecolor=SURFACE, edgecolor=INK_SECONDARY, hatch="///", label="startup and idle"),
    ]
    ax.legend(handles=legend, loc="lower right", frameon=False, labelcolor=INK_SECONDARY, fontsize=9)
    style(ax, "Cost per 1,000 ads (actual bill)", "USD per 1,000 ads")
    ax.grid(axis="y", visible=False)
    return save(fig, out)


def judge_vs_human(matrix: dict[str, dict[str, int]], out: Path) -> Path | None:
    """3x3 counts: rows are the human verdict, columns the judge's."""
    if not matrix:
        return None
    order = ["a", "tie", "b"]
    counts = [[matrix.get(h, {}).get(j, 0) for j in order] for h in order]
    top = max(max(r) for r in counts) or 1
    fig, ax = new_figure(4.6, 4)
    for i, row in enumerate(counts):
        for k, n in enumerate(row):
            shade = BLUES[min(len(BLUES) - 1, round(n / top * (len(BLUES) - 1)))]
            ax.add_patch(plt.Rectangle((k - 0.48, i - 0.48), 0.96, 0.96, color=shade))
            ax.text(k, i, str(n), ha="center", va="center", color=INK if n / top < 0.6 else SURFACE, fontsize=11)
    names = ["first ad", "tie", "second ad"]
    ax.set_xticks(range(3), names)
    ax.set_yticks(range(3), names)
    ax.set_xlim(-0.5, 2.5)
    ax.set_ylim(2.5, -0.5)
    style(ax, "Judge vs human on the eval pairs", "Judge verdict", "Human verdict")
    ax.grid(False)
    return save(fig, out)


def rule_rates(results: dict, models: list[str], out: Path) -> Path | None:
    """Share of each model's eval ads within the headline and description limits."""
    rates = {r["model"]: r for r in results.get("rates", [])}
    if not rates:
        return None
    colors = color_for(models)
    checks = [("headline_ok", "Headline <= 30 chars"), ("description_ok", "Description <= 90 chars")]
    fig, ax = new_figure(7, 3.2)
    width = 0.36
    for i, model in enumerate(m for m in models if m in rates):
        xs = [k + (i - 0.5) * width for k in range(len(checks))]
        values = [rates[model][key] for key, _ in checks]
        ax.bar(xs, values, width=width - 0.04, color=colors[model], label=model)
        for x, v in zip(xs, values, strict=True):
            ax.annotate(
                f"{v:.0%}", (x, v), xytext=(0, 4), textcoords="offset points", ha="center", color=INK, fontsize=9
            )
    ax.set_xticks(range(len(checks)), [name for _, name in checks])
    ax.set_ylim(0, 1.3)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.legend(frameon=False, labelcolor=INK_SECONDARY, loc="upper right", ncol=2)
    style(ax, "Length compliance on the eval set (all 4 GPU cells)", "", "Share of ads")
    ax.grid(axis="x", visible=False)
    return save(fig, out)
