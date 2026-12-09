import json
import subprocess

import pytest

from collect import CollectError, FailedJob, collect, gh_runner


def check(name, conclusion, run, job):
    return {
        "__typename": "CheckRun",
        "name": name,
        "status": "COMPLETED",
        "conclusion": conclusion,
        "detailsUrl": f"https://github.com/o/r/actions/runs/{run}/job/{job}",
    }


PR_VIEW = {
    "number": 6,
    "title": "Update docs",
    "headRefOid": "a1b2c3d4e5",
    "files": [{"path": "docs/usage.md"}, {"path": "src/sandbox/cache.py"}],
    "statusCheckRollup": [
        check("lint", "SUCCESS", 100, 1),
        check("unit-test", "FAILURE", 100, 2),
        check("integration", "TIMED_OUT", 200, 3),
        {"__typename": "StatusContext", "context": "codecov", "state": "SUCCESS"},
    ],
}


class FakeGh:
    def __init__(self, pr_view=PR_VIEW, diff="+line\n" * 10):
        self.pr_view, self.diff, self.calls = pr_view, diff, []

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["pr", "view"]:
            return json.dumps(self.pr_view)
        if args[0] == "api":
            return f"2026-12-08T10:00:00.0000000Z log of {args[1]}\n"
        if args[:2] == ["pr", "diff"]:
            return self.diff
        raise AssertionError(f"unexpected gh call {args}")


def test_collect_maps_failed_checks_to_jobs(tmp_path):
    c = collect("o/r", 6, tmp_path, runner=FakeGh())
    assert c.failed_jobs == [FailedJob(100, 2, "unit-test"), FailedJob(200, 3, "integration")]
    assert (c.title, c.head_sha) == ("Update docs", "a1b2c3d4e5")
    assert c.changed_files == ["docs/usage.md", "src/sandbox/cache.py"]


def test_collect_writes_one_log_per_failed_job(tmp_path):
    gh = FakeGh()
    c = collect("o/r", 6, tmp_path, runner=gh)
    assert c.log_paths == {2: tmp_path / "job-2.log", 3: tmp_path / "job-3.log"}
    assert "repos/o/r/actions/jobs/3/logs" in c.log_paths[3].read_text()
    api_calls = [a for a in gh.calls if a[0] == "api"]
    assert api_calls == [
        ["api", "repos/o/r/actions/jobs/2/logs", "--allow-escape-sequences"],
        ["api", "repos/o/r/actions/jobs/3/logs", "--allow-escape-sequences"],
    ]


def test_log_fetch_retries_without_flag_on_old_gh(tmp_path):
    class OldGh(FakeGh):
        def __call__(self, args):
            if "--allow-escape-sequences" in args:
                self.calls.append(args)
                raise CollectError("gh api failed: unknown flag: --allow-escape-sequences")
            return super().__call__(args)

    gh = OldGh()
    c = collect("o/r", 6, tmp_path, runner=gh)
    assert "repos/o/r/actions/jobs/2/logs" in c.log_paths[2].read_text()
    assert ["api", "repos/o/r/actions/jobs/2/logs"] in gh.calls


def test_only_read_only_gh_subcommands(tmp_path):
    gh = FakeGh()
    collect("o/r", 6, tmp_path, runner=gh)
    for args in gh.calls:
        assert tuple(args[:2]) in {("pr", "view"), ("pr", "diff")} or (
            args[0] == "api" and args[1].startswith("repos/") and args[1].endswith("/logs")
            and args[2:] in ([], ["--allow-escape-sequences"])
        )


def test_diff_excerpt_truncated_to_150_lines(tmp_path):
    c = collect("o/r", 6, tmp_path, runner=FakeGh(diff="".join(f"+line {i}\n" for i in range(400))))
    lines = c.diff_excerpt.splitlines()
    assert len(lines) == 151
    assert lines[149] == "+line 149"
    assert lines[150] == "… (250 more lines)"


def test_no_failed_checks_gives_empty_failed_jobs(tmp_path):
    green = dict(PR_VIEW, statusCheckRollup=[check("lint", "SUCCESS", 100, 1), check("unit-test", None, 100, 2)])
    gh = FakeGh(pr_view=green)
    c = collect("o/r", 6, tmp_path, runner=gh)
    assert c.failed_jobs == [] and c.log_paths == {}
    assert not [a for a in gh.calls if a[0] == "api"]


def test_gh_runner_raises_collect_error_with_stderr(monkeypatch):
    def fake_run(cmd, **kwargs):
        raise subprocess.CalledProcessError(1, cmd, output="", stderr="no pull requests found")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(CollectError, match="no pull requests found"):
        gh_runner(["pr", "view", "999"])


def test_one_unavailable_job_log_does_not_abort_collect(tmp_path):
    class ExpiredGh(FakeGh):
        def __call__(self, args):
            if args[0] == "api" and "jobs/2/" in args[1]:
                self.calls.append(args)
                raise CollectError("gh api failed: HTTP 410: Gone")
            return super().__call__(args)

    c = collect("o/r", 6, tmp_path, runner=ExpiredGh())
    assert 2 not in c.log_paths and 3 in c.log_paths
    assert "410" in c.log_errors[2]
