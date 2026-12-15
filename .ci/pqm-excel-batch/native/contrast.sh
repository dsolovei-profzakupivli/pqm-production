set -euo pipefail
docker run --rm --network none --entrypoint node pqm-ci:tested \
  validation/sandbox_contrast_smoke.cjs 2>&1 | tee ${PQM_GATE_EVIDENCE}/sandbox-contrast.log
