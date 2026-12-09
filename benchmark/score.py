"""Score benchmark runs against ground truth and compute paired statistics.

Usage: python3 benchmark/score.py [--raw DIR] [--out DIR]
(defaults: reads results/raw, writes results/summary.csv and results/report.md)
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPARISONS = [("baseline", "skill-regex"), ("baseline", "skill-s1"), ("skill-regex", "skill-s1")]
METRICS = ["total_input", "turns"]


def parse_answer(text: str) -> dict | None:
    decoder = json.JSONDecoder()
    found = None
    for start, char in enumerate(text):
        if char != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "action" in obj:
            found = obj
    return found


def _norm(path: str) -> str:
    return path.strip().removeprefix("./").lstrip("/")


def _suffix_match(a: str, b: str) -> bool:
    short, long = sorted((_norm(a), _norm(b)), key=len)
    return bool(short) and (long == short or long.endswith("/" + short))


def score(answer: dict | None, truth: dict) -> dict:
    truth_file = truth.get("culprit_file")
    if answer is None:
        return {"category_ok": False, "action_ok": False, "file_ok": None if truth_file is None else False}
    answer_file = answer.get("culprit_file")
    accepted = [truth_file] if isinstance(truth_file, str) else truth_file
    return {
        "category_ok": answer.get("category") in truth["category"],
        "action_ok": answer.get("action") == truth["action"],
        "file_ok": None if truth_file is None
        else bool(answer_file) and any(_suffix_match(str(answer_file), f) for f in accepted),
    }


def sign_test(wins: int, losses: int) -> float:
    n = wins + losses
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(wins, losses) + 1))
    return min(1.0, 2 * tail / 2**n)


def _tool_result_texts(event: dict) -> list[str]:
    texts = []
    for block in event.get("message", {}).get("content", []):
        if isinstance(block, dict) and block.get("type") == "tool_result":
            content = block.get("content")
            if isinstance(content, str):
                texts.append(content)
            elif isinstance(content, list):
                texts += [c.get("text", "") for c in content if isinstance(c, dict)]
    return texts


def evidence_from_stream(path: Path) -> list[dict]:
    """Every pipeline evidence object the agent received during one run."""
    found = []
    for raw in Path(path).read_text().splitlines():
        if not raw.strip():
            continue
        event = json.loads(raw)
        if event.get("type") != "user":
            continue
        for text in _tool_result_texts(event):
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and "system1_usage" in obj:
                found.append(obj)
    return found


def metrics_from_stream(path: Path) -> dict:
    m = {"used_pipeline": False, "log_fallbacks": 0, "system1_input_tokens": 0, "system1_output_tokens": 0}
    result = {}
    for raw in Path(path).read_text().splitlines():
        if not raw.strip():
            continue
        event = json.loads(raw)
        kind = event.get("type")
        if kind == "assistant":
            for block in event["message"].get("content", []):
                if block.get("type") != "tool_use":
                    continue
                tool_input = json.dumps(block.get("input", {}))
                m["used_pipeline"] |= "pipeline.py" in tool_input
                m["log_fallbacks"] += ".ci-triage/cache/" in tool_input
        elif kind == "user":
            for text in _tool_result_texts(event):
                try:
                    usage = json.loads(text).get("system1_usage") or {}
                except (json.JSONDecodeError, AttributeError):
                    continue
                m["system1_input_tokens"] += usage.get("input_tokens", 0)
                m["system1_output_tokens"] += usage.get("output_tokens", 0)
        elif kind == "result":
            result = event
    usage = result.get("usage", {})
    m.update(
        turns=result.get("num_turns"),
        input_tokens=usage.get("input_tokens", 0),
        cache_read=usage.get("cache_read_input_tokens", 0),
        cache_creation=usage.get("cache_creation_input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        cost_usd=result.get("total_cost_usd"),
        duration_ms=result.get("duration_ms"),
        is_error=result.get("is_error", not result),
        result_text=result.get("result", ""),
    )
    m["total_input"] = m["input_tokens"] + m["cache_read"] + m["cache_creation"]
    return m


def _per_case_median(rows: list[dict], group: str, metric: str) -> dict[str, float]:
    by_case: dict[str, list] = {}
    for r in rows:
        if r["group"] == group and r.get(metric) is not None:
            by_case.setdefault(r["case"], []).append(r[metric])
    return {case: statistics.median(values) for case, values in by_case.items()}


def _ok_count(rows: list[dict], key: str) -> tuple[int, int]:
    scored = [r[key] for r in rows if r[key] is not None]
    return sum(bool(v) for v in scored), len(scored)


def summarize(rows: list[dict]) -> dict:
    groups = {}
    for group in dict.fromkeys(r["group"] for r in rows):
        g_rows = [r for r in rows if r["group"] == group]
        groups[group] = {
            "runs": len(g_rows),
            **{f"median_{k}": statistics.median(r[k] for r in g_rows) for k in ("total_input", "turns", "cost_usd", "duration_ms")},
            **{k: _ok_count(g_rows, k) for k in ("category_ok", "action_ok", "file_ok")},
        }
    tests = {}
    for a, b in COMPARISONS:
        if a not in groups or b not in groups:
            continue
        tests[f"{a} vs {b}"] = {}
        for metric in METRICS:
            ma, mb = _per_case_median(rows, a, metric), _per_case_median(rows, b, metric)
            shared = ma.keys() & mb.keys()
            wins = sum(mb[c] < ma[c] for c in shared)
            losses = sum(mb[c] > ma[c] for c in shared)
            tests[f"{a} vs {b}"][metric] = {"wins": wins, "losses": losses, "ties": len(shared) - wins - losses, "p": sign_test(wins, losses)}
    return {"groups": groups, "tests": tests}


def render_report(summary: dict) -> str:
    lines = ["| Group | Runs | Median total input | Median turns | Median cost | Median latency (s) | Category | Action | File |",
             "|---|---|---|---|---|---|---|---|---|"]
    for group, g in summary["groups"].items():
        acc = " | ".join(f"{ok}/{n}" for ok, n in (g["category_ok"], g["action_ok"], g["file_ok"]))
        lines.append(f"| {group} | {g['runs']} | {g['median_total_input']:,.0f} | {g['median_turns']:g} | "
                     f"${g['median_cost_usd']:.4f} | {g['median_duration_ms'] / 1000:.1f} | {acc} |")
    lines += ["", "Paired sign tests on per-case medians (win = second group lower):", "",
              "| Comparison | Metric | Wins | Losses | Ties | p |", "|---|---|---|---|---|---|"]
    for name, metrics in summary["tests"].items():
        for metric, t in metrics.items():
            lines.append(f"| {name} | {metric} | {t['wins']} | {t['losses']} | {t['ties']} | {t['p']:.4f} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score benchmark runs.")
    parser.add_argument("--raw", type=Path, default=ROOT / "results" / "raw", help="run records to score")
    parser.add_argument("--out", type=Path, default=ROOT / "results", help="where summary.csv and report.md go")
    args = parser.parse_args(argv)
    truth = json.loads((ROOT / "benchmark" / "ground_truth.json").read_text())
    rows = []
    for path in sorted(args.raw.glob("*/*/*.jsonl")):
        group, case, rep = path.parts[-3], path.parts[-2], path.stem
        m = metrics_from_stream(path)
        rows.append({"group": group, "case": case, "rep": rep, **{k: v for k, v in m.items() if k != "result_text"},
                     **score(parse_answer(m["result_text"]), truth[case])})
    if not rows:
        print(f"no runs found under {args.raw}", file=sys.stderr)
        return 1
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    with (out / "summary.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (out / "report.md").write_text(render_report(summarize(rows)))
    print((out / "report.md").read_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
