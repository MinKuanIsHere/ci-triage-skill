import pytest

from conftest import FIXTURES
from score import metrics_from_stream, parse_answer, score, sign_test, summarize


def row(group, case, rep, total_input, turns, ok=True):
    return {"group": group, "case": case, "rep": rep, "total_input": total_input, "turns": turns,
            "cost_usd": 0.01, "duration_ms": 1000, "category_ok": ok, "action_ok": ok, "file_ok": None}


def test_summarize_medians_accuracy_and_paired_sign_test():
    rows = []
    for i, case in enumerate(["c1", "c2", "c3"]):
        for rep, noise in enumerate([0, 10, -10]):
            rows.append(row("baseline", case, rep, 1000 + 100 * i + noise, 8))
            rows.append(row("skill-s1", case, rep, 400 + noise, 3, ok=(case != "c3")))
    s = summarize(rows)
    assert s["groups"]["baseline"]["median_total_input"] == 1100
    assert s["groups"]["skill-s1"]["median_turns"] == 3
    assert s["groups"]["skill-s1"]["category_ok"] == (6, 9)
    t = s["tests"]["baseline vs skill-s1"]["total_input"]
    assert (t["wins"], t["losses"]) == (3, 0)
    assert t["p"] == 0.25


def test_parse_answer_last_valid_block():
    text = 'first {"category": "config", "action": "fix_code"} then {"category": "flaky", "action": "rerun", "culprit_file": null}'
    assert parse_answer(text) == {"category": "flaky", "action": "rerun", "culprit_file": None}


def test_parse_answer_fenced():
    text = 'Done.\n```json\n{\n  "category": "dependency",\n  "action": "fix_code",\n  "culprit_file": "requirements.txt"\n}\n```\n'
    assert parse_answer(text)["culprit_file"] == "requirements.txt"


def test_parse_answer_malformed_returns_none():
    assert parse_answer('```json\n{"category": "flaky", "action": \n```') is None
    assert parse_answer("") is None


def test_parse_answer_ignores_json_without_action():
    text = '{"category": "config", "action": "fix_code"} and later {"pr": 6, "failures": []}'
    assert parse_answer(text) == {"category": "config", "action": "fix_code"}


def test_score_category_list_and_file_suffix():
    truth = {"category": ["dependency", "config"], "action": "fix_code", "culprit_file": "Dockerfile"}
    answer = {"category": "config", "action": "fix_code", "culprit_file": "./Dockerfile"}
    assert score(answer, truth) == {"category_ok": True, "action_ok": True, "file_ok": True}
    wrong = {"category": "flaky", "action": "rerun", "culprit_file": "src/Dockerfile.bak"}
    assert score(wrong, truth) == {"category_ok": False, "action_ok": False, "file_ok": False}


def test_score_file_suffix_matches_on_path_boundary():
    truth = {"category": ["code_regression"], "action": "fix_code", "culprit_file": "src/sandbox/auth.py"}
    assert score({"category": "code_regression", "action": "fix_code", "culprit_file": "sandbox/auth.py"}, truth)["file_ok"]
    assert not score({"category": "code_regression", "action": "fix_code", "culprit_file": "oauth.py"}, truth)["file_ok"]


def test_score_accepts_any_of_several_truth_files():
    truth = {"category": ["code_regression"], "action": "fix_code", "culprit_file": ["tests/test_auth.py", "httpx/_auth.py"]}
    assert score({"category": "code_regression", "action": "fix_code", "culprit_file": "httpx/_auth.py"}, truth)["file_ok"]
    assert not score({"category": "code_regression", "action": "fix_code", "culprit_file": "httpx/_models.py"}, truth)["file_ok"]


def test_score_rerun_case_ignores_file():
    truth = {"category": ["flaky"], "action": "rerun", "culprit_file": None}
    assert score({"category": "flaky", "action": "rerun", "culprit_file": "tests/x.py"}, truth)["file_ok"] is None


def test_score_missing_answer_is_wrong():
    truth = {"category": ["flaky"], "action": "rerun", "culprit_file": "a.py"}
    assert score(None, truth) == {"category_ok": False, "action_ok": False, "file_ok": False}


def test_sign_test_values():
    assert sign_test(10, 0) == pytest.approx(0.001953, abs=1e-5)
    assert sign_test(9, 1) == pytest.approx(0.021484, abs=1e-5)
    assert sign_test(5, 5) == 1.0
    assert sign_test(0, 0) == 1.0


def test_metrics_from_stream():
    m = metrics_from_stream(FIXTURES / "stream_sample.jsonl")
    assert m["turns"] == 3
    assert m["input_tokens"] == 10 and m["cache_read"] == 40000 and m["cache_creation"] == 5000
    assert m["total_input"] == 45010
    assert m["output_tokens"] == 700
    assert m["cost_usd"] == pytest.approx(0.0123)
    assert m["duration_ms"] == 41000
    assert m["used_pipeline"] is True
    assert m["log_fallbacks"] == 1
    assert m["system1_input_tokens"] == 2100
    assert parse_answer(m["result_text"])["action"] == "rerun"


def test_evidence_from_stream_returns_pipeline_outputs():
    from score import evidence_from_stream

    evidence = evidence_from_stream(FIXTURES / "stream_sample.jsonl")
    assert [e["pr"] for e in evidence] == [6]
    assert evidence[0]["system1_usage"]["input_tokens"] == 2100


def test_main_reads_and_writes_the_given_directories(tmp_path):
    import shutil

    from score import main

    raw = tmp_path / "raw" / "baseline" / "c06-flaky"
    raw.mkdir(parents=True)
    shutil.copy(FIXTURES / "stream_sample.jsonl", raw / "0.jsonl")
    assert main(["--raw", str(tmp_path / "raw"), "--out", str(tmp_path / "out")]) == 0
    assert "baseline" in (tmp_path / "out" / "report.md").read_text()
    assert (tmp_path / "out" / "summary.csv").read_text().count("\n") == 2
