set -euo pipefail
docker run --rm --network none --entrypoint python pqm-ci:tested \
  -B validation/production_contract_checks.py 2>&1 | tee ${PQM_GATE_EVIDENCE}/regression.log
