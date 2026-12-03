#!/usr/bin/env bash
# PREPARED ONLY: invoke on isolated GitHub Linux runner AFTER separate approval.
set -euo pipefail
group=${1:?group}; approved_sha=${2:?approved SHA}; approved_tree=${3:?approved Tree}
out=$(realpath -m "${4:?new evidence directory}")
case "$group" in A|B|C_conflicts|C_actual) ;; *) exit 64;; esac
[[ "$approved_sha" =~ ^[0-9a-f]{40}$ && "$approved_tree" =~ ^[0-9a-f]{40}$ ]]
test "${GITHUB_SHA:?}" = "$approved_sha"
test "$(git rev-parse HEAD)" = "$approved_sha"
test "$(git rev-parse 'HEAD^{tree}')" = "$approved_tree"
test -z "$(git status --porcelain)"
git merge-base --is-ancestor 206dc1c2899972ed26fcdd7d3c51feb52e6b234e HEAD
git diff --exit-code 206dc1c2899972ed26fcdd7d3c51feb52e6b234e HEAD -- . ':(exclude)validation/**' ':(exclude).github/**'
case "$out" in "$(realpath "${RUNNER_TEMP:?}")"/*) ;; *) exit 64;; esac
mkdir -p "$out"
test -z "$(find "$out" -mindepth 1 -maxdepth 1 -print -quit)"
chmod 777 "$out"
image=pqm-v3132-diag; server=pqm-v3132-diag-server; network=pqm-v3132-diag-isolated
context=''; sampler_pid=''; guard_pid=''; server_id=''; client_id=''; network_id=''
collect() {
  set +e
  if test -n "$context"; then
    touch "$out/diagnostic-guard.stop"
    if test -n "$guard_pid"; then
      wait "$guard_pid"; guard_exit=$?
      sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -B validation/v3132_diagnostic_guard.py --output "$out" --expected-sha "$approved_sha" --expected-tree "$approved_tree" --record-exit "$guard_exit" > "$out/guard-exit.log" 2>&1
    fi
    docker run --rm --network "$network" --env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" --mount "type=bind,src=$out,dst=/evidence" "$image" python -B validation/v3132_seal.py --origin "http://$server:18081" --output /evidence > "$out/seal.log" 2>&1
    sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -B validation/v3132_evidence.py --record-final --output "$out" > "$out/collector.log" 2>&1
    touch "$out/sampler.stop" "$out/diagnostic-guard.stop"
    for i in $(seq 1 20); do test -f "$out/external-sampler-result.json" && break; sleep 1; done
  fi
  if test -n "$client_id"; then
    docker logs "$client_id" > "$out/client.log" 2>&1
    docker inspect "$client_id" > "$out/client-after.json" 2>&1
    docker stop --time 10 "$client_id" >/dev/null 2>&1
  fi
  if test -n "$server_id"; then
    docker logs "$server_id" > "$out/server.log" 2>&1
    docker inspect "$server_id" > "$out/container-after.json" 2>&1
    docker stop --time 10 "$server_id" >/dev/null 2>&1
    docker inspect "$server_id" > "$out/container-stopped.json" 2>&1
  fi
  env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -B validation/v3132_diagnostic_report.py --output "$out" --cycles 20 --expected-sha "$approved_sha" --expected-tree "$approved_tree" --run-id "$GITHUB_RUN_ID" --run-attempt "$GITHUB_RUN_ATTEMPT" > "$out/diagnostic-report.log" 2>&1
  verdict=$?
  (cd "$out" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum) > "$out/SHA256SUMS"
  if test -n "$client_id"; then docker rm -f "$client_id" >/dev/null 2>&1; fi
  if test -n "$server_id"; then docker rm -f "$server_id" >/dev/null 2>&1; fi
  if test -n "$network_id"; then docker network rm "$network_id" >/dev/null 2>&1; fi
  return "$verdict"
}
trap 'status=$?; trap - EXIT; collect; final=$?; if test "$status" != 0; then exit "$status"; else exit "$final"; fi' EXIT
git rev-parse HEAD > "$out/tested-sha.txt"
git rev-parse 'HEAD^{tree}' > "$out/tested-tree.txt"
python3 - "$out" <<'PQM_SOURCE'
import sys,json,hashlib,subprocess,os
from pathlib import Path
out=Path(sys.argv[1]);paths=subprocess.check_output(['git','ls-tree','-rz','--name-only','HEAD']).decode().strip('\0').split('\0')
values={p:hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths if not p.startswith(('validation/','.github/'))}
assert len(values)==598
(out/'runtime-sha256.json').write_text(json.dumps(values,indent=2))
(out/'diagnostic-settings.json').write_text(json.dumps({'purpose':'DIAGNOSTIC_ONLY','cycles':20,'census':os.environ.get('PQM_DIAGNOSTIC_CENSUS','1'),'limit':2000000000,'accepted_peak_ceiling':1600000000,'accepted_reserve':400000000,'accepted_growth':67108864},indent=2))
PQM_SOURCE
test "$(docker info --format '{{.CgroupVersion}}')" = 2
docker build -f validation/v3132-resource.Dockerfile -t "$image" . > "$out/build.log" 2>&1
docker run --rm --network none --memory=2000000000 --memory-swap=2000000000 "$image" \
  python -B -m unittest -v validation.test_v3132_verdict validation.test_v3132_identity validation.test_v3132_diagnostics validation.test_v3132_diagnostic_fixes > "$out/unit-container.log" 2>&1
network_id=$(docker network create --internal "$network")
census=()
if test "${PQM_DIAGNOSTIC_CENSUS:-1}" = 1; then census=(--census); fi
server_id=$(docker run -d --name "$server" --cgroupns=private --network "$network" \
  --label "pqm.sha=$approved_sha" --label "pqm.tree=$approved_tree" \
  --label "pqm.run=${GITHUB_RUN_ID:?}" --label "pqm.attempt=${GITHUB_RUN_ATTEMPT:?}" \
  --label "pqm.scenario=$group" --label pqm.diagnostic=true \
  --memory=2000000000 --memory-swap=2000000000 --cpus=1 --pids-limit=128 \
  --mount "type=bind,src=$out,dst=/evidence" "$image" \
  python -u -B validation/v3132_resource_server.py --group "$group" --diagnostics "${census[@]}")
docker inspect "$server" > "$out/container-before.json"
# Context is returned by the actual fresh host attestation, NOT loaded from artifact claims.
context=$(sudo python3 -c 'import sys,json; from pathlib import Path; from validation.v3132_evidence import capture; print(json.dumps(capture(*sys.argv[1:7],Path(sys.argv[7]),Path(sys.argv[8]))))' \
  "$server" "$approved_sha" "$approved_tree" "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" "$group" "$out" "$out/capture-output.txt")
sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -u validation/v3132_cgroup_sampler.py --pid "$(docker inspect -f '{{.State.Pid}}' "$server")" --output "$out" > "$out/external-sampler.log" 2>&1 &
sampler_pid=$!
sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -u validation/v3132_diagnostic_guard.py --output "$out" --expected-sha "$approved_sha" --expected-tree "$approved_tree" > "$out/guard.log" 2>&1 &
guard_pid=$!
docker run --rm --network "$network" --mount "type=bind,src=$out,dst=/evidence" "$image" \
  python -u -B validation/v3131_readiness.py --origin "http://$server:18081" --output /evidence > "$out/readiness.log" 2>&1
sleep 1
test -s "$out/external-cgroup-samples.jsonl"
test -s "$out/diagnostic-watchdog.jsonl"
sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -B validation/v3132_diagnostic_guard.py --output "$out" --expected-sha "$approved_sha" --expected-tree "$approved_tree" --confirm-start > "$out/guard-start.log" 2>&1
client_id=$(docker create --name pqm-v3132-diag-client --network "$network" --mount "type=bind,src=$out,dst=/evidence" "$image" \
  python -u -B validation/v3132_resource_client.py --origin "http://$server:18081" --output /evidence --group "$group" --diagnostics --diagnostic-cycles 20)
docker start pqm-v3132-diag-client
stop_seen=''
while test "$(docker inspect -f '{{.State.Running}}' "$client_id")" = true; do
  if ! test -f "$out/diagnostic-stop.json"; then
    if ! kill -0 "$guard_pid" 2>/dev/null || ! sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 -B validation/v3132_diagnostic_guard.py --output "$out" --expected-sha "$approved_sha" --expected-tree "$approved_tree" --check-health >> "$out/guard-health.log" 2>&1; then
      env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" python3 - "$out" <<'PQM_LOST'
import json,sys,os
from pathlib import Path
from validation.v3132_diagnostic_guard import stop_request
folder=Path(sys.argv[1])
if not (folder/'diagnostic-stop.json').exists():stop_request(folder,json.loads(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT']),'watchdog parent/heartbeat lost')
PQM_LOST
    fi
  fi
  if test -f "$out/diagnostic-stop.json"; then
    if test -z "$stop_seen"; then stop_seen=$SECONDS; fi
    if test "$((SECONDS-stop_seen))" -ge 60; then
      sudo env "PQM_RESOURCE_EXPECTED_CONTEXT=$context" "PQM_DIAGNOSTIC_OUTPUT=$out" python3 - <<'PQM_STOP'
import os,json,subprocess
from validation.v3132_diagnostic_guard import attest
from validation.v3132_evidence import sample
ctx=json.loads(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT']);attest(ctx)
from pathlib import Path
Path(os.environ['PQM_DIAGNOSTIC_OUTPUT'],'watchdog-emergency-final.json').write_text(json.dumps(sample(ctx,'external',folder=Path(os.environ['PQM_DIAGNOSTIC_OUTPUT']))))
subprocess.run(['docker','stop','--time','10',ctx['container_id']],check=True)
PQM_STOP
      break
    fi
  fi
  sleep .25
done
test "$(docker wait "$client_id")" = 0
