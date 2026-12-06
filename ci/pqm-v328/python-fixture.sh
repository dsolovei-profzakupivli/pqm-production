#!/usr/bin/env bash
set -euo pipefail
if [[ $# -eq 5 && "$1" == -B && "$2" == -u && "$3" == */validation/edr_classification_browser_fixture.py && "$5" == start-work-queue ]]; then
    exec "$PQM_PYTHON_REAL" -B -u "$(dirname "$0")/fixture-clock.py" "$3" "$4" "$5"
fi
exec "$PQM_PYTHON_REAL" "$@"
