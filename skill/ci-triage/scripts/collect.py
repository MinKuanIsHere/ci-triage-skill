"""Fixed, read-only GitHub CLI workflow that gathers everything the triage needs for one PR."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

DIFF_EXCERPT_LINES = 150
FAILED_CONCLUSIONS = {"FAILURE", "TIMED_OUT", "STARTUP_FAILURE"}
_JOB_URL = re.compile(r"/actions/runs/(\d+)/job/(\d+)")

Runner = Callable[[list[str]], str]


class CollectError(Exception):
    pass


def gh_runner(args: list[str]) -> str:
    try:
        done = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=120, check=True)
    except subprocess.CalledProcessError as exc:
        raise CollectError(f"gh {' '.join(args[:2])} failed: {(exc.stderr or '').strip()}") from None
    except subprocess.TimeoutExpired:
        raise CollectError(f"gh {' '.join(args[:2])} timed out") from None
    return done.stdout


@dataclass
class FailedJob:
    run_id: int
    job_id: int
    name: str


@dataclass
class Collected:
    repo: str
    pr: int
    title: str
    head_sha: str
    changed_files: list[str]
    diff_excerpt: str
    failed_jobs: list[FailedJob]
    log_paths: dict[int, Path] = field(default_factory=dict)  # keyed by job_id
    log_errors: dict[int, str] = field(default_factory=dict)  # job_id -> why its log couldn't be fetched


def _failed_jobs(rollup: list[dict]) -> list[FailedJob]:
    jobs = []
    for check in rollup:
        if check.get("__typename") != "CheckRun" or check.get("conclusion") not in FAILED_CONCLUSIONS:
            continue
        m = _JOB_URL.search(check.get("detailsUrl") or "")
        if m:
            jobs.append(FailedJob(int(m[1]), int(m[2]), check["name"]))
    return jobs


def _excerpt(diff: str) -> str:
    lines = diff.splitlines()
    if len(lines) <= DIFF_EXCERPT_LINES:
        return "\n".join(lines)
    kept = lines[:DIFF_EXCERPT_LINES]
    return "\n".join([*kept, f"… ({len(lines) - DIFF_EXCERPT_LINES} more lines)"])


def _job_log(runner: Runner, repo: str, job_id: int) -> str:
    # Newer gh refuses to print logs containing terminal escapes without this flag; older gh lacks the flag.
    endpoint = f"repos/{repo}/actions/jobs/{job_id}/logs"
    try:
        return runner(["api", endpoint, "--allow-escape-sequences"])
    except CollectError as exc:
        if "unknown flag" not in str(exc):
            raise
        return runner(["api", endpoint])


def collect(repo: str, pr: int, cache_dir: Path, runner: Runner = gh_runner) -> Collected:
    view = json.loads(runner(["pr", "view", str(pr), "-R", repo, "--json", "number,title,headRefOid,files,statusCheckRollup"]))
    failed = _failed_jobs(view.get("statusCheckRollup") or [])

    # The REST job-log endpoint (GET) works across gh versions; `run view --log-failed` returns empty on some.
    log_paths: dict[int, Path] = {}
    log_errors: dict[int, str] = {}
    for job in failed:
        try:
            text = _job_log(runner, repo, job.job_id)
        except CollectError as exc:  # e.g. expired logs: report it and keep the other jobs
            log_errors[job.job_id] = str(exc)
            continue
        cache_dir.mkdir(parents=True, exist_ok=True)
        path = cache_dir / f"job-{job.job_id}.log"
        path.write_text(text)
        log_paths[job.job_id] = path

    return Collected(
        repo=repo,
        pr=pr,
        title=view.get("title", ""),
        head_sha=view.get("headRefOid", ""),
        changed_files=[f["path"] for f in view.get("files") or []],
        diff_excerpt=_excerpt(runner(["pr", "diff", str(pr), "-R", repo])),
        failed_jobs=failed,
        log_paths=log_paths,
        log_errors=log_errors,
    )
