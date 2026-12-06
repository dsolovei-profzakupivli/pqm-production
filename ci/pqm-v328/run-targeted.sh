#!/usr/bin/env bash
set -euo pipefail

harness="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
mkdir -p ci-evidence/v328
export TZ=Europe/Kyiv
export PYTHONDONTWRITEBYTECODE=1
export PQM_EDR_IN_MEMORY=0
PQM_PYTHON_REAL="${PQM_PYTHON:?missing Python from shared preparation}"
test -x "$PQM_PYTHON_REAL"
test -x "${PQM_CHROMIUM_EXECUTABLE:?missing Chromium from shared preparation}"
test -d "${NODE_PATH:?missing Playwright from shared preparation}"
export PQM_PYTHON_REAL
export PQM_PYTHON="$harness/python-fixture.sh"
export PQM_V328_EVIDENCE="$PWD/ci-evidence/v328/visual"
status=0

run_case() {
    local name="$1"
    shift
    local log="ci-evidence/v328/$name.log"
    if "$@" 2>&1 | tee "$log"; then
        printf 'PASS %s\n' "$name" | tee -a ci-evidence/v328/stages.txt
    else
        printf 'FAIL %s\n' "$name" | tee -a ci-evidence/v328/stages.txt
        status=1
    fi
}

assert_line() {
    local text="$1" name="$2"
    if ! grep -F -- "$text" "ci-evidence/v328/$name.log" >/dev/null; then
        printf 'FAIL marker %s: %s\n' "$name" "$text" | tee -a ci-evidence/v328/stages.txt
        status=1
    fi
}

# The frozen UI test sets 23:00Z on December 5, already December 6 in Kyiv.
export PQM_FIXTURE_KYIV_DATE=2026-12-06
# Use the archived candidate so adapting an old review-statistics oracle does not touch it.
queue_test_root="$(mktemp -d "$RUNNER_TEMP/pqm-queue-review-oracle.XXXXXX")"
git archive HEAD | tar -x -C "$queue_test_root"
"$PQM_PYTHON_REAL" -B "$harness/adapt-queue-oracle.py" "$queue_test_root"
run_case queue-ui node "$queue_test_root/validation/v328_ui_browser.cjs"
assert_line 'EDR_HTTP_TRANSPORT=REAL_LOOPBACK_TCP' queue-ui
assert_line '"label":"protocol cohorts 7/7"' queue-ui
run_case supplier-profiles node validation/v328_ui_browser.cjs --profiles
assert_line 'EDR_HTTP_TRANSPORT=REAL_LOOPBACK_TCP' supplier-profiles
run_case edr-classification node validation/production_supplier_classification_edr_browser.cjs
assert_line 'EDR_CLASSIFICATION_RESULT={"mismatchCount":0,"failures":[]}' edr-classification
run_case addressed node validation/v328_addressed_browser.cjs
assert_line 'PASS passport Bids unavailable, exact numeric Bids and legacy history search' addressed
run_case navigation node validation/v328_final_navigation_browser.cjs
run_case history-back node validation/v328_history_back_browser.cjs
assert_line '"mode":"application"' history-back
assert_line '"mode":"browser"' history-back
run_case history-get node "$harness/history-modes.cjs"
assert_line 'HISTORY_SUPPLIER_AND_DIRECT_GET=PASS' history-get

# The resilience cohort uses December 5 in Kyiv. Reload sets its own fixture date.
export PQM_FIXTURE_KYIV_DATE=2026-12-05
run_case reliability node "$harness/queue-resilience-browser.cjs" faults "$PWD"
assert_line 'QUEUE_RESILIENCE=PASS faults' reliability
run_case both-themes-reload node "$harness/reload.cjs"
assert_line 'EDR_HTTP_TRANSPORT=REAL_LOOPBACK_TCP' both-themes-reload

run_case check-evidence "$PQM_PYTHON_REAL" -B "$harness/check-evidence.py" ci-evidence/v328
exit "$status"
