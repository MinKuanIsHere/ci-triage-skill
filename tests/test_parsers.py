import time

import pytest

from conftest import FIXTURES
from parsers import TAIL_UNRESOLVED, parse_job_log, split_log_by_job, tail

LOGS = FIXTURES / "logs"


def parse_fixture(name):
    path = LOGS / f"{name}.log"
    jobs = split_log_by_job(path.read_text())
    (job, lines), = jobs.items()
    return parse_job_log(job, lines, str(path)), lines


def test_split_log_by_job_strips_prefix_and_numbers_lines():
    text = (
        "lint\tRun ruff\t2026-12-08T10:00:00.0000000Z first\n"
        "unit-test\tRun tests\t2026-12-08T10:00:01.0000000Z second\n"
        "lint\tRun ruff\t2026-12-08T10:00:02.0000000Z third\n"
    )
    jobs = split_log_by_job(text)
    assert jobs == {"lint": [(1, "first"), (3, "third")], "unit-test": [(2, "second")]}


def test_split_strips_byte_order_mark_and_ansi():
    text = "﻿2026-12-05T13:15:25.1857393Z Current runner\n2026-12-05T13:15:26.0Z \x1b[31mFAILED\x1b[0m x\n"
    lines = [line for v in split_log_by_job(text).values() for line in v]
    assert lines == [(1, "Current runner"), (2, "FAILED x")]


@pytest.mark.parametrize(
    "name, expected",
    [
        ("pytest_assert", ("AssertionError", "tests/test_auth.py", 42)),
        ("syntax_error", ("SyntaxError", "src/sandbox/pricing.py", 14)),
        ("module_not_found", ("ModuleNotFoundError", "src/sandbox/settings.py", 1)),
        ("ruff", ("ruff F401", "src/sandbox/util.py", 3)),
        ("mypy", ("mypy [return-value]", "src/sandbox/pricing.py", 21)),
    ],
)
def test_parser_extracts_type_file_line(name, expected):
    failures, _ = parse_fixture(name)
    assert (failures[0].error_type, failures[0].file, failures[0].line) == expected


def test_module_not_found_message_names_module():
    failures, _ = parse_fixture("module_not_found")
    assert "yaml" in failures[0].message


def test_pip_then_docker_failures():
    failures, _ = parse_fixture("pip_no_dist")
    assert [f.error_type for f in failures] == ["DependencyResolutionError", "DockerBuildError"]
    assert "rich==99.0.0" in failures[0].message


def test_docker_failed_solve():
    failures, _ = parse_fixture("docker_failed_solve")
    assert [f.error_type for f in failures] == ["DockerBuildError"]


def test_docker_buildkit_failed_to_build_format():
    lines = [(1, 'ERROR: failed to build: failed to solve: process "/bin/sh -c pip install x" did not complete successfully: exit code: 1')]
    assert [f.error_type for f in parse_job_log("docker-build", lines, "c.log")] == ["DockerBuildError"]


def test_oom_137():
    failures, _ = parse_fixture("oom_137")
    assert [f.error_type for f in failures] == ["OOMKilled"]


def test_timeout_detected():
    failures, _ = parse_fixture("timeout")
    assert "Timeout" in [f.error_type for f in failures]


def test_unknown_log_yields_no_failures():
    failures, _ = parse_fixture("unknown")
    assert failures == []


def test_regex_extractor_label():
    failures, _ = parse_fixture("ruff")
    assert failures[0].extractor == "regex"
    assert failures[0].job == "lint"


def test_log_ref_points_at_matched_lines():
    failures, _ = parse_fixture("pytest_assert")
    path, span = failures[0].log_ref.rsplit(":", 1)
    start, end = (int(x) for x in span.removeprefix("L").split("-L"))
    file_lines = open(path).read().splitlines()[start - 1 : end]
    assert any("tests/test_auth.py:42" in line for line in file_lines)


def test_tail_returns_last_n_lines():
    lines = [(i, f"line {i}") for i in range(1, 101)]
    u = tail("job", lines, TAIL_UNRESOLVED, "cache.log")
    assert TAIL_UNRESOLVED == 40
    assert u.tail.splitlines() == [f"line {i}" for i in range(61, 101)]
    assert u.log_ref == "cache.log:L61-L100"


def test_parse_large_log_bounded():
    lines = [(i, f"filler output line {i} " + "x" * 80) for i in range(1, 100_001)]
    lines.append((100_001, "FAILED tests/test_a.py::test_x - AssertionError: " + "y" * 2000))
    started = time.perf_counter()
    failures = parse_job_log("unit-test", lines, "cache.log")
    assert time.perf_counter() - started < 2
    assert len(failures) == 1
    assert len(failures[0].message) <= 500


def test_frames_outside_the_repository_are_not_reported_as_files():
    site = "/opt/hostedtoolcache/Python/3.12.16/x64/lib/python3.12/site-packages"
    text = [
        "    def test_health():",
        '  File "/home/runner/work/sb/sb/tests/integration/test_health.py", line 12, in test_health',
        "    requests.get(url, timeout=10)",
        f'  File "{site}/urllib3/connection.py", line 73, in create_connection',
        "    sock.connect(sa)",
        "TimeoutError: timed out",
        f"{site}/requests/adapters.py:688: ConnectTimeout",
        "../.venv/lib/python3.12/site-packages/x/y.py:5: in call",
        "ValueError: bad value",
    ]
    lines = list(enumerate(text, start=1))
    files = {f.file for f in parse_job_log("integration", lines, "job.log")}
    assert files - {None} == {"tests/integration/test_health.py"}
