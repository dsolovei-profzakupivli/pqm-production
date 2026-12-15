set -euo pipefail
docker run --rm --network none --entrypoint node pqm-ci:tested \
  validation/amcu_poll_smoke.cjs 2>&1 | tee ${PQM_GATE_EVIDENCE}/amcu-ui.log
