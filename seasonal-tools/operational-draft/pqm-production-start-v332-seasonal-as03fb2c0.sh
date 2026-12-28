#!/bin/sh
set -eu
umask 077
cd /app
if test -f /var/data/.pqm-recovery-hold-v332.json; then
    echo 'PQM_STOP recovery hold requires separate owner decision' >&2
    exit 78
fi
python -B /etc/secrets/pqm-production-startup-guard-v332-seasonal-as03fb2c0.py
exec python -B /app/server.py
