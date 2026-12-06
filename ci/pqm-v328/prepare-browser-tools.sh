#!/usr/bin/env bash
set -euo pipefail

playwright_dir="$RUNNER_TEMP/pqm-documents-playwright"
venv="$RUNNER_TEMP/pqm-classification-python"
npm install --prefix "$playwright_dir" --no-save --no-package-lock --no-audit --no-fund playwright@1.62.1
"$playwright_dir/node_modules/.bin/playwright" install --with-deps chromium
python3 -m venv "$venv"
"$venv/bin/python" -m pip install --disable-pip-version-check -r requirements.txt
"$venv/bin/python" -m pip check

export NODE_PATH="$playwright_dir/node_modules"
chromium="$(node -p "require('playwright').chromium.executablePath()")"
test -x "$chromium"
test -x "$venv/bin/python"
{
    printf 'NODE_PATH=%s\n' "$NODE_PATH"
    printf 'PQM_CHROMIUM_EXECUTABLE=%s\n' "$chromium"
    printf 'PQM_PYTHON=%s\n' "$venv/bin/python"
} >> "$GITHUB_ENV"
