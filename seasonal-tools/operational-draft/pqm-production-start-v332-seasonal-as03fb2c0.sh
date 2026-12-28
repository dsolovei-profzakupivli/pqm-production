#!/bin/sh
set -eu
umask 077
cd /app
if test -f /var/data/.pqm-recovery-hold-v332.json; then
    # No recovery-hold activation is authorized by this cosmetic operation.
    echo 'PQM_STOP recovery hold requires separate owner decision' >&2
    exit 78
fi
exec python -B /etc/secrets/pqm-production-startup-guard-v332-seasonal-as03fb2c0.py "$@"
