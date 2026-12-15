set -euo pipefail
docker run --rm --network none --entrypoint python pqm-ci:tested \
  -B validation/production_release_gate_v329.py 2>&1 | tee ${PQM_GATE_EVIDENCE}/container-gate.log
