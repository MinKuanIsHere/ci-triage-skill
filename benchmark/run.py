"""Run the CI-triage benchmark: each case x repetition x group as an isolated `claude -p` session.

Usage: python3 benchmark/run.py [--cases ID,...] [--reps 3] [--groups baseline,skill-regex,skill-s1] [--out DIR]
Resumable: runs whose output file already exists are skipped.
Set SANDBOX_REPO=OWNER/NAME to run the injected cases against your own sandbox (see scripts/make_sandbox.sh).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skill" / "ci-triage" / "scripts"))

from config import Settings, load_settings  # noqa: E402

MODEL = "claude-haiku-5-5"
GROUPS = ("baseline", "skill-regex", "skill-s1")
ALLOWED_TOOLS = ["Bash(gh:*)", "Bash(python3:*)", "Read", "Grep", "Glob"]
SKILL_LINE = "Use the ci-triage skill.\n"
RUN_TIMEOUT_S = 900
_STRIPPED_ENV = ("CF_ACCOUNT_ID", "CF_API_TOKEN", "CI_TRIAGE_SYSTEM1")


def load_cases(env: Mapping[str, str] | None = None) -> dict[str, dict]:
    """Cases by id. SANDBOX_REPO=OWNER/NAME points the injected cases at your own rebuilt sandbox."""
    env = os.environ if env is None else env
    cases = json.loads((ROOT / "benchmark" / "cases.json").read_text())
    sandbox = env.get("SANDBOX_REPO")
    if sandbox:
        cases = [{**c, "repo": sandbox} if c["kind"] == "injected" else c for c in cases]
    return {c["id"]: c for c in cases}


def build_command(prompt: str) -> list[str]:
    return [
        "claude", "-p", prompt,
        "--output-format", "stream-json", "--verbose",
        "--model", MODEL,
        "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence",
        "--max-turns", "30",
        "--allowedTools", *ALLOWED_TOOLS,
    ]


def build_prompt(group: str, pr: int) -> str:
    task = (ROOT / "benchmark" / "prompts" / "task.txt").read_text().format(pr=pr)
    return task if group == "baseline" else SKILL_LINE + task


def child_env(group: str, settings: Settings, base: Mapping[str, str] | None = None) -> dict[str, str]:
    env = {k: v for k, v in (os.environ if base is None else base).items() if k not in _STRIPPED_ENV}
    if group == "skill-regex":
        env["CI_TRIAGE_SYSTEM1"] = "off"
    elif group == "skill-s1":
        env.update(CI_TRIAGE_SYSTEM1="on", CF_ACCOUNT_ID=settings.account_id or "", CF_API_TOKEN=settings.api_token or "")
    return env


def schedule(cases: list[str], reps: int, groups: tuple[str, ...] = GROUPS) -> list[tuple[str, int, str]]:
    order = []
    for case in cases:
        for rep in range(reps):
            shift = rep % len(groups)
            order += [(case, rep, g) for g in groups[shift:] + groups[:shift]]
    return order


def prepare_workspace(case: dict, group: str, root: Path) -> Path:
    workspace = root / f"{group}-{case['id']}-{uuid.uuid4().hex[:8]}"
    subprocess.run(["gh", "repo", "clone", case["repo"], str(workspace), "--", "--depth", "1", "-q"], check=True)
    if group != "baseline":
        shutil.copytree(ROOT / "skill" / "ci-triage", workspace / ".claude" / "skills" / "ci-triage",
                        ignore=shutil.ignore_patterns("__pycache__"))
    return workspace


def run_one(case: dict, group: str, rep: int, out_root: Path, settings: Settings) -> Path:
    out_dir = out_root / group / case["id"]
    out = out_dir / f"{rep}.jsonl"
    if out.exists():
        return out
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ci-triage-ws-") as tmp:
        workspace = prepare_workspace(case, group, Path(tmp))
        partial = out.with_suffix(".partial")
        with partial.open("w") as stdout:
            subprocess.run(build_command(build_prompt(group, case["pr"])), cwd=workspace, env=child_env(group, settings),
                           stdout=stdout, stderr=subprocess.DEVNULL, timeout=RUN_TIMEOUT_S)
        cache = workspace / ".ci-triage" / "cache"
        if cache.is_dir():
            shutil.copytree(cache, out_dir / f"{rep}-cache", dirs_exist_ok=True)
        partial.rename(out)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", help="comma-separated case ids (default: all)")
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--groups", default=",".join(GROUPS))
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "raw", help="where run records go")
    args = parser.parse_args(argv)

    cases = load_cases()
    wanted = args.cases.split(",") if args.cases else list(cases)
    groups = tuple(args.groups.split(","))
    settings = load_settings(env={**os.environ, "CI_TRIAGE_SYSTEM1": "on"}, dotenv_path=ROOT / ".env")
    out_root = args.out

    plan = schedule(wanted, args.reps, groups)
    for i, (case_id, rep, group) in enumerate(plan, start=1):
        print(f"[{i}/{len(plan)}] {case_id} rep={rep} {group}", flush=True)
        run_one(cases[case_id], group, rep, out_root, settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())
