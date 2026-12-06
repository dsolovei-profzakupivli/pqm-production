#!/usr/bin/env bash
set -Eeuo pipefail
root="$(git rev-parse --show-toplevel)"
gate="$root/ci/pqm-sandbox-v328"
out="$RUNNER_TEMP/pqm-sandbox-evidence"
mkdir -p "$out"
exec > >(tee "$out/run.log") 2>&1
temp="$(mktemp -d "$RUNNER_TEMP/pqm-sandbox-run.XXXXXXXX")"
active=""
cleanup() {
  local status=$?
  trap - EXIT
  if [[ -n "$active" ]]; then
    docker logs "$active" > "$out/service-interrupted.log" 2>&1 || true
    docker rm -f "$active" >/dev/null 2>&1 || true
  fi
  (cd "$out"; find . -type f ! -name SHA256SUMS.txt ! -name run.log -print0 | sort -z | xargs -0 -r sha256sum > SHA256SUMS.txt)
  exit "$status"
}
trap cleanup EXIT
python - "$root" "$out" <<'PY'
import hashlib, json, os, re, subprocess, sys
from pathlib import Path
root, out = map(Path, sys.argv[1:])
gate = root / "ci/pqm-sandbox-v328"
contract = json.loads((gate / "contract.json").read_bytes())
def git(*args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
candidate = os.environ["CANDIDATE_SHA"]
assert re.fullmatch("[a-f0-9]{40}", candidate)
assert os.environ["GITHUB_REPOSITORY"] == contract["repository"]
assert os.environ["GITHUB_REF"] == "refs/heads/" + contract["ci_branch"]
ci = git("rev-parse", "HEAD")
assert ci == os.environ["GITHUB_SHA"]
assert git("rev-parse", "refs/remotes/origin/" + contract["candidate_branch"]) == candidate
assert git("rev-parse", ci + "^") == candidate
assert git("rev-parse", candidate + "^{tree}") == contract["candidate_tree"]
assert git("rev-parse", candidate + "^") == contract["base_commit"]
assert git("rev-parse", contract["base_commit"] + "^{tree}") == contract["base_tree"]
paths = set(git("diff", "--name-only", candidate, ci).splitlines())
assert paths == set(contract["ci_paths"]), paths
for name, value in contract["ci_file_sha256"].items():
    assert hashlib.sha256((root / name).read_bytes()).hexdigest() == value, name
for name, value in {
    "tested-sha": candidate, "tested-tree": contract["candidate_tree"],
    "ci-harness-sha": ci, "ci-harness-tree": git("rev-parse", ci + "^{tree}"),
}.items():
    (out / (name + ".txt")).write_text(value + "\n")
PY

mkdir "$temp/source"
git -c core.autocrlf=false archive "$CANDIDATE_SHA" | tar -xf - -C "$temp/source"
(cd "$temp/source"; python "$gate/verify-linux-source.py" "$root" "$CANDIDATE_SHA") | tee "$out/assets-archive.log"
app_image="pqm-sandbox-v328:tested"
browser_image="pqm-sandbox-v328:browser"
browser_base="mcr.microsoft.com/playwright:v1.62.1-noble@sha256:dcc5531e97840b9b5e794f2814476b21571c5124a3fca2267d73041f56e7580e"
docker build -t "$app_image" "$temp/source" 2>&1 | tee "$out/docker-build.log"
docker image inspect --format '{{.Id}}' "$app_image" > "$out/image-id.txt"
docker run --rm --network none --entrypoint python -v "$gate:/gate:ro" "$app_image" -B /gate/verify-linux-source.py | tee "$out/assets-image.log"
docker pull "$browser_base" 2>&1 | tee "$out/browser-base-pull.log"
docker build -f "$gate/Dockerfile.playwright" -t "$browser_image" "$gate" 2>&1 | tee "$out/browser-build.log"
docker image inspect --format '{{.Id}}' "$browser_image" > "$out/browser-image-id.txt"
docker image inspect --format '{{json .RepoDigests}}' "$browser_base" > "$out/browser-base-digests.json"

start_fixture() {
  local name="$1"
  state="$temp/$name"
  mkdir -p "$state" "$state/db"
  printf normal > "$state/fault"
  active="$(docker run -d -i --network none --entrypoint python -v "$gate:/gate:ro" -v "$state:/gate-run" \
    -e PQM_V32_TEMP_ROOT=/gate-run/db -e PQM_V328_TARGETED_MODULES=1 -e PQM_V328_TABLE_ROWS=1 \
    "$app_image" -B -u /gate/sandbox-fixture.py /gate-run)"
  for i in {1..150}; do
    [[ -s "$state/service.json" ]] && return
    [[ "$(docker inspect -f '{{.State.Running}}' "$active")" == true ]] || { docker logs "$active"; return 1; }
    sleep 0.2
  done
  echo "Fixture readiness timeout" >&2
  return 1
}
stop_fixture() {
  docker logs "$active" > "$out/$1-server.log" 2>&1
  docker rm -f "$active" >/dev/null
  active=""
}
browser() {
  docker run --rm --shm-size=1g --network "container:$active" \
    -v "$gate:/gate:ro" -v "$state:/gate-run" -v "$out:/evidence" \
    -e PQM_V32_EVIDENCE=/evidence "$browser_image" node "$@"
}
rc=0
for phase in core queue-faults queue-geometry browser; do
  start_fixture "$phase"
  case "$phase" in
    core) browser core-check.cjs history static targeted suppliers columns 2>&1 | tee "$out/core.log" || rc=1 ;;
    queue-faults) browser queue-check.cjs faults /app 2>&1 | tee "$out/queue-faults.log" || rc=1 ;;
    queue-geometry) browser queue-check.cjs geometry /app 2>&1 | tee "$out/queue-geometry.log" || rc=1 ;;
    browser) browser browser-contract.cjs 2>&1 | tee "$out/browser.log" || rc=1 ;;
  esac
  stop_fixture "$phase"
done
docker run --rm --network none --entrypoint python -v "$gate:/gate:ro" -e PYTHONPATH=/app -e PQM_EDR_IN_MEMORY=0 \
  "$app_image" -B /gate/officer-check.py 2>&1 | tee "$out/officer.log" || rc=1
PQM_EVIDENCE="$out" PQM_IMAGE="$app_image" python "$gate/run-backlog.py" 2>&1 | tee "$out/backlog.log" || rc=1
python "$gate/check-evidence.py" "$out" 2>&1 | tee "$out/result.log" || rc=1
exit "$rc"
