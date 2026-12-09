"""Draw the report figures from the scored benchmark runs.

Usage: python3 benchmark/figures.py   (reads results/, writes docs/figures/*.png)
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score import evidence_from_stream  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT = ROOT / "docs" / "figures"
GROUPS = ["baseline", "skill-regex", "skill-s1"]
LABEL = {"baseline": "Baseline", "skill-regex": "Skill-Regex", "skill-s1": "Skill-S1"}
# First three slots of the validated categorical palette (they pass all-pairs CVD checks).
COLOR = {"baseline": "#257de0", "skill-regex": "#f47230", "skill-s1": "#00b894"}
TEXT, TEXT2, GRID, NEUTRAL = "#191919", "#666666", "#e6e6e6", "#9c9c9c"
WRONG = "#ec4647"  # Figure 4 only; paired with an X marker and a legend, so never color alone
TRUST = 0.9

plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2, "xtick.color": TEXT2,
    "ytick.color": TEXT, "axes.titlesize": 10, "axes.titlecolor": TEXT, "axes.titleweight": "bold",
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "savefig.dpi": 200, "savefig.bbox": "tight", "figure.facecolor": "white",
})


def load_rows() -> list[dict]:
    with (RESULTS / "summary.csv").open() as f:
        return list(csv.DictReader(f))


def truth() -> dict:
    return json.loads((ROOT / "benchmark" / "ground_truth.json").read_text())


def median(rows: list[dict], group: str, case: str, key: str) -> float:
    return statistics.median(float(r[key]) for r in rows if r["group"] == group and r["case"] == case)


def clef_decisions() -> list[dict]:
    labels, out = truth(), []
    for path in sorted((RESULTS / "raw" / "skill-s1").glob("*/*.jsonl")):
        case = path.parent.name
        for ev in evidence_from_stream(path):
            d = ev.get("decision")
            if not d:
                continue
            out.append({"case": case, "field": "category", "p": d["p_category"],
                        "ok": d["category"] in labels[case]["category"]})
            out.append({"case": case, "field": "action", "p": d["p_action"],
                        "ok": d["action"] == labels[case]["action"]})
    return out


def _title(fig, text: str, y: float) -> None:
    fig.suptitle(text, x=0.01, ha="left", y=y, fontsize=10, color=TEXT)


def _accuracy(rows: list[dict], group: str) -> tuple[int, int]:
    """Correct answers over all scored fields (category, action, and file where one exists)."""
    scored = [r[k] for r in rows if r["group"] == group for k in ("category_ok", "action_ok", "file_ok")
              if r[k] in ("True", "False")]
    return sum(v == "True" for v in scored), len(scored)


def fig_summary() -> None:
    rows = load_rows()
    med = {g: {k: statistics.median(float(r[k]) for r in rows if r["group"] == g) for k in ("total_input", "cost_usd")}
           for g in GROUPS}
    panels = [
        ("total_input", "Claude input tokens", "median per run", lambda v: f"{v / 1000:.0f}k"),
        ("cost_usd", "Claude cost", "median per run", lambda v: f"${v:.4f}"),
        ("accuracy", "Answers correct", "category + action + file", None),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.4))
    xs = range(len(GROUPS))
    for ax, (key, title, sub, fmt) in zip(axes, panels):
        for x, g in zip(xs, GROUPS):
            if key == "accuracy":
                ok, n = _accuracy(rows, g)
                value, label = 100 * ok / n, f"{100 * ok / n:.0f}%\n({ok}/{n})"
            else:
                value = med[g][key]
                change = value / med["baseline"][key] - 1
                label = fmt(value) + ("" if g == "baseline" else f"\n({change:+.0%})".replace("-", "−"))
            ax.bar(x, value, 0.62, color=COLOR[g], edgecolor="white", lw=2)
            ax.annotate(label, (x, value), xytext=(0, 3), textcoords="offset points", ha="center", va="bottom",
                        fontsize=8.5, color=TEXT, linespacing=1.15)
        top = 100 if key == "accuracy" else max(med[g][key] for g in GROUPS)
        ax.set_ylim(0, top * 1.32)
        ax.set_xticks(list(xs), [LABEL[g] for g in GROUPS], fontsize=8.5)
        ax.tick_params(axis="x", colors=TEXT)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.set_title(f"{title}\n", loc="left")
        ax.text(0, 1.02, sub, transform=ax.transAxes, fontsize=8.5, color=TEXT2, va="bottom")
    _title(fig, "Figure 1. Tokens and cost fell; overall accuracy was similar (39 runs per group, 13 cases)", 1.08)
    fig.savefig(OUT / "fig1_summary.png")
    plt.close(fig)


def fig_per_case() -> None:
    rows, names = load_rows(), list(truth())
    fig, (ax_t, ax_n) = plt.subplots(1, 2, figsize=(9, 5.2), sharey=True, gridspec_kw={"width_ratios": [3, 2]})
    ys = range(len(names))[::-1]
    offset = {"baseline": 0.2, "skill-regex": 0.0, "skill-s1": -0.2}  # equal values stay visible
    for ax, key, scale in [(ax_t, "total_input", 1000), (ax_n, "turns", 1)]:
        for y, case in zip(ys, names):
            vals = [median(rows, g, case, key) / scale for g in GROUPS]
            ax.plot([min(vals), max(vals)], [y, y], color=GRID, lw=2, zorder=1)
            for g, v in zip(GROUPS, vals):
                ax.plot(v, y + offset[g], "o", ms=6.5, mfc=COLOR[g], mec="white", mew=1.2, zorder=2)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
    ax_t.set_xscale("log")
    ax_t.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax_t.set_xticks([50, 100, 200, 400, 800], ["50k", "100k", "200k", "400k", "800k"])
    ax_t.set_xlim(45, 900)
    ax_t.set_xlabel("Claude input tokens per run (log scale)")
    ax_n.set_xlabel("LLM turns per run")
    ax_t.set_yticks(list(ys), names)
    ax_t.set_title("Input tokens", loc="left")
    ax_n.set_title("Turns", loc="left")
    handles = [plt.Line2D([], [], marker="o", ls="", ms=7, mfc=COLOR[g], mec="white", label=LABEL[g]) for g in GROUPS]
    ax_t.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=3, fontsize=9)
    _title(fig, "Figure 2. Per-case medians (3 runs per group)", 1.06)
    fig.savefig(OUT / "fig2_per_case.png")
    plt.close(fig)


def fig_ratio() -> None:
    rows, names = load_rows(), list(truth())
    groups = ["skill-regex", "skill-s1"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 2.6), sharey=True)
    for ax, key, title in [(axes[0], "total_input", "Input tokens"), (axes[1], "cost_usd", "Claude cost")]:
        for y, g in enumerate(groups):
            ratios = [median(rows, g, c, key) / median(rows, "baseline", c, key) for c in names]
            jitter = [((i % 5) - 2) * 0.06 for i in range(len(ratios))]
            ax.scatter(ratios, [y + j for j in jitter], s=30, color=COLOR[g], edgecolor="white", lw=1, zorder=2)
            m = statistics.median(ratios)
            ax.plot([m, m], [y - 0.28, y + 0.28], color=TEXT, lw=2, zorder=3)
            ax.annotate(f"median {m:.2f}", (m, y - 0.3), fontsize=7.5, color=TEXT, ha="center", va="bottom")
        ax.axvline(1.0, color=NEUTRAL, lw=1, ls="--", zorder=1)
        ax.annotate("= Baseline", (1.0, -0.75), fontsize=8, color=TEXT2, ha="center")
        ax.set_xlim(0.2, 1.2)
        ax.set_ylim(-0.9, len(groups) - 0.4)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.set_title(title, loc="left")
    fig.supxlabel("Ratio to Baseline, per case (below 1 = cheaper than Baseline)", fontsize=9, color=TEXT2, y=-0.06)
    axes[0].set_yticks(range(len(groups)), [LABEL[g] for g in groups])
    axes[0].invert_yaxis()
    _title(fig, "Figure 3. Each dot is one case: the group's median divided by Baseline's median", 1.05)
    fig.savefig(OUT / "fig3_ratio_to_baseline.png")
    plt.close(fig)


def fig_accuracy() -> None:
    rows = load_rows()
    metrics = [("category_ok", "Category"), ("action_ok", "Rerun or fix"), ("file_ok", "Culprit file")]
    fig, ax = plt.subplots(figsize=(7, 3.2))
    width = 0.26
    for i, (key, _) in enumerate(metrics):
        for j, g in enumerate(GROUPS):
            scored = [r[key] for r in rows if r["group"] == g and r[key] in ("True", "False")]
            ok, n = sum(v == "True" for v in scored), len(scored)
            x = i + (j - 1) * (width + 0.02)
            ax.bar(x, 100 * ok / n, width, color=COLOR[g], edgecolor="white", lw=2)
            ax.annotate(f"{ok}/{n}", (x, 100 * ok / n + 1.5), ha="center", fontsize=7.5, color=TEXT)
    ax.set_xticks(range(len(metrics)), [m[1] for m in metrics])
    ax.set_ylim(0, 112)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Runs correct (%)")
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    handles = [plt.Line2D([], [], marker="s", ls="", ms=8, mfc=COLOR[g], mec="white", label=LABEL[g]) for g in GROUPS]
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3)
    _title(fig, "Figure 4. Answer accuracy against ground truth, by field", 1.08)
    fig.savefig(OUT / "fig4_accuracy.png")
    plt.close(fig)


def fig_clef() -> dict:
    decisions = clef_decisions()
    fig, ax = plt.subplots(figsize=(9, 2.6))
    stats = {}
    for y, field in enumerate(["category", "action"]):
        pts = [d for d in decisions if d["field"] == field]
        for i, d in enumerate(pts):
            jy = y + ((i % 7) - 3) * 0.05
            if d["ok"]:
                ax.plot(d["p"], jy, "o", ms=6, mfc=NEUTRAL, mec="white", mew=1)
            else:
                ax.plot(d["p"], jy, "X", ms=8, mfc=WRONG, mec=TEXT, mew=0.6)
        high = [d for d in pts if d["p"] >= TRUST]
        stats[field] = {"all": [sum(d["ok"] for d in pts), len(pts)],
                        "confident": [sum(d["ok"] for d in high), len(high)],
                        "confident_cases": len({d["case"] for d in high})}
    ax.axvline(TRUST, color=NEUTRAL, ls="--", lw=1)
    ax.annotate(f"p ≥ {TRUST}", (TRUST + 0.005, 1.45), fontsize=8, color=TEXT2)
    ax.set_yticks([0, 1], [f"{f.capitalize()}\n{stats[f]['confident'][0]}/{stats[f]['confident'][1]} correct at p ≥ {TRUST}\n"
                           f"({stats[f]['confident_cases']} distinct cases × 3 runs)" for f in ["category", "action"]])
    ax.set_ylim(-0.5, 1.6)
    ax.set_xlim(0.4, 1.0)
    ax.set_xlabel("Clef-Flash confidence for its chosen answer")
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    handles = [plt.Line2D([], [], marker="o", ls="", ms=6, mfc=NEUTRAL, mec="white", label="correct"),
               plt.Line2D([], [], marker="X", ls="", ms=8, mfc=WRONG, mec=TEXT, mew=0.6, label="wrong")]
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    _title(fig, f"Figure 5. Clef-Flash's own decisions in all {len(decisions) // 2} Skill-S1 runs", 1.08)
    fig.savefig(OUT / "fig5_clef_confidence.png")
    plt.close(fig)
    return stats


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    fig_summary()
    fig_per_case()
    fig_ratio()
    fig_accuracy()
    print(json.dumps(fig_clef()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
