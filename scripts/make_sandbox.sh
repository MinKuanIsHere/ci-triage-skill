#!/usr/bin/env bash
# Create the public ci-triage-sandbox repo and open one PR per injected failure.
# Usage: scripts/make_sandbox.sh [main|code-cases|timeout|flaky]   (run the phases in this order)
set -euo pipefail

REPO="${SANDBOX_REPO:-MinKuanIsHere/ci-triage-sandbox}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${SANDBOX_WORK:-/tmp/ci-triage-sandbox-src}"

declare -A TITLES=(
  [c01-assertion]="Simplify auth status handling"
  [c02-missing-dep]="Add YAML settings loader"
  [c03-syntax]="Refactor pricing totals"
  [c04-config]="Tidy CI install step"
  [c05-timeout]="Docs: clarify discount rules"
  [c06-flaky]="Docs: note loader memory behaviour"
  [c07-docker]="Install rich in the image for CLI output"
  [c08-oom]="Loader: read rows up front for clarity"
  [c09-lint]="Util: prepare path helpers"
  [c10-type]="Pricing: add order description"
)
CODE_CASES=(c01-assertion c02-missing-dep c03-syntax c04-config c07-docker c08-oom c09-lint c10-type)

wait_for_branch_run() {
  local branch="$1" id=""
  for _ in $(seq 1 30); do
    id=$(gh run list -R "$REPO" --branch "$branch" --limit 1 --json databaseId -q '.[0].databaseId' || true)
    [ -n "$id" ] && break
    sleep 5
  done
  [ -n "$id" ] || { echo "no run found for $branch" >&2; return 1; }
  gh run watch "$id" -R "$REPO" --exit-status >/dev/null 2>&1 || true
  gh run view "$id" -R "$REPO" --json conclusion -q .conclusion
}

open_case() {
  local case="$1"
  cd "$WORK"
  git switch -q main
  git switch -q -c "case/$case"
  cp -r "$ROOT/sandbox/inject/$case/." .
  git add -A
  git commit -q -m "${TITLES[$case]}"
  git push -q -u origin "case/$case"
  gh pr create -R "$REPO" --head "case/$case" --base main --title "${TITLES[$case]}" --body "${TITLES[$case]}."
}

phase_main() {
  rm -rf "$WORK"
  mkdir -p "$WORK"
  (cd "$ROOT/sandbox" && tar --exclude=./inject -cf - .) | (cd "$WORK" && tar -xf -)
  cd "$WORK"
  git init -q -b main
  git add -A
  git commit -q -m "Initial storefront library and CI"
  gh repo create "$REPO" "--${SANDBOX_VISIBILITY:-private}" --source . --push --description "Test target for ci-triage-skill benchmarks"
  echo "main: $(wait_for_branch_run main)"
}

phase_code_cases() {
  for case in "${CODE_CASES[@]}"; do open_case "$case"; done
  for case in "${CODE_CASES[@]}"; do echo "$case: $(wait_for_branch_run "case/$case")"; done
}

phase_timeout() {
  gh variable set INTEGRATION_HOST -R "$REPO" --body "10.255.255.1"
  open_case c05-timeout
  echo "c05-timeout: $(wait_for_branch_run case/c05-timeout)"
  gh variable delete INTEGRATION_HOST -R "$REPO"
}

phase_flaky() {
  gh variable set FLAKY_RATE -R "$REPO" --body "0.15"
  open_case c06-flaky
  local conclusion id
  conclusion=$(wait_for_branch_run case/c06-flaky)
  id=$(gh run list -R "$REPO" --branch case/c06-flaky --limit 1 --json databaseId -q '.[0].databaseId')
  for _ in $(seq 1 6); do
    [ "$conclusion" = "failure" ] && break
    gh run rerun "$id" -R "$REPO" --failed 2>/dev/null || gh run rerun "$id" -R "$REPO"
    sleep 10
    gh run watch "$id" -R "$REPO" --exit-status >/dev/null 2>&1 || true
    conclusion=$(gh run view "$id" -R "$REPO" --json conclusion -q .conclusion)
  done
  gh variable delete FLAKY_RATE -R "$REPO"
  echo "c06-flaky: $conclusion"
}

case "${1:-}" in
  main) phase_main ;;
  code-cases) phase_code_cases ;;
  timeout) phase_timeout ;;
  flaky) phase_flaky ;;
  *) echo "usage: $0 main|code-cases|timeout|flaky" >&2; exit 2 ;;
esac
