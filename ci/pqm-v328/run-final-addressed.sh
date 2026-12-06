#!/usr/bin/env bash
set -euo pipefail

harness="$(cd "$(dirname "$0")" && pwd)"
evidence="$PWD/ci-evidence/final-addressed"
tests="$(mktemp -d "$RUNNER_TEMP/pqm-final-addressed.XXXXXX")"
mkdir -p "$evidence" "$tests"/{static,protocol,reassignment,supplier}
export TZ=Europe/Kyiv
export PQM_EDR_IN_MEMORY=0 PYTHONDONTWRITEBYTECODE=1 PQM_LAB_MODE=browser
export PQM_LAB_PYTHON="$PQM_PYTHON"

for suite in static protocol reassignment supplier; do
    cp "$harness/addressed/$suite/"* "$tests/$suite/"
    mkdir "$tests/$suite/artifacts" "$tests/$suite/synthetic-data"
done
for suite in protocol reassignment supplier; do
    ln -s "$PWD" "$tests/$suite/candidate"
done
mkdir "$tests/static/trial" "$tests/static/baseline"
git archive HEAD | tar -x -C "$tests/static/trial"
git archive 2522350e384138eac396ebcc9bb6464b914960f3 | tar -x -C "$tests/static/baseline"

status=0
run_case() {
    local name="$1" marker="$2"
    shift 2
    if "$@" 2>&1 | tee "$evidence/$name.log" && grep -Fq "$marker" "$evidence/$name.log"; then
        printf 'PASS %s\n' "$name" | tee -a "$evidence/stages.txt"
    else
        printf 'FAIL %s\n' "$name" | tee -a "$evidence/stages.txt"
        status=1
    fi
}

run_case resources 'COMBINED_ADDRESSED=PASS' node "$tests/static/combined-addressed.cjs"
run_case cached-version 'browser/stale-critical-document' node "$tests/static/measure-version.cjs"
run_case protocol-filters 'FILTER_PROTOCOL_PASS 7' node "$tests/protocol/protocol-filter-browser.cjs"
run_case protocol-reassignment 'REASSIGN_DIAGNOSTIC 3' node "$tests/reassignment/reassignment-browser.cjs"
run_case supplier-base 'SUPPLIER_BROWSER=PASS' node "$tests/supplier/supplier-acceptance.cjs"
run_case delayed-toggle 'CONTROLLED_LATE_TOGGLE=PASS' node \
    --require "$harness/addressed/controlled-late-toggle.cjs" validation/production_supplier_classification_edr_browser.cjs

for suite in static protocol reassignment supplier; do
    mkdir -p "$evidence/$suite"
    find "$tests/$suite" -maxdepth 1 -type f \( -name '*.log' -o -name '*.json' \) \
        -exec cp -t "$evidence/$suite" -- {} +
    cp -r "$tests/$suite/artifacts" "$evidence/$suite/"
done
exit "$status"
