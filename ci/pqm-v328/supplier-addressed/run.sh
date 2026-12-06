#!/usr/bin/env bash
set -euo pipefail
harness="$PWD/ci/pqm-v328/supplier-addressed"
evidence="$PWD/supplier-addressed-evidence"
source="$RUNNER_TEMP/pqm-supplier-candidate"
baseline_dir="$RUNNER_TEMP/pqm-supplier-pinned"
tools_dir="$RUNNER_TEMP/pqm-supplier-tools"
venv="$RUNNER_TEMP/pqm-supplier-venv"
base=11422fec5107539e1443a0caeed673d261ebfe02
candidate=81783247864a63a7a2c61a877dce7fbdda5bcc9f
previous_ci=1d62b8ef7b238e1f6dbc59bc3b665af3e44c03d8
supplier_prefix=ci/pqm-v328/addressed/supplier
mkdir -p "$evidence"

verify() {
    test "$GITHUB_REPOSITORY" = dsolovei-profzakupivli/pqm-production
    test "$GITHUB_REF" = refs/heads/release-checks/v32.8-2fc4165e-supplier-addressed
    test "$GITHUB_RUN_ATTEMPT" = 1
    test "$(git rev-parse HEAD)" = "$GITHUB_SHA"
    test "$(git rev-parse HEAD^)" = "$previous_ci"
    test "$(git rev-parse HEAD^^)" = "$candidate"
    test "$(git rev-parse "$candidate^")" = "$base"
    test "$(git rev-parse "$base^{tree}")" = 5c369043e14c2ae8547a271b8e0b235254e5e652
    test "$(git rev-parse "$candidate^{tree}")" = 2fc4165ee9307d58fc669072a11c3577a07c398a
    test "$(git rev-parse "$previous_ci^{tree}")" = 06cb3d8851cc2310135f61e5cf474dbf3992472c
    git rev-parse "$candidate" > "$evidence/tested-sha.txt"
    git rev-parse "$candidate^{tree}" > "$evidence/tested-tree.txt"
    git rev-parse HEAD > "$evidence/ci-harness-sha.txt"
    git rev-parse 'HEAD^{tree}' > "$evidence/ci-harness-tree.txt"
    git diff --name-only "$base" "$candidate" > "$evidence/test-only-paths.txt"
    diff -u "$harness/approved-test-paths.txt" "$evidence/test-only-paths.txt"
    git diff --name-only "$previous_ci" HEAD > "$evidence/addressed-ci-paths.txt"
    diff -u "$harness/addressed-ci-paths.txt" "$evidence/addressed-ci-paths.txt"
    mkdir "$source" "$baseline_dir"
    git archive "$candidate" | tar -x -C "$source"
    for name in supplier-acceptance.cjs supplier-fixture.py; do
        git show "$previous_ci:$supplier_prefix/$name" > "$baseline_dir/$name"
        test "$(git hash-object "$baseline_dir/$name")" = "$(git rev-parse "HEAD:$supplier_prefix/$name")"
    done
    test "$(git hash-object "$baseline_dir/supplier-acceptance.cjs")" = 0aad5a671ed1369632e287ebcecb5f445f3062d9
    (cd "$baseline_dir" && sha256sum supplier-acceptance.cjs supplier-fixture.py) > "$evidence/pinned-test-and-fixture.sha256"
    (cd "$source" && python3 "$harness/../verify-linux-source.py" --image) | tee "$evidence/assets.log"
    echo 'PRODUCT_PATHS_AND_ORIGINAL_FIXTURE=PASS'
}

setup() {
    npm install --prefix "$tools_dir" --no-save --no-package-lock --no-audit --no-fund playwright@1.62.1 playwright-core@1.62.1
    "$tools_dir/node_modules/.bin/playwright" install --with-deps chromium
    python3.12 -m venv "$venv"
    "$venv/bin/python" -m pip install --disable-pip-version-check -r "$harness/requirements-pinned.txt"
    "$venv/bin/python" -m pip check
    export NODE_PATH="$tools_dir/node_modules"
    chromium="$(node -p "require('playwright').chromium.executablePath()")"
    test -x "$chromium"
    browser_version="$("$chromium" --version)"
    printf "%s\n" "$browser_version" | grep -Eq '(^|[[:space:]])151[.]0[.]7922[.]34([[:space:]]|$)'
    {
        printf 'runner_image=%s\n' "${ImageVersion:-unknown}"
        node --version
        "$venv/bin/python" --version
        "$venv/bin/python" -m pip freeze
        printf '%s\n' "$browser_version"
        node -p "require('playwright/package.json').version"
        node -p "require('playwright-core/package.json').version"
    } | tee "$evidence/environment.txt"
}

run_case() {
    local name="$1" input="$2" work status=0
    work="$(mktemp -d "$RUNNER_TEMP/pqm-supplier-$name.XXXXXX")"
    mkdir "$evidence/$name" "$work/artifacts" "$work/synthetic-data"
    ln -s "$source" "$work/candidate"
    cp "$input" "$work/supplier-acceptance.cjs"
    cp "$baseline_dir/supplier-fixture.py" "$work/"
    export PQM_SUPPLIER_TRACE="$evidence/$name/scroll.ndjson"
    node --require "$harness/observe.cjs" "$work/supplier-acceptance.cjs" 2>&1 | tee "$evidence/$name/browser.log" || status=$?
    if [[ -f "$work/supplier-http.log" ]]; then
        cp "$work/supplier-http.log" "$evidence/$name/"
    fi
    cp -r "$work/artifacts" "$evidence/$name/"
    return "$status"
}

trials() {
    export NODE_PATH="$tools_dir/node_modules" PQM_PYTHON="$venv/bin/python"
    export PQM_CHROMIUM_EXECUTABLE="$(node -p "require('playwright').chromium.executablePath()")"
    export TZ=Europe/Kyiv PQM_EDR_IN_MEMORY=0 PYTHONDONTWRITEBYTECODE=1 PQM_LAB_MODE=browser
    export PQM_LAB_PYTHON="$PQM_PYTHON"
    local input="$baseline_dir/supplier-acceptance.cjs" status=0 classification
    local -a flags=()
    run_case baseline "$input" || status=$?
    classification="$(python3 "$harness/assess.py" classify "$evidence/baseline" "$status")"
    printf 'classification=%s\nbaseline_exit=%s\n' "$classification" "$status" | tee "$evidence/diagnosis.txt"
    case "$classification" in
        confirmed_test_unscoped_keyboard|confirmed_test_global_selector)
            python3 "$harness/assess.py" adapt "$input" "$evidence/supplier-acceptance-addressed.cjs" "$evidence/test-only.patch"
            input="$evidence/supplier-acceptance-addressed.cjs"
            flags=(--scoped)
            ;;
        baseline_pass_cause_unconfirmed) ;;
        *) echo 'SUPPLIER_ADDRESSED=STOP'; return 1 ;;
    esac
    for attempt in 1 2 3; do
        run_case "trial-$attempt" "$input"
        python3 "$harness/assess.py" verify "$evidence/trial-$attempt" "${flags[@]}"
        printf 'PASS supplier-base trial %s, light+dark\n' "$attempt" | tee -a "$evidence/trials.txt"
    done
    if [[ "$classification" = baseline_pass_cause_unconfirmed ]]; then
        printf 'SUPPLIER_ADDRESSED=PASS_3_OF_3_CAUSE_UNCONFIRMED\nconsolidated_go_eligible=false\n' | tee -a "$evidence/diagnosis.txt"
    else
        printf 'SUPPLIER_ADDRESSED=PASS_3_OF_3_TEST_CAUSE_CONFIRMED\nconsolidated_go_eligible=true\n' | tee -a "$evidence/diagnosis.txt"
    fi
}

case "$1" in
    verify) verify ;;
    setup) setup ;;
    trials) trials ;;
    *) exit 2 ;;
esac
