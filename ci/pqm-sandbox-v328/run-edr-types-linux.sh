#!/usr/bin/env bash
set -Eeuo pipefail
root="$(git rev-parse --show-toplevel)"
gate="$root/ci/pqm-sandbox-v328"
out="$RUNNER_TEMP/pqm-v328-edr-types-evidence"
mkdir -p "$out"
temp="$(mktemp -d "$RUNNER_TEMP/pqm-edr-types.XXXXXXXX")"
fixture=""
cleanup() {
  local status=$?
  trap - EXIT
  local cleanup_status=PASS
  if [[ -n "$fixture" ]]; then
    docker logs "$fixture" > "$out/fixture-server.log" 2>&1 || cleanup_status=FAIL
    docker rm -f "$fixture" > "$out/fixture-removal.log" 2>&1 || cleanup_status=FAIL
  fi
  rm -rf -- "$temp" || cleanup_status=FAIL
  [[ ! -e "$temp" ]] || cleanup_status=FAIL
  printf "%s\n" "$cleanup_status" > "$out/cleanup.txt"
  printf "%s\n" "$status" > "$out/runner-exit.txt"
  (cd "$out"; find . -type f ! -name SHA256SUMS.txt -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS.txt) || status=1
  if [[ "$cleanup_status" != PASS ]]; then status=1; fi
  exit "$status"
}
trap cleanup EXIT
python - "$root" "$out" <<'PY'
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
root, out = map(Path, sys.argv[1:])
scope_path = "ci/pqm-sandbox-v328/edr-addressed.json"
scope = json.loads((root / scope_path).read_bytes())
def git(*args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
candidate = scope["candidate"]
head = git("rev-parse", "HEAD")
assert os.environ["CANDIDATE_SHA"] == candidate
assert os.environ["GITHUB_REPOSITORY"] == scope["repository"]
assert os.environ["GITHUB_REF"] == "refs/heads/" + scope["ci_branch"]
assert os.environ["GITHUB_EVENT_NAME"] == "push"
event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
assert event["created"] is True and not event["deleted"] and event["after"] == head
assert os.environ["GITHUB_WORKFLOW_REF"] == f'{scope["repository"]}/{scope["workflow_path"]}@refs/heads/{scope["ci_branch"]}'
assert os.environ["GITHUB_RUN_ATTEMPT"] == "1" and os.environ["GITHUB_SHA"] == head
assert git("rev-list", "--parents", "-n", "1", head).split() == [head, candidate]
assert git("rev-parse", candidate + "^{tree}") == scope["candidate_tree"]
assert git("rev-parse", "refs/remotes/origin/" + scope["candidate_branch"]) == candidate
prior = scope["prior_harness"]
assert git("rev-parse", "refs/remotes/origin/" + scope["prior_branch"]) == prior
assert git("rev-parse", prior + "^{tree}") == scope["prior_tree"]
assert git("rev-parse", head + ":.github/workflows/release-checks.yml") == scope["stock_blob"]
changed = set(git("diff", "--name-only", candidate, head).splitlines())
assert changed == set(scope["files"]) | {scope_path}, changed
for name, digest in scope["files"].items():
    assert sha256((root / name).read_bytes()).hexdigest() == digest, name
assert git("rev-parse", head + ":ci/pqm-sandbox-v328/core-check.cjs") == scope["test_blob"]
identity = {
    **{k: scope[k] for k in ("candidate", "candidate_tree", "prior_harness", "prior_tree", "test_blob", "stock_blob")},
    "ci_commit": head, "ci_tree": git("rev-parse", head + "^{tree}"),
    "run_id": int(os.environ["GITHUB_RUN_ID"]), "attempt": 1,
    "scenario": "edr-types", "argv": ["node", "core-check.cjs", "--edr-types-only"],
}
(out / "identity.json").write_text(json.dumps(identity, indent=2) + "\n")
PY
mkdir "$temp/source" "$temp/fixture" "$temp/fixture/db"
git archive "$CANDIDATE_SHA" | tar -xf - -C "$temp/source"
(cd "$temp/source"; python "$gate/verify-linux-source.py" "$root" "$CANDIDATE_SHA") | tee "$out/assets-archive.log"
app="pqm-v328-edr-types:app-$GITHUB_RUN_ID"
browser="pqm-v328-edr-types:browser-$GITHUB_RUN_ID"
base="mcr.microsoft.com/playwright:v1.62.1-noble@sha256:dcc5531e97840b9b5e794f2814476b21571c5124a3fca2267d73041f56e7580e"
docker build -t "$app" "$temp/source" 2>&1 | tee "$out/docker-build.log"
docker image inspect --format '{{.Id}}' "$app" > "$out/image-id.txt"
docker run --rm --network none --entrypoint python -v "$gate:/gate:ro" "$app" -B /gate/verify-linux-source.py | tee "$out/assets-image.log"
docker pull "$base" 2>&1 | tee "$out/browser-base-pull.log"
docker build -f "$gate/Dockerfile.playwright" -t "$browser" "$gate" 2>&1 | tee "$out/browser-build.log"
docker image inspect --format '{{.Id}}' "$browser" > "$out/browser-image-id.txt"
docker image inspect --format '{{json .RepoDigests}}' "$base" > "$out/browser-base-digests.json"
state="$temp/fixture"
printf normal > "$state/fault"
fixture="$(docker run -d -i --network none --entrypoint python -v "$gate:/gate:ro" -v "$state:/gate-run" \
  -e PQM_V32_TEMP_ROOT=/gate-run/db -e PQM_V328_TARGETED_MODULES=1 -e PQM_V328_TABLE_ROWS=1 \
  "$app" -B -u /gate/sandbox-fixture.py /gate-run)"
for i in {1..150}; do
  [[ -s "$state/service.json" ]] && break
  [[ "$(docker inspect -f '{{.State.Running}}' "$fixture")" == true ]] || exit 1
  sleep 0.2
done
[[ -s "$state/service.json" ]] || { echo "Fixture readiness timeout" >&2; exit 1; }
docker inspect --format '{{.HostConfig.NetworkMode}}' "$fixture" > "$out/fixture-network.txt"
[[ "$(cat "$out/fixture-network.txt")" == none ]]
docker run --rm --shm-size=1g --network "container:$fixture" \
  -v "$gate:/gate:ro" -v "$state:/gate-run" -v "$out:/evidence" \
  -e PQM_V32_EVIDENCE=/evidence "$browser" node core-check.cjs --edr-types-only 2>&1 | tee "$out/edr-types.log"
