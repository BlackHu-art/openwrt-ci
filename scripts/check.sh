#!/usr/bin/env bash
# Run from any directory with Bash 5 and GNU utilities.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
export PYTHONDONTWRITEBYTECODE=1
# Negative tests deliberately produce failing compiler output and step summaries.
unset GITHUB_ENV GITHUB_OUTPUT GITHUB_STEP_SUMMARY
log="$(mktemp)"
trap 'rm -f "$log"' EXIT

run_test() {
  if ! "$@" > "$log" 2>&1; then
    sed 's/^/  | /' "$log" >&2
    return 1
  fi
  printf 'PASS %s\n' "$*"
}

for script in scripts/*.sh tests/*.sh; do
  bash -n "$script"
done
shellcheck -x -P scripts scripts/*.sh tests/*.sh
actionlint
run_test python3 -m unittest discover -s tests -p 'test_*.py'
grep '^Ran ' "$log"
for test_file in tests/*.test.sh; do
  [ "$test_file" != tests/miniupnpd-patches.test.sh ] || continue
  run_test bash "$test_file"
done
