set -euo pipefail
docker run --rm --network none --entrypoint node \
  -e PQM_PYTHON=python3 pqm-ci:tested \
  --test scripts/pqm-google-writer/sandbox-append-daily-cycle.test.cjs \
  scripts/pqm-google-writer/sandbox-controlled-apply.test.cjs \
  scripts/pqm-google-writer/sandbox-guard-profiler.test.cjs \
  scripts/pqm-google-writer/sandbox-preview-audit.test.cjs \
  scripts/pqm-google-writer/sandbox-full-apply.test.cjs \
  scripts/pqm-google-writer/sandbox-expanded-change-audit.test.cjs \
  2>&1 | tee ${PQM_GATE_EVIDENCE}/daily-sync.log
