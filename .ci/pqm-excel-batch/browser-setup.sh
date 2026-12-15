set -euo pipefail
npm install --prefix "$RUNNER_TEMP/pqm-documents-playwright" --no-save --no-package-lock --no-audit --no-fund playwright@1.62.1
"$RUNNER_TEMP/pqm-documents-playwright/node_modules/.bin/playwright" install --with-deps chromium
export NODE_PATH="$RUNNER_TEMP/pqm-documents-playwright/node_modules"
export PQM_CHROMIUM_EXECUTABLE="$(node -p "require('playwright').chromium.executablePath()")"
python3 -m venv "$RUNNER_TEMP/pqm-classification-python"
export PQM_PYTHON="$RUNNER_TEMP/pqm-classification-python/bin/python"
"$PQM_PYTHON" -m pip install --disable-pip-version-check -r requirements.txt playwright==1.61.0 2>&1 | tee ${PQM_GATE_EVIDENCE}/browser-python-setup.log
