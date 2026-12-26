"""Draw the README and report diagrams as PNG, in English and Traditional Chinese.

  agent_vs_pipeline  step-by-step agent vs. evidence prepared by code (schematic, no measurements)
  system1_vs_system2 what each system does, and how they hand over (design, no measurements)
  task_routing       which technology suits which kind of task
  architecture       how the skill splits the work
  confidence_gate    evidence extraction with a confidence gate

Usage: .venv/bin/python scripts/draw_diagrams.py   (writes docs/figures/diagram_*.png)
The zh-TW versions need a CJK font (Noto Sans CJK TC); without one they are skipped.
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.font_manager as fm  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Patch, Polygon, Rectangle  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "figures"
TEXT, TEXT2 = "#191919", "#666666"
STYLE = {  # fill, stroke
    "llm": ("#fdf0e6", "#c46f2a"),      # System 2
    "code": ("#eef7ee", "#4a8f4a"),     # deterministic code
    "s1": ("#e8f1fb", "#3b78c4"),       # System 1 models
    "plain": ("#f5f5f5", "#9c9c9c"),    # inputs, outputs, external services
}
CJK_FONT = "Noto Sans CJK TC"

LABELS = {
    "en": {
        "question": "“Why did CI fail\non PR #42?”",
        "host": "Claude Code\nSystem 2 · Haiku 5.5",
        "answer": "category · rerun or fix\n· culprit file",
        "pipeline": "ci-triage pipeline (local Python)",
        "gh": "① gh, read-only\nchecks · job logs · diff",
        "regex": "② Regex parsers\npytest · ruff · mypy · docker …",
        "evidence": "Compact JSON evidence\n(log tail if unparsed)",
        "s1box": "System 1 on Workers AI · Skill-S1 only",
        "clairic": "③ Clairic-Flash\nonly when no regex matches\n→ fields with confidence ≥ 0.8",
        "clef": "④ Clef-Flash\ncategory + rerun/fix\n→ decision + probabilities",
        "github": "GitHub Actions",
        "runs": "runs once",
        "reads": "reads",
        "legend": ["Large model (System 2)", "Deterministic code", "Small model (System 1)"],
        "title_arch": "How the ci-triage skill splits the work",
        "log": "Failed job log",
        "matched": "Regex\nmatched?",
        "s1on": "System 1\non?",
        "f_regex": "failure\nextractor = regex",
        "f_clairic": "failure\nextractor = clairic",
        "clairic2": "Clairic-Flash\ntyped fields",
        "conf": "confidence\n≥ 0.8?",
        "unresolved": "unresolved\nlast lines + log_ref",
        "collected": "Collected failures",
        "clef2": "Clef-Flash\ncategory + rerun/fix\nwith probabilities",
        "json": "JSON evidence\n→ Claude Code",
        "yes": "yes", "no": "no",
        "title_gate": "Evidence extraction with a confidence gate",
        "title_loop": "Typical agent: every step is a model turn, and the context keeps growing",
        "turns": ["Large model\nlist the checks", "Large model\ndownload the log",
                  "Large model\nread the diff", "Large model\nreason and answer"],
        "ctx_blocks": ["request", "checks", "raw log", "diff"],
        "ctx_label": "Context re-read on each turn",
        "title_pipe": "This project: code prepares the evidence, then the large model reasons",
        "prep": "Deterministic code\nfetch and parse logs",
        "prep_s1": "Clef / Clairic\n(optional)",
        "prep_json": "Compact JSON\nevidence",
        "reason": "Large model\nreason on evidence",
        "triage": "Triage answer",
        "ctx_small": ["request", "JSON evidence", "log excerpt,\nif needed"],
        "ctx_label2": "Smaller starting\ncontext; may still\ntake several turns",
        "schematic": "Schematic only: the number of steps and the block sizes are not measurements.",
        "title_route": "Choose the technology by the nature of the task",
        "route_head": ["Nature of the task", "Suitable technology", "In CI triage"],
        "route": [
            ("Fixed format, rule,\nor workflow", "Deterministic code\nregex · scripts",
             "PR number, log download,\nknown error formats"),
            ("Pick from a\nknown set of options", "Clef\nsmall decision model",
             "suggest a failure category,\nrerun or fix"),
            ("Read typed fields\nfrom varied text", "Clairic\nsmall extraction model",
             "error fields when\nno regex matches"),
            ("Open-ended,\nmulti-step reasoning", "Large LLM\ngenerative model",
             "root cause, and how it\nrelates to the PR's changes"),
        ],
        "title_systems": "System 1 and System 2: different jobs, one relay",
        "systems": ["System 1 · think fast\nsmall specialized models", "System 2 · think slow\nlarge language model"],
        "sys_rows": [
            ("Tasks", "Bounded: pick from options,\nextract typed fields", "Open-ended:\nmulti-step reasoning"),
            ("Output", "Typed values, or a\nprobability per option", "Free-form text:\nexplanations and answers"),
            ("Models", "Clef (decisions)\nClairic (extraction)", "Claude, GPT, Gemini\n(here: Claude Haiku 5.5)"),
            ("In CI\ntriage", "Error fields when no regex\nmatches; suggest category, action",
             "Weigh the evidence, find the\nroot cause, make the final call"),
        ],
        "title_relay": "How they hand over in this project",
        "relay": ["System 1 (optional)\nClef / Clairic", "Deterministic code\nnot a model,\nbelongs to neither",
                  "System 2\nreason and answer"],
        "relay_log": "log and\ndiff parts", "relay_advice": "fields,\nadvice", "relay_json": "JSON\nevidence",
    },
    "zh": {
        "question": "「PR #42 的 CI\n為什麼失敗？」",
        "host": "Claude Code\nSystem 2 · Haiku 5.5",
        "answer": "類別、重跑或修、\n出錯檔案",
        "pipeline": "ci-triage pipeline（本機 Python）",
        "gh": "① gh（唯讀）\nchecks、job Log、diff",
        "regex": "② Regex parsers\npytest、ruff、mypy、docker…",
        "evidence": "精簡 JSON 證據\n（未解析時才附 Log 尾段）",
        "s1box": "System 1（Workers AI，僅 Skill-S1）",
        "clairic": "③ Clairic-Flash\n僅在 Regex 未命中時\n→ 信心 ≥ 0.8 的欄位",
        "clef": "④ Clef-Flash\n類別 + 重跑或修\n→ 決策 + 機率",
        "github": "GitHub Actions",
        "runs": "執行一次",
        "reads": "讀取",
        "legend": ["大型模型（System 2）", "確定性程式", "小型模型（System 1）"],
        "title_arch": "ci-triage Skill 如何分工",
        "log": "失敗 job 的 Log",
        "matched": "Regex\n命中？",
        "s1on": "System 1\n開啟？",
        "f_regex": "failure\nextractor = regex",
        "f_clairic": "failure\nextractor = clairic",
        "clairic2": "Clairic-Flash\n型別欄位",
        "conf": "信心\n≥ 0.8？",
        "unresolved": "unresolved\n最後幾行 + log_ref",
        "collected": "彙整 failures",
        "clef2": "Clef-Flash\n類別 + 重跑或修\n（附機率）",
        "json": "JSON 證據\n→ Claude Code",
        "yes": "是", "no": "否",
        "title_gate": "證據擷取與信心門檻",
        "title_loop": "傳統 Agent：每一步都是一輪模型呼叫，Context 逐輪變長",
        "turns": ["大型模型\n列出 checks", "大型模型\n下載 Log", "大型模型\n讀取 diff", "大型模型\n推理並作答"],
        "ctx_blocks": ["請求", "checks", "原始 Log", "diff"],
        "ctx_label": "每輪重讀的 Context",
        "title_pipe": "本專案：先由程式整理證據，再由大型模型推理",
        "prep": "確定性程式\n抓取並解析 Log",
        "prep_s1": "Clef / Clairic\n（可選）",
        "prep_json": "精簡 JSON\n證據",
        "reason": "大型模型\n根據證據推理",
        "triage": "分析結果",
        "ctx_small": ["請求", "JSON 證據", "必要時補讀\nLog 片段"],
        "ctx_label2": "起始 Context 較小，\n仍可能需要多輪",
        "schematic": "示意圖：步驟數與區塊大小都不是量測結果。",
        "title_route": "依任務性質選擇技術",
        "route_head": ["任務性質", "適合的技術", "在 CI 失敗分析中"],
        "route": [
            ("格式、規則\n或流程固定", "確定性程式\nRegex、腳本", "PR 編號、下載 Log、\n已知的錯誤格式"),
            ("從已知選項中\n選擇", "Clef\n小型決策模型", "建議失敗類別、\n重跑或修正"),
            ("從多變的文字中\n擷取型別欄位", "Clairic\n小型擷取模型", "Regex 未命中時的\n錯誤欄位"),
            ("開放式、\n多步推理", "大型 LLM\n生成式模型", "根因，以及和\nPR 變更的關係"),
        ],
        "title_systems": "System 1 與 System 2：分工不同，前後接力",
        "systems": ["System 1 · 快想\n小型專用模型", "System 2 · 慢想\n大型語言模型"],
        "sys_rows": [
            ("處理的任務", "範圍明確：從選項中選擇、\n擷取型別欄位", "開放式：\n多步推理"),
            ("輸出", "型別欄位的值，\n或各選項的機率", "自由文字：\n解釋與答案"),
            ("代表模型", "Clef（決策）\nClairic（擷取）", "Claude、GPT、Gemini\n（本專案：Claude Haiku 5.5）"),
            ("在 CI\n失敗分析中", "Regex 未命中時擷取錯誤欄位；\n建議類別與動作", "綜合證據、推理根因，\n做最後判斷"),
        ],
        "title_relay": "在本專案中如何接力",
        "relay": ["System 1（可選）\nClef / Clairic", "確定性程式\n不是模型，不屬於兩者", "System 2\n推理並作答"],
        "relay_log": "Log 與\ndiff 片段", "relay_advice": "欄位、\n建議", "relay_json": "JSON\n證據",
    },
}


def _box(ax, x, y, w, h, text, style, size=9.5, bold=False):
    fill, stroke = STYLE[style]
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc=fill, ec=stroke, lw=1.4, zorder=2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=size, color=TEXT,
            weight="bold" if bold else "normal", zorder=3, linespacing=1.35)
    return {"l": (x, y + h / 2), "r": (x + w, y + h / 2), "t": (x + w / 2, y + h), "b": (x + w / 2, y)}


def _diamond(ax, cx, cy, w, h, text, style="code"):
    fill, stroke = STYLE[style]
    ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)],
                         closed=True, fc=fill, ec=stroke, lw=1.4, zorder=2))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=9, color=TEXT, zorder=3, linespacing=1.25)
    return {"l": (cx - w / 2, cy), "r": (cx + w / 2, cy), "t": (cx, cy + h / 2), "b": (cx, cy - h / 2)}


def _route(ax, points, dashed=False, label=None, at=0, offset=(0.08, 0.08), color=TEXT2):
    """Polyline through points with an arrowhead on the last segment; label next to segment `at`."""
    ls = (0, (4, 3)) if dashed else "-"
    xs, ys = zip(*points)
    ax.plot(xs[:-1], ys[:-1], color=color, lw=1.3, ls=ls, zorder=1)
    ax.annotate("", xy=points[-1], xytext=points[-2], zorder=1,
                arrowprops={"arrowstyle": "-|>", "color": color, "lw": 1.3, "ls": ls, "shrinkA": 0, "shrinkB": 0})
    if label:
        (x1, y1), (x2, y2) = points[at], points[at + 1]
        ax.text((x1 + x2) / 2 + offset[0], (y1 + y2) / 2 + offset[1], label, fontsize=8.5, color=TEXT2,
                ha="left", va="bottom", zorder=3, linespacing=1.2)


def _canvas(w, h, xlim, ylim):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    ax.axis("off")
    return fig, ax


def architecture(t: dict, path: Path) -> None:
    fig, ax = _canvas(12, 5.6, (0, 12), (-0.6, 5.4))
    q = _box(ax, 0.2, 3.9, 2.2, 0.95, t["question"], "plain")
    h = _box(ax, 0.2, 2.0, 2.2, 1.1, t["host"], "llm", bold=True)
    a = _box(ax, 0.2, 0.05, 2.2, 0.95, t["answer"], "plain")

    ax.add_patch(FancyBboxPatch((3.1, 0.0), 6.5, 4.95, boxstyle="round,pad=0.02,rounding_size=0.15",
                                fc="none", ec="#bdbdbd", lw=1.2, zorder=0))
    ax.text(3.25, 4.75, t["pipeline"], fontsize=9.5, color=TEXT2, va="center", weight="bold")
    g = _box(ax, 3.4, 3.5, 2.6, 0.95, t["gh"], "code")
    r = _box(ax, 3.4, 2.05, 2.6, 0.95, t["regex"], "code")
    ev = _box(ax, 3.4, 0.3, 2.6, 0.95, t["evidence"], "code", bold=True)

    ax.add_patch(FancyBboxPatch((6.5, 0.15), 2.95, 3.25, boxstyle="round,pad=0.02,rounding_size=0.12",
                                fc="none", ec=STYLE["s1"][1], lw=1.1, ls=(0, (4, 3)), zorder=0))
    ax.text(6.62, 3.22, t["s1box"], fontsize=8.3, color=STYLE["s1"][1], va="center")
    ca = _box(ax, 6.65, 1.8, 2.65, 1.2, t["clairic"], "s1", size=8.6)
    ce = _box(ax, 6.65, 0.3, 2.65, 1.2, t["clef"], "s1", size=8.6)
    gh = _box(ax, 9.95, 3.5, 1.9, 0.95, t["github"], "plain")

    _route(ax, [q["b"], h["t"]])
    _route(ax, [h["r"], (2.75, h["r"][1]), (2.75, g["l"][1]), g["l"]])
    ax.text(2.66, 3.2, t["runs"], fontsize=8.5, color=TEXT2, rotation=90, ha="right", va="center")
    _route(ax, [g["r"], gh["l"]], label=t["reads"], offset=(-0.35, 0.05))
    _route(ax, [g["b"], r["t"]])
    _route(ax, [r["b"], ev["t"]])
    _route(ax, [r["r"], (ca["l"][0], r["r"][1])], dashed=True)
    _route(ax, [(ca["l"][0], 2.0), (ev["r"][0], 1.05)], dashed=True)
    _route(ax, [(ce["l"][0], 0.7), (ev["r"][0], 0.7)], dashed=True)
    _route(ax, [ev["l"], (2.75, ev["l"][1]), (2.75, h["b"][1] + 0.3), (h["r"][0], h["b"][1] + 0.3)])
    _route(ax, [h["b"], a["t"]])

    handles = [Patch(fc=STYLE[k][0], ec=STYLE[k][1], label=lab) for k, lab in zip(["llm", "code", "s1"], t["legend"])]
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.1), ncol=3, frameon=False, fontsize=9)
    ax.set_title(t["title_arch"], loc="left", fontsize=11, color=TEXT, weight="bold")
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def gate(t: dict, path: Path) -> None:
    fig, ax = _canvas(9, 9.2, (0, 10), (-0.4, 9.8))
    log = _box(ax, 3.0, 8.9, 2.4, 0.7, t["log"], "plain")
    rm = _diamond(ax, 4.2, 7.6, 2.0, 1.25, t["matched"])
    f1 = _box(ax, 0.2, 5.75, 2.3, 0.85, t["f_regex"], "code")
    m = _diamond(ax, 6.0, 6.2, 1.9, 1.2, t["s1on"])
    cl = _box(ax, 4.85, 4.35, 2.3, 0.85, t["clairic2"], "s1")
    gt = _diamond(ax, 6.0, 3.1, 1.9, 1.2, t["conf"], "s1")
    f2 = _box(ax, 2.2, 2.68, 2.3, 0.85, t["f_clairic"], "s1")
    un = _box(ax, 7.55, 2.68, 2.35, 0.85, t["unresolved"], "plain")
    col = _box(ax, 3.0, 1.45, 2.4, 0.7, t["collected"], "code")
    q = _diamond(ax, 4.2, 0.35, 1.9, 1.2, t["s1on"])
    cf = _box(ax, 6.0, -0.3, 2.6, 1.3, t["clef2"], "s1")
    ev = _box(ax, 0.2, -0.05, 2.6, 0.8, t["json"], "code", bold=True)

    _route(ax, [log["b"], rm["t"]])
    _route(ax, [rm["l"], (f1["t"][0], rm["l"][1]), f1["t"]], label=t["yes"], at=0, offset=(-0.2, 0.05))
    _route(ax, [rm["r"], (m["t"][0], rm["r"][1]), m["t"]], label=t["no"], at=0, offset=(-0.15, 0.05))
    _route(ax, [m["b"], cl["t"]], label=t["yes"], offset=(0.08, -0.1))
    _route(ax, [m["r"], (un["t"][0], m["r"][1]), un["t"]], label=t["no"], at=0, offset=(-0.15, 0.05))
    _route(ax, [cl["b"], gt["t"]])
    _route(ax, [gt["l"], f2["r"]], label=t["yes"], offset=(-0.2, 0.05))
    _route(ax, [gt["r"], un["l"]], label=t["no"], offset=(-0.15, 0.05))
    _route(ax, [f1["b"], (f1["b"][0], col["l"][1]), col["l"]])
    _route(ax, [f2["b"], (f2["b"][0], col["t"][1])])
    _route(ax, [un["b"], (un["b"][0], col["r"][1]), col["r"]])
    _route(ax, [col["b"], q["t"]])
    _route(ax, [q["r"], cf["l"]], label=t["yes"], offset=(-0.2, 0.05))
    _route(ax, [q["l"], ev["r"]], label=t["no"], offset=(-0.15, 0.05))
    _route(ax, [cf["b"], (cf["b"][0], -0.38), (ev["b"][0], -0.38), ev["b"]])
    ax.set_title(t["title_gate"], loc="left", fontsize=11, color=TEXT, weight="bold")
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def _context_stack(ax, x, y, w, blocks, dashed_last=False):
    """Stack (label, height) blocks upwards from y: the context the model reads on one turn."""
    for i, (label, h) in enumerate(blocks):
        ls = (0, (4, 3)) if dashed_last and i == len(blocks) - 1 else "-"
        ax.add_patch(Rectangle((x, y), w, h, fc=STYLE["plain"][0], ec=STYLE["plain"][1], lw=1.1, ls=ls, zorder=2))
        ax.text(x + w / 2, y + h / 2, label, ha="center", va="center", fontsize=9.5, color=TEXT, zorder=3,
                linespacing=1.15)
        y += h


def agent_vs_pipeline(t: dict, path: Path) -> None:
    fig, ax = _canvas(9.6, 7.0, (0, 9.6), (-0.3, 6.7))
    xs, w = [0.1, 2.5, 4.9, 7.3], 2.0

    ax.text(0.1, 6.5, t["title_loop"], fontsize=11.5, color=TEXT, weight="bold", va="center")
    turns = [_box(ax, x, 5.4, w, 0.75, label, "llm", size=10.5) for x, label in zip(xs, t["turns"])]
    for a, b in zip(turns, turns[1:]):
        _route(ax, [a["r"], b["l"]])
    blocks = list(zip(t["ctx_blocks"], [0.28, 0.28, 0.65, 0.28]))
    for i, x in enumerate(xs):
        _context_stack(ax, x, 3.7, w, blocks[:i + 1])
    ax.text(0.1, 3.47, t["ctx_label"], fontsize=10, color=TEXT2, va="center")

    ax.plot([0.1, 9.3], [3.2, 3.2], color="#d9d9d9", lw=1.1)
    ax.text(0.1, 2.85, t["title_pipe"], fontsize=11.5, color=TEXT, weight="bold", va="center")
    prep = _box(ax, xs[0], 1.75, w, 0.75, t["prep"], "code", size=10.5)
    s1 = _box(ax, xs[0], 0.5, w, 0.75, t["prep_s1"], "s1", size=10.5)
    evidence = _box(ax, xs[1], 1.75, w, 0.75, t["prep_json"], "code", size=10.5, bold=True)
    reason = _box(ax, xs[2], 1.75, w, 0.75, t["reason"], "llm", size=10.5)
    answer = _box(ax, xs[3], 1.75, w, 0.75, t["triage"], "plain", size=10.5)
    for a, b in [(prep, evidence), (evidence, reason), (reason, answer)]:
        _route(ax, [a["r"], b["l"]])
    _route(ax, [s1["r"], (evidence["b"][0], s1["r"][1]), evidence["b"]], dashed=True)
    _context_stack(ax, xs[2], 0.5, w, list(zip(t["ctx_small"], [0.28, 0.28, 0.45])), dashed_last=True)
    ax.text(xs[3], 1.0, t["ctx_label2"], fontsize=10, color=TEXT2, va="center", linespacing=1.35)

    ax.text(0.1, 0.1, t["schematic"], fontsize=9.5, color=TEXT2, va="center")
    handles = [Patch(fc=STYLE[k][0], ec=STYLE[k][1], label=lab) for k, lab in zip(["llm", "code", "s1"], t["legend"])]
    ax.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, -0.04), ncol=3, frameon=False, fontsize=10)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def system1_vs_system2(t: dict, path: Path) -> None:
    fig, ax = _canvas(9.6, 7.0, (0, 9.6), (0, 7.0))
    ax.text(0.1, 6.8, t["title_systems"], fontsize=11.5, color=TEXT, weight="bold", va="center")
    xs, w, row_h = [1.5, 5.55], 3.85, 0.78
    top = 5.55
    for x, style, head, col in zip(xs, ["s1", "llm"], t["systems"], [1, 2]):
        stroke = STYLE[style][1]
        ax.add_patch(FancyBboxPatch((x, top - 4 * row_h), w, 4 * row_h + 0.9,
                                    boxstyle="round,pad=0.02,rounding_size=0.12", fc="white", ec=stroke, lw=1.4,
                                    zorder=0))
        _box(ax, x, top + 0.1, w, 0.8, head, style, size=11, bold=True)
        for i, row in enumerate(t["sys_rows"]):
            y = top - (i + 0.5) * row_h
            ax.text(x + w / 2, y, row[col], fontsize=10.5, color=TEXT, ha="center", va="center", linespacing=1.35)
            if i:
                ax.plot([x + 0.15, x + w - 0.15], [top - i * row_h] * 2, color="#d9d9d9", lw=1.0, zorder=1)
    for i, row in enumerate(t["sys_rows"]):
        ax.text(0.1, top - (i + 0.5) * row_h, row[0], fontsize=10.5, color=TEXT2, weight="bold", va="center",
                linespacing=1.35)

    ax.text(0.1, 1.85, t["title_relay"], fontsize=11.5, color=TEXT, weight="bold", va="center")
    s1 = _box(ax, 0.1, 0.35, 2.3, 0.95, t["relay"][0], "s1", size=10.5)
    code = _box(ax, 3.4, 0.35, 2.7, 0.95, t["relay"][1], "code", size=10.5)
    s2 = _box(ax, 7.1, 0.35, 2.3, 0.95, t["relay"][2], "llm", size=10.5)
    _route(ax, [(code["l"][0], 1.05), (s1["r"][0], 1.05)], dashed=True)
    _route(ax, [(s1["r"][0], 0.6), (code["l"][0], 0.6)], dashed=True)
    _route(ax, [code["r"], s2["l"]])
    for x, y, key, va in [(2.9, 1.12, "relay_log", "bottom"), (2.9, 0.52, "relay_advice", "top"),
                          (6.6, 0.9, "relay_json", "bottom")]:
        ax.text(x, y, t[key], fontsize=9.5, color=TEXT2, ha="center", va=va, linespacing=1.2)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def task_routing(t: dict, path: Path) -> None:
    fig, ax = _canvas(9.6, 5.2, (0, 9.6), (0, 5.2))
    xs, w, h = [0.1, 3.5, 6.75], 2.65, 0.8
    ax.text(0.1, 5.0, t["title_route"], fontsize=11.5, color=TEXT, weight="bold", va="center")
    for x, head in zip(xs, t["route_head"]):
        ax.text(x + w / 2, 4.5, head, fontsize=10.5, color=TEXT2, weight="bold", ha="center", va="center")
    for i, (style, (task, tech, example)) in enumerate(zip(["code", "s1", "s1", "llm"], t["route"])):
        y = 3.4 - i * 1.08
        left = _box(ax, xs[0], y, w, h, task, "plain", size=10.5)
        mid = _box(ax, xs[1], y, w, h, tech, style, size=10.5, bold=True)
        ax.text(xs[2] + w / 2, y + h / 2, example, fontsize=10.5, color=TEXT, ha="center", va="center",
                linespacing=1.35)
        _route(ax, [left["r"], mid["l"]])
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    has_cjk = any(f.name == CJK_FONT for f in fm.fontManager.ttflist)
    for lang, suffix in [("en", ""), ("zh", ".zh-TW")]:
        if lang == "zh" and not has_cjk:
            print(f"skipped zh-TW diagrams: font {CJK_FONT!r} not installed", file=sys.stderr)
            continue
        plt.rcParams["font.family"] = [CJK_FONT, "DejaVu Sans"] if lang == "zh" else ["DejaVu Sans"]
        agent_vs_pipeline(LABELS[lang], OUT / f"diagram_agent_vs_pipeline{suffix}.png")
        system1_vs_system2(LABELS[lang], OUT / f"diagram_system1_vs_system2{suffix}.png")
        task_routing(LABELS[lang], OUT / f"diagram_task_routing{suffix}.png")
        architecture(LABELS[lang], OUT / f"diagram_architecture{suffix}.png")
        gate(LABELS[lang], OUT / f"diagram_confidence_gate{suffix}.png")
    print(sorted(p.name for p in OUT.glob("diagram_*.png")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
