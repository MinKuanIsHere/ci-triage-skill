from config import Settings
from run import GROUPS, MODEL, build_command, build_prompt, child_env, load_cases, schedule

SETTINGS = Settings(account_id="acct", api_token="cfut_TESTSECRET", system1=True)


def test_build_command_has_isolation_flags():
    cmd = build_command("hello")
    assert cmd[:3] == ["claude", "-p", "hello"]
    for flag in ["--setting-sources", "--strict-mcp-config", "--no-session-persistence", "--verbose"]:
        assert flag in cmd
    assert cmd[cmd.index("--setting-sources") + 1] == "project"
    assert cmd[cmd.index("--model") + 1] == MODEL == "claude-haiku-5-5"
    assert cmd[cmd.index("--output-format") + 1] == "stream-json"
    assert cmd[cmd.index("--max-turns") + 1] == "30"
    allowed = cmd[cmd.index("--allowedTools") + 1 :]
    assert allowed[:5] == ["Bash(gh:*)", "Bash(python3:*)", "Read", "Grep", "Glob"]


def test_build_prompt_differs_only_by_skill_line():
    base = build_prompt("baseline", 6)
    skill = build_prompt("skill-s1", 6)
    assert "PR #6" in base
    assert skill == "Use the ci-triage skill.\n" + base
    assert build_prompt("skill-regex", 6) == skill


def test_child_env_per_group():
    base = {"PATH": "/usr/bin", "HOME": "/home/u"}
    b = child_env("baseline", SETTINGS, base)
    r = child_env("skill-regex", SETTINGS, base)
    s = child_env("skill-s1", SETTINGS, base)
    assert "CF_API_TOKEN" not in b and "CF_API_TOKEN" not in r
    assert r["CI_TRIAGE_SYSTEM1"] == "off"
    assert s["CI_TRIAGE_SYSTEM1"] == "on" and s["CF_API_TOKEN"] == "cfut_TESTSECRET" and s["CF_ACCOUNT_ID"] == "acct"
    assert b["PATH"] == "/usr/bin"


def test_child_env_drops_inherited_cloudflare_vars():
    base = {"PATH": "/usr/bin", "CF_API_TOKEN": "leak", "CF_ACCOUNT_ID": "leak"}
    assert "CF_API_TOKEN" not in child_env("baseline", SETTINGS, base)


def test_schedule_rotates_group_order_per_rep():
    order = schedule(["c1"], reps=3, groups=GROUPS)
    assert order[:3] == [("c1", 0, "baseline"), ("c1", 0, "skill-regex"), ("c1", 0, "skill-s1")]
    assert [g for _, rep, g in order if rep == 1] == ["skill-regex", "skill-s1", "baseline"]
    assert len(order) == 9


def test_load_cases_sandbox_repo_override_only_touches_injected_cases():
    cases = load_cases({"SANDBOX_REPO": "someone/my-sandbox"})
    assert cases["c01-assertion"]["repo"] == "someone/my-sandbox"
    assert cases["c05-timeout"]["pr"] == 9
    assert cases["r01-httpx-3896"]["repo"] == "encode/httpx"


def test_load_cases_default_keeps_recorded_repo():
    assert load_cases({})["c01-assertion"]["repo"] == "MinKuanIsHere/ci-triage-sandbox"


def test_main_writes_runs_under_the_given_directory(tmp_path, monkeypatch):
    import run

    seen = []
    monkeypatch.setattr(run, "run_one", lambda case, group, rep, out_root, settings: seen.append(out_root))
    monkeypatch.setattr(run, "load_settings", lambda **kw: SETTINGS)
    assert run.main(["--cases", "c01-assertion", "--reps", "1", "--out", str(tmp_path / "v1.1")]) == 0
    assert seen == [tmp_path / "v1.1"] * 3
