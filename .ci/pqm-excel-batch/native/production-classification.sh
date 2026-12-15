set -euo pipefail
export NODE_PATH="$RUNNER_TEMP/pqm-documents-playwright/node_modules"
export PQM_CHROMIUM_EXECUTABLE="$(node -p "require('playwright').chromium.executablePath()")"
export PQM_PYTHON="$RUNNER_TEMP/pqm-classification-python/bin/python"
"$PQM_PYTHON" -m pip install --disable-pip-version-check -r requirements.txt 2>&1 | tee ${PQM_GATE_EVIDENCE}/classification-python-setup.log
export PQM_CLASSIFICATION_EVIDENCE="$RUNNER_TEMP/pqm-production-classification"
node validation/production_supplier_classification_browser.cjs 2>&1 | tee ${PQM_GATE_EVIDENCE}/classification-browser.log
grep -Fx 'PASS protocol card key and Registry exact IDs light' ${PQM_GATE_EVIDENCE}/classification-browser.log
grep -Fx 'PASS protocol card key and Registry exact IDs dark' ${PQM_GATE_EVIDENCE}/classification-browser.log
grep -Fx 'PASS Registry type, persist on reload, shared cohort after manual decision, history, cancel' ${PQM_GATE_EVIDENCE}/classification-browser.log
grep -Fx 'PASS Bulk preview, apply, confirmed cancellation and browser page errors' ${PQM_GATE_EVIDENCE}/classification-browser.log
