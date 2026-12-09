"""ci-triage pipeline: collect CI data for a PR and print compact, traceable evidence as JSON.

Usage: python3 pipeline.py --query "<user request>" [--repo OWNER/NAME]
System 1 mode comes from CI_TRIAGE_SYSTEM1=on|off (default on).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from collect import Collected, CollectError, collect
from config import ConfigError, Settings, load_settings
from parsers import TAIL_UNRESOLVED, Line, parse_job_log, split_log_by_job, tail
from system1 import System1Error, WorkersAI, clairic_extract, clef_decide

CLAIRIC_STATE_LINES = 150
CLEF_LOG_LINES = 60
CACHE_DIR = Path(".ci-triage/cache")

_PR = re.compile(r"/pull/(\d+)|\bpr\s*#?\s*(\d+)|#(\d+)", re.IGNORECASE)
_REMOTE = re.compile(r"github\.com[:/](?P<repo>[^/]+/[^/]+?)(?:\.git)?/?$")


def extract_pr_number(query: str) -> int | None:
    m = _PR.search(query)
    return int(next(g for g in m.groups() if g)) if m else None


def _job_lines(path: Path, token: str | None) -> list[Line]:
    """One job's log lines, cut after the last ##[error] so post-job cleanup noise doesn't fill the tail."""
    text = path.read_text(errors="replace")
    if token:
        text = text.replace(token, "***")
    lines = [line for job_lines in split_log_by_job(text).values() for line in job_lines]
    errors = [i for i, (_, t) in enumerate(lines) if t.startswith("##[error]")]
    return lines[: errors[-1] + 1] if errors else lines


def _clef_state(c: Collected, failures: list[dict], tails: dict[str, str]) -> str:
    parts = [
        f"PR title: {c.title}",
        "Changed files: " + ", ".join(c.changed_files),
        "Diff excerpt:\n" + c.diff_excerpt,
        "Extracted failures: " + json.dumps(failures),
    ]
    parts += [f"Last log lines of job {job}:\n{text}" for job, text in tails.items()]
    return "\n\n".join(parts)


def _mask(evidence: dict, token: str | None) -> dict:
    if not token:
        return evidence
    return json.loads(json.dumps(evidence).replace(token, "***"))


def build_evidence(c: Collected, settings: Settings, client: WorkersAI | None) -> dict:
    token = settings.api_token
    failures: list[dict] = []
    unresolved: list[dict] = []
    calls: list[dict] = []
    clef_tails: dict[str, str] = {}
    log_errors: list[dict] = []
    system1_error = None

    for job in c.failed_jobs:
        path = c.log_paths.get(job.job_id)
        if path is None:
            log_errors.append({"job": job.name, "error": c.log_errors.get(job.job_id, "log not fetched")})
            continue
        cache_path = str(path)
        lines = _job_lines(path, token)
        found = [f.to_dict() for f in parse_job_log(job.name, lines, cache_path)]
        if not found and client and system1_error is None:
            window = tail(job.name, lines, CLAIRIC_STATE_LINES, cache_path)
            try:
                failure, usage = clairic_extract(client, job.name, window.tail, window.log_ref)
                calls.append(usage)
                found = [failure.to_dict()] if failure else []
            except System1Error as exc:
                system1_error = str(exc)
        if not found:
            unresolved.append(tail(job.name, lines, TAIL_UNRESOLVED, cache_path).to_dict())
        failures += found
        # Matrix jobs can share a display name, so the job id keeps each tail.
        clef_tails[f"{job.name} (job {job.job_id})"] = tail(job.name, lines, CLEF_LOG_LINES, cache_path).tail

    evidence: dict = {
        "repo": c.repo,
        "pr": c.pr,
        "head_sha": c.head_sha,
        "run_ids": list(dict.fromkeys(j.run_id for j in c.failed_jobs)),
        "failures": failures,
        "unresolved": unresolved,
        "log_errors": log_errors,
        "changed_files": c.changed_files,
        "diff_excerpt": c.diff_excerpt,
        "note": "" if c.failed_jobs else "No failed checks found on this PR (checks may be green or still running).",
    }

    if client and c.failed_jobs and system1_error is None:
        try:
            decision, usage = clef_decide(client, _clef_state(c, failures, clef_tails))
            calls.append(usage)
            evidence["decision"] = decision
        except System1Error as exc:
            system1_error = str(exc)

    evidence["system1_usage"] = {
        "calls": calls,
        "input_tokens": sum(u["input_tokens"] for u in calls),
        "output_tokens": sum(u["output_tokens"] for u in calls),
    }
    evidence["system1_error"] = system1_error
    return _mask(evidence, token)


def _default_repo() -> str | None:
    try:
        url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    m = _REMOTE.search(url)
    return m["repo"] if m else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect compact CI failure evidence for a GitHub PR.")
    parser.add_argument("--query", required=True, help="The user's request, verbatim")
    parser.add_argument("--repo", help="OWNER/NAME (default: origin remote of the current directory)")
    args = parser.parse_args(argv)

    pr = extract_pr_number(args.query)
    if pr is None:
        print("error: no PR number found in the query (expected e.g. '#123' or 'PR 123')", file=sys.stderr)
        return 2
    repo = args.repo or _default_repo()
    if not repo:
        print("error: could not determine the repository; pass --repo OWNER/NAME", file=sys.stderr)
        return 2

    config_error = None
    try:
        settings = load_settings()
    except ConfigError as exc:
        settings, config_error = Settings(None, None, False), str(exc)
    client = WorkersAI(settings) if settings.system1 else None

    try:
        c = collect(repo, pr, CACHE_DIR)
    except CollectError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    evidence = build_evidence(c, settings, client)
    if config_error:
        evidence["system1_error"] = config_error
    print(json.dumps(evidence, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
