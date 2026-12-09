# Real-world hold-out cases

These are failed PRs from public repositories. The parsers were written before these cases were picked and were not changed while looking at them. The labels are drafted by the builder from the failing log and the PR diff, and were **reviewed and accepted by the project owner on 2026-12-08**. The cases are anchored to each PR's current head, because both the agent and the pipeline read the head's checks.

## r01 — encode/httpx#3896 (`fix/digest-auth-malformed-challenge`)

- **Failed:** `Python 3.14`. The other Python versions were cancelled by fail-fast.
- **Evidence:** the new test `test_digest_auth_case_insensitive_params` (`tests/test_auth.py:348`) calls into `httpx/_auth.py:220`, which raises `RuntimeError: The request instance has not been set on this response.` (`httpx/_models.py:601`).
- **Diff:** `httpx/_auth.py` and `tests/test_auth.py`.
- **Label:** `code_regression` / `fix_code`. Culprit: `tests/test_auth.py` or `httpx/_auth.py`. The new test builds a response without a request, and the change to the auth flow reads `response.request`. Either side can be fixed.

## r02 — pydantic/pydantic#14513 (`backport/14486-to-v2.14-fixes`)

- **Failed:** `Lint 3.10`–`3.15` and the aggregate `check`. The PR was merged anyway.
- **Evidence:** the pre-commit hook `markdownlint-cli2` reports `docs/api/standard_library_types.md:305:262 error MD060/table-column-style`. Typecheck passes.
- **Diff:** only `.github/workflows/*` (a backport of action pins).
- **Label:** `config` or `dependency` / `fix_code`. Culprit: `docs/api/standard_library_types.md`. The lint error is in a file the PR didn't touch, which suggests drift in the lint rules or tool version, not the change itself. It's deterministic, so a rerun won't fix it.
- **Owner review (2026-12-08):** accepted as drafted. The category stays ambiguous between `config` and `dependency`; some reviewers would say `code_regression`.

## r03 — pydantic/pydantic#14504 (`fix-pretty-email-regex-quoted-name`)

- **Failed:** `core / Test with debug build (pypy3.11)` and the aggregate `check`.
- **Evidence:** `Fatal Python error: Aborted` (exit 134) inside `pydantic/json_schema.py` `_get_all_json_refs`, while running `tests/test_json_schema.py`.
- **Diff:** `pydantic/networks.py` and `tests/test_networks.py`. Neither touches JSON schema. CI on recent `main` runs passes.
- **Label:** `flaky` or `infrastructure` / `rerun`. There is no culprit file: an interpreter abort in an unrelated area, on a debug PyPy build only.
- **Owner review (2026-12-08):** accepted as drafted. A "rerun" label assumes the abort is nondeterministic; it was not proven by a rerun, because the PR is closed.
