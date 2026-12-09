"""Regex parsers that turn `gh run view --log-failed` output into traceable failures.

Parsers target tool output formats (pytest, tracebacks, ruff, mypy, pip, docker,
OOM, timeouts), never strings specific to one repository.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Callable, Iterator

TAIL_UNRESOLVED = 40
MESSAGE_LIMIT = 500
TAIL_LINE_LIMIT = 300
REF_CONTEXT = 5

Line = tuple[int, str]

_TIMESTAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_RUNNER_PREFIX = re.compile(r"^/home/runner/work/[^/]+/[^/]+/")


@dataclass
class Failure:
    job: str
    extractor: str
    error_type: str | None
    file: str | None
    line: int | None
    message: str
    log_ref: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Unresolved:
    job: str
    tail: str
    log_ref: str

    def to_dict(self) -> dict:
        return asdict(self)


def split_log_by_job(text: str) -> dict[str, list[Line]]:
    jobs: dict[str, list[Line]] = {}
    current = ""
    for number, raw in enumerate(text.splitlines(), start=1):
        parts = raw.split("\t", 2)
        if len(parts) == 3:
            current, message = parts[0], parts[2]
        else:
            message = raw
        message = _ANSI.sub("", _TIMESTAMP.sub("", message.lstrip("﻿")))
        jobs.setdefault(current, []).append((number, message))
    return jobs


def _norm_path(path: str) -> str:
    return _RUNNER_PREFIX.sub("", path).removeprefix("./")


def _in_repo(path: str) -> bool:
    """False for installed packages and the interpreter's own files, which are never the culprit to fix."""
    return not path.startswith(("/", "<", "../")) and "site-packages/" not in path and "dist-packages/" not in path


def _clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= MESSAGE_LIMIT else text[: MESSAGE_LIMIT - 1] + "…"


# A hit is (index into lines, error_type, file, line, message).
Hit = tuple[int, str, "str | None", "int | None", str]

_PYTEST_LOCATION = re.compile(r"^(?P<file>[\w./-]+\.py):(?P<line>\d+): (?P<err>[A-Za-z_][\w.]*)$")
_PYTEST_FAILED = re.compile(r"^FAILED (?P<file>[\w./-]+\.py)::\S+(?: - (?P<msg>.*))?$")
_ERR_PREFIX = re.compile(r"^(?P<err>[\w.]*(?:Error|Exception|Timeout|Exit))\b")
_TB_FRAME = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+)')
_PYTEST_FRAME = re.compile(r"^(?P<file>[\w./-]+\.py):(?P<line>\d+): in ")
_TB_ERROR = re.compile(r"^(?P<err>[A-Za-z_][\w.]*(?:Error|Exception)): ?(?P<msg>.*)$")
_MODULE = re.compile(r"ModuleNotFoundError: No module named '(?P<mod>[^']+)'")
_RUFF = re.compile(r"^(?P<file>[\w./-]+\.py):(?P<line>\d+):\d+: (?P<code>[A-Z]+\d+) (?P<msg>.*)$")
_MYPY = re.compile(r"^(?P<file>[\w./-]+\.py):(?P<line>\d+): error: (?P<msg>.*?)\s+\[(?P<code>[\w-]+)\]$")
_PIP = re.compile(r"No matching distribution found for (?P<req>\S+)|ResolutionImpossible")
_DOCKER = re.compile(r"(?:^|\s)ERROR: (?:failed to build: )?failed to solve:|^failed to solve:")
_OOM = re.compile(r"exit code 137|^Killed$")
_TIMEOUT = re.compile(r"\b(?:TimeoutError|ConnectTimeout|ReadTimeout|timed out)\b")
# Cheap single-pass filter: a line no parser could match is skipped by all of them.
_CANDIDATE = re.compile(
    r"\.py:\d|^FAILED |Error|Exception|failed to solve|No matching|ResolutionImpossible|137|^Killed$|imed out|Timeout"
)


def _pytest_location(lines: list[Line], candidates: list[int]) -> Iterator[Hit]:
    for i in candidates:
        text = lines[i][1]
        m = _PYTEST_LOCATION.match(text)
        if m and _in_repo(_norm_path(m["file"])):
            details = [t[1:].strip() for _, t in lines[max(0, i - 15) : i] if t.startswith("E ")]
            yield i, m["err"], _norm_path(m["file"]), int(m["line"]), " | ".join(details) or text


def _pytest_failed(lines: list[Line], candidates: list[int]) -> Iterator[Hit]:
    for i in candidates:
        text = lines[i][1]
        if not text.startswith("FAILED "):
            continue
        m = _PYTEST_FAILED.match(text)
        if m:
            msg = m["msg"] or ""
            err = _ERR_PREFIX.match(msg)
            yield i, err["err"] if err else "TestFailure", _norm_path(m["file"]), None, msg or text


def _last_frame(lines: list[Line], end: int, window: int = 20) -> tuple[str | None, int | None]:
    for _, text in reversed(lines[max(0, end - window) : end]):
        m = _TB_FRAME.match(text) or _PYTEST_FRAME.match(text)
        if m and _in_repo(path := _norm_path(m["file"])):
            return path, int(m["line"])
    return None, None


def _traceback(lines: list[Line], candidates: list[int]) -> Iterator[Hit]:
    for i in candidates:
        text = lines[i][1]
        m = _TB_ERROR.match(text)
        if m:
            file, line = _last_frame(lines, i)
            if file:
                yield i, m["err"], file, line, text


def _module(lines: list[Line], candidates: list[int]) -> Iterator[Hit]:
    for i in candidates:
        text = lines[i][1]
        if "ModuleNotFoundError" in text and (m := _MODULE.search(text)):
            file, line = _last_frame(lines, i)
            yield i, "ModuleNotFoundError", file, line, f"No module named '{m['mod']}'"


Parser = Callable[[list[Line], list[int]], Iterator[Hit]]


def _simple(pattern: re.Pattern, build: Callable[[re.Match, str], tuple]) -> Parser:
    def parse(lines: list[Line], candidates: list[int]) -> Iterator[Hit]:
        for i in candidates:
            text = lines[i][1]
            m = pattern.search(text)
            if m:
                yield (i, *build(m, text))

    return parse


PARSERS: list[Parser] = [
    _pytest_location,
    _pytest_failed,
    _traceback,
    _module,
    _simple(_RUFF, lambda m, t: (f"ruff {m['code']}", _norm_path(m["file"]), int(m["line"]), m["msg"])),
    _simple(_MYPY, lambda m, t: (f"mypy [{m['code']}]", _norm_path(m["file"]), int(m["line"]), m["msg"])),
    _simple(_PIP, lambda m, t: ("DependencyResolutionError", None, None, t)),
    _simple(_DOCKER, lambda m, t: ("DockerBuildError", None, None, t)),
    _simple(_OOM, lambda m, t: ("OOMKilled", None, None, t)),
    _simple(_TIMEOUT, lambda m, t: ("Timeout", None, None, t)),
]


def _ref(lines: list[Line], index: int, cache_path: str) -> str:
    start = lines[max(0, index - REF_CONTEXT)][0]
    end = lines[min(len(lines) - 1, index + REF_CONTEXT)][0]
    return f"{cache_path}:L{start}-L{end}"


def parse_job_log(job: str, lines: list[Line], cache_path: str) -> list[Failure]:
    failures: list[Failure] = []
    seen_keys: set[tuple] = set()
    located_files: set[str] = set()
    candidates = [i for i, (_, text) in enumerate(lines) if _CANDIDATE.search(text)]
    for parser in PARSERS:
        for index, error_type, file, line, message in parser(lines, candidates):
            if parser is _pytest_failed and file in located_files:
                continue
            key = (error_type, file, line)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            if parser is _pytest_location and file:
                located_files.add(file)
            failures.append(
                Failure(job, "regex", error_type, file, line, _clip(message), _ref(lines, index, cache_path))
            )
    return failures


def tail(job: str, lines: list[Line], n: int, cache_path: str) -> Unresolved:
    chunk = lines[-n:]
    if not chunk:
        return Unresolved(job, "", f"{cache_path}:L0-L0")
    text = "\n".join(t if len(t) <= TAIL_LINE_LIMIT else t[: TAIL_LINE_LIMIT - 1] + "…" for _, t in chunk)
    return Unresolved(job, text, f"{cache_path}:L{chunk[0][0]}-L{chunk[-1][0]}")
