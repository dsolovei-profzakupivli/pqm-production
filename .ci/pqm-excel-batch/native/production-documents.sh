set -euo pipefail
node --test validation/application_documents_ui.test.cjs validation/document_check_ui_v329.test.cjs validation/document_partial_selection.test.cjs
"$PQM_PYTHON" -B validation/production_v329/targeted_checks.py --root "$PQM_PRODUCT_ROOT" --out "$RUNNER_TEMP/pqm-production-v329-browser" --browser 2>&1 | tee ${PQM_GATE_EVIDENCE}/production-v329-browser.log
