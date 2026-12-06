#!/usr/bin/env bash
set -euo pipefail
harness="$(cd "$(dirname "$0")" && pwd)"
evidence="$PWD/ci-evidence/officer-browser"
tests="$(mktemp -d "$RUNNER_TEMP/pqm-officer-browser.XXXXXX")"
mkdir -p "$evidence" "$tests/evidence"
cp "$harness/addressed/officer/"* "$tests/"
ln -s "$PWD" "$tests/candidate"
export TZ=Europe/Kyiv PQM_EDR_IN_MEMORY=0 PYTHONDONTWRITEBYTECODE=1
status=0
if node "$tests/browser-check.cjs" 2>&1 | tee "$evidence/scenarios.log" &&
    grep -Fxq 'Addressed Playwright scenarios PASS' "$evidence/scenarios.log"; then
    printf 'PASS unified-owner\n' | tee -a "$evidence/stages.txt"
else
    printf 'FAIL unified-owner\n' | tee -a "$evidence/stages.txt"
    status=1
fi
if node "$tests/check-terminology.cjs" 2>&1 | tee "$evidence/terminology.log" &&
    grep -Fq 'light PASS:' "$evidence/terminology.log" &&
    grep -Fq 'dark PASS:' "$evidence/terminology.log"; then
    printf 'PASS terminology-light\nPASS terminology-dark\n' | tee -a "$evidence/stages.txt"
else
    printf 'FAIL terminology\n' | tee -a "$evidence/stages.txt"
    status=1
fi
cp -r "$tests/evidence/." "$evidence/"
exit "$status"
