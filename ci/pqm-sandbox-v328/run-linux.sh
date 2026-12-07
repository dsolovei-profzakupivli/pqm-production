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
from urllib.request import Request, urlopen
root, out = map(Path, sys.argv[1:])
gate = root / "ci/pqm-sandbox-v328"
contract = json.loads((gate / "contract.json").read_bytes())
def git(*args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
candidate = os.environ["CANDIDATE_SHA"]
assert re.fullmatch("[a-f0-9]{40}", candidate) and candidate == contract["candidate_sha"]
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

stock = contract["stock"]
def github(path):
    request = Request("https://api.github.com/repos/" + contract["repository"] + "/actions/" + path,
                      headers={"Authorization": "Bearer " + os.environ["PQM_ACTIONS_READ_TOKEN"],
                               "Accept": "application/vnd.github+json"})
    with urlopen(request, timeout=30) as response:
        return json.load(response)
run = github(f"runs/{stock['run_id']}")
assert (run["id"], run["workflow_id"], run["run_attempt"], run["head_sha"]) == (
    stock["run_id"], stock["workflow_id"], stock["attempt"], candidate)
assert run["repository"]["full_name"] == contract["repository"] and run["head_branch"] == contract["candidate_branch"]
assert (run["event"], run["status"], run["conclusion"]) == ("workflow_dispatch", "completed", "success")
jobs = github(f"runs/{stock['run_id']}/attempts/{stock['attempt']}/jobs")["jobs"]
[job] = [job for job in jobs if job["id"] == stock["job_id"]]
assert (job["name"], job["conclusion"]) == ("Container release gate", "success")
assert set(stock["required_steps"]) <= {step["name"] for step in job["steps"] if step["conclusion"] == "success"}
(out / "stock-gate.json").write_text(json.dumps({
    "run_id": run["id"], "run_attempt": run["run_attempt"], "job_id": job["id"], "conclusion": run["conclusion"],
    "candidate_sha": candidate, "candidate_tree": contract["candidate_tree"]
}, indent=2) + "\n")
PY
unset PQM_ACTIONS_READ_TOKEN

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
  mkdir -p "$state" "$state/db" || return 1
  printf normal > "$state/fault" || return 1
  active=""
  active="$(docker run -d -i --network none --entrypoint python -v "$gate:/gate:ro" -v "$state:/gate-run" \
    -e PQM_V32_TEMP_ROOT=/gate-run/db -e PQM_V328_TARGETED_MODULES=1 -e PQM_V328_TABLE_ROWS=1 \
    "$app_image" -B -u /gate/sandbox-fixture.py /gate-run)" || return 1
  for i in {1..150}; do
    [[ -s "$state/service.json" ]] && return
    [[ "$(docker inspect -f '{{.State.Running}}' "$active")" == true ]] || { docker logs "$active"; return 1; }
    sleep 0.2
  done
  echo "Fixture readiness timeout" >&2
  return 1
}
stop_fixture() {
  local status=0
  docker logs "$active" > "$out/$1-server.log" 2>&1 || status=1
  docker rm -f "$active" >/dev/null || status=1
  active=""
  return "$status"
}
browser() {
  docker run --rm --shm-size=1g --network "container:$active" \
    -v "$gate:/gate:ro" -v "$state:/gate-run" -v "$out:/evidence" \
    -e PQM_V32_EVIDENCE=/evidence "$browser_image" node "$@"
}
rc=0
record_phase() {
  printf '%s\t%s\n' "$1" "$2" >> "$out/phases.tsv"
}
for phase in core queue-faults queue-geometry browser; do
  if ! start_fixture "$phase" >"$out/$phase-start.log" 2>&1; then
    record_phase "$phase" BLOCKED
    rc=1
  else
    phase_rc=0
    case "$phase" in
      core) browser core-check.cjs 2>&1 | tee "$out/core.log" || phase_rc=1 ;;
      queue-faults) browser queue-check.cjs faults /app 2>&1 | tee "$out/queue-faults.log" || phase_rc=1 ;;
      queue-geometry) browser queue-check.cjs geometry /app 2>&1 | tee "$out/queue-geometry.log" || phase_rc=1 ;;
      browser) browser browser-contract.cjs 2>&1 | tee "$out/browser.log" || phase_rc=1 ;;
    esac
    if ((phase_rc)); then record_phase "$phase" FAIL; rc=1; else record_phase "$phase" PASS; fi
  fi
  if [[ -n "$active" ]]; then
    if stop_fixture "$phase"; then record_phase "$phase-cleanup" PASS
    else record_phase "$phase-cleanup" FAIL; rc=1
    fi
  else
    record_phase "$phase-cleanup" BLOCKED
  fi
done
if docker run --rm --network none --entrypoint python -v "$gate:/gate:ro" -e PYTHONPATH=/app -e PQM_EDR_IN_MEMORY=0 \
  "$app_image" -B /gate/officer-check.py 2>&1 | tee "$out/officer.log"; then
  record_phase officer PASS
else
  record_phase officer FAIL
  rc=1
fi
if PQM_EVIDENCE="$out" PQM_IMAGE="$app_image" python "$gate/run-backlog.py" 2>&1 | tee "$out/backlog.log"; then
  record_phase backlog PASS
else
  record_phase backlog FAIL
  rc=1
fi
python "$gate/check-evidence.py" "$out" 2>&1 | tee "$out/result.log" || rc=1
exit "$rc"
