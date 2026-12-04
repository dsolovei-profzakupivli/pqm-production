#!/usr/bin/env bash
set -euo pipefail

repo=${1:?Supply an isolated Linux clone with the approved commit}
probe=$(realpath "${2:?Supply the accepted tcp-classification-probe.py}")
out=${3:?Supply a new directory for TCP evidence}
commit=a3da8110088a10b128d9e85499bbb1e561f2026f
parent=90c8255ca94d4f2c048a040dc985fa7262e0e006
tree=c0052d3c453ea4b6bd7aa851f5cc31de2311c545
probe_sha=5a9432ca5f3a81be7347924a7899917667442d088f10cc3a19f2008633e8e9b3

test "$(uname -s)" = Linux
test "$(docker info --format '{{.OSType}}')" = linux
test "$(git -C "$repo" rev-parse "$commit^{commit}")" = "$commit"
test "$(git -C "$repo" rev-parse "$commit^@")" = "$parent"
test "$(git -C "$repo" rev-parse "$commit^{tree}")" = "$tree"
printf '%s  %s\n' "$probe_sha" "$probe" | sha256sum -c -

mkdir -- "$out"
printf '%s\n' "commit=$commit" "parent=$parent" "tree=$tree" "probe_sha256=$probe_sha" > "$out/identity.txt"
image="pqm-classification-tcp:${commit:0:12}"
save_evidence() {
  local status=$?
  printf '%s\n' "$status" > "$out/exit-code.txt"
  (cd "$out" && sha256sum -- identity.txt *.log exit-code.txt > SHA256SUMS)
}
trap save_evidence EXIT
git -C "$repo" archive --format=tar "$commit" | docker build --tag "$image" - 2>&1 | tee "$out/build.log"
docker image inspect "$image" --format '{{.Id}}' | tee "$out/image-id.log"
docker run --rm --network none --entrypoint python \
  --mount "type=bind,src=$probe,dst=/tmp/tcp-classification-probe.py,readonly" \
  -e PYTHONPATH=/app/validation/test_runtime:/app -e PQM_TEST_NETWORK_ISOLATION=1 \
  "$image" -B /tmp/tcp-classification-probe.py 2>&1 | tee "$out/tcp.log"
grep -Fx 'Real TCP requests verified 41' "$out/tcp.log"
