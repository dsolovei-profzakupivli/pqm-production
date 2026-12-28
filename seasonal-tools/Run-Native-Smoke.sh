#!/usr/bin/env bash
set -euo pipefail
product=$(realpath "$1")
tools=$(realpath "$2")
out=$(realpath "$3")
target=03fb2c0a2fd1bec0041bce680c184d3d5cd9abcb
tree=5d32b26ccfa17ead00ec96694e58ef0f0ff99c67
test "$(git -C "$product" rev-parse HEAD)" = "$target"
test "$(git -C "$product" rev-parse 'HEAD^{tree}')" = "$tree"
test "$(git -C "$product" ls-tree -r --name-only HEAD | wc -l)" -eq 1454
suffix=${GITHUB_RUN_ID:?one authorized native cycle required}
image="pqm-seasonal-product:$suffix"
toolimage="pqm-seasonal-entry:$suffix"
name="pqm-seasonal-entry-$suffix"
work=$(mktemp -d "${RUNNER_TEMP:?}/pqm-entry-$suffix-XXXXXX")
mounted=0
cleanup() {
  status=$?
  trap - EXIT
  docker logs "$name" > "$out/actual-entry.log" 2>&1 || true
  docker inspect "$name" > "$out/container-inspect.json" 2>/dev/null || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  if test "$mounted" -eq 1; then sudo umount "$work/mnt"; fi
  case "$work" in "$RUNNER_TEMP"/pqm-entry-"$suffix"-*) sudo rm -rf -- "$work";; *) exit 92;; esac
  exit "$status"
}
trap cleanup EXIT
docker build --tag "$image" "$product" 2>&1 | tee "$out/product-build.log"
docker image inspect "$image" --format '{{.Id}}' > "$out/product-image-id.txt"
docker build --build-arg PRODUCT_IMAGE="$image" -f "$tools/Dockerfile.smoke" --tag "$toolimage" "$tools" 2>&1 | tee "$out/tooling-build.log"
# An isolated empty ext4 filesystem gives the unchanged guard its real /data mount root.
truncate -s 128M "$work/synthetic.ext4"
mkfs.ext4 -q -F "$work/synthetic.ext4"
mkdir "$work/mnt"
sudo mount -o loop "$work/synthetic.ext4" "$work/mnt"
mounted=1
sudo mkdir "$work/mnt/data"
sudo chown 10001:10001 "$work/mnt/data"
sudo chmod 0700 "$work/mnt/data"
findmnt --json "$work/mnt" > "$out/isolated-filesystem.json"
chmod 0777 "$out"
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 10001:10001 \
  --tmpfs /tmp:rw,nosuid,nodev,size=128m,uid=10001,gid=10001 \
  --mount "type=bind,source=$work/mnt/data,target=/var/data" \
  --mount "type=bind,source=$out,target=/evidence" \
  --entrypoint python "$toolimage" -u -B /opt/pqm-seasonal-entry/Prepare-Entry-Fixture.py \
  --data /var/data --schema /opt/pqm-seasonal-entry/SCHEMA-ONLY-FIXTURE.json \
  --receipt /opt/pqm-seasonal-entry/NORMAL-RECEIPT.EXACT.json \
  --udf-source /app/edr_sync_v2.py --ops /etc/secrets --out /evidence/FIXTURE-PASS.json \
  2>&1 | tee "$out/fixture.log"
docker run --detach --name "$name" --network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 10001:10001 \
  --tmpfs /tmp:rw,nosuid,nodev,size=128m,uid=10001,gid=10001 \
  --mount "type=bind,source=$work/mnt/data,target=/var/data" \
  --mount "type=bind,source=$out,target=/evidence" \
  --env-file "$tools/SYNTHETIC-ENTRY.env" \
  --entrypoint /bin/sh "$toolimage" /etc/secrets/pqm-production-start-v332-seasonal-as03fb2c0.sh \
  > "$out/container-id.txt"
docker exec "$name" python -u -B /opt/pqm-seasonal-entry/Observe-Entrypoint.py 2>&1 | tee "$out/observer.log"
docker logs "$name" > "$out/actual-entry.log" 2>&1
docker inspect "$name" > "$out/container-inspect.json"
python3 "$tools/Read-Entry-Result.py" "$out" "$tools"
