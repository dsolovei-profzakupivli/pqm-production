#!/usr/bin/env bash
# Prepared execution only. Run on an isolated authorized Linux runner.
set -euo pipefail
product=$(realpath "$1")
tools=$(realpath "$2")
out=$(realpath "$3")
target=03fb2c0a2fd1bec0041bce680c184d3d5cd9abcb
tree=5d32b26ccfa17ead00ec96694e58ef0f0ff99c67
test "$(git -C "$product" rev-parse HEAD)" = "$target"
test "$(git -C "$product" rev-parse 'HEAD^{tree}')" = "$tree"
test "$(git -C "$product" ls-tree -r --name-only HEAD | wc -l)" -eq 1454
suffix=${GITHUB_RUN_ID:?authorized isolated run identity required}
image="pqm-seasonal-product:$suffix"
toolimage="pqm-seasonal-smoke:$suffix"
docker build --tag "$image" "$product" 2>&1 | tee "$out/product-build.log"
docker image inspect "$image" --format '{{.Id}}' > "$out/product-image-id.txt"
docker build --build-arg PRODUCT_IMAGE="$image" -f "$tools/Dockerfile.smoke" --tag "$toolimage" "$tools" 2>&1 | tee "$out/tooling-build.log"
docker image inspect "$toolimage" > "$out/tooling-image-inspect.json"
for mode in production sandbox; do
    mkdir "$out/$mode"
    chmod 0777 "$out/$mode"
    docker run --rm --network none --read-only --cap-drop ALL \
      --security-opt no-new-privileges --user 10001:10001 --shm-size 256m \
      --tmpfs /tmp:rw,nosuid,nodev,size=512m,uid=10001,gid=10001 \
      --tmpfs /var/data:rw,nosuid,nodev,size=128m,uid=10001,gid=10001 \
      --mount "type=bind,source=$out/$mode,target=/evidence" \
      -e EXPECTED_PRODUCT_AS="$target" \
      -e SOURCE_IMAGE_ID="$(cat "$out/product-image-id.txt")" \
      --entrypoint python "$toolimage" -u -B \
      /opt/pqm-seasonal-smoke/runtime-smoke.py --smoke "$mode" \
      2>&1 | tee "$out/$mode/container.log"
done
python3 - "$out" <<'PY'
from pathlib import Path
import sys,json
root=Path(sys.argv[1])
rows=[json.loads((root/mode/('runtime-'+mode+'.json')).read_bytes()) for mode in ['production','sandbox']]
assert all(r['Result']=='PASS_TARGETED_NATIVE_SEASONAL_SMOKE' and r['Commit']=='03fb2c0a2fd1bec0041bce680c184d3d5cd9abcb' and r['Tree']=='5d32b26ccfa17ead00ec96694e58ef0f0ff99c67' and r['UID']==10001 and r['Linux']=='linux' for r in rows)
with(root/'FINAL.json').open('x')as f:json.dump({'Result':'PASS','Scope':'TARGETED_NATIVE_SEASONAL_SMOKE_ONLY','Commit':rows[0]['Commit'],'Tree':rows[0]['Tree'],'Modes':rows,'FullGateRun':False},f,indent=2)
PY
