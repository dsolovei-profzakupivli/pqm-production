"""Reproduce and verify the pinned Production trees in a private Git object store."""
import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PREFIX = "ci/pqm-v328-addressed-startup/"
ADDITIONS = {
    ".github/workflows/pqm-v328-production-addressed-startup-linux.yml",
    *(PREFIX + name for name in ("browser.cjs", "fixture.py", "prepare.py", "trees.json", "final.patch", "pre-bindResize.patch")),
}


def check(value, message):
    if not value:
        raise ValueError(message)


def git_oids(raw, count, label):
    """Parse an exact SHA-1 field count, allowing Git line-ending whitespace."""
    try:
        fields = raw.decode("ascii").split()
    except UnicodeDecodeError as error:
        raise ValueError(f"{label}: non-ASCII Git identity") from error
    check(len(fields) == count and all(
        len(value) == 40 and all(char in "0123456789abcdef" for char in value)
        for value in fields
    ), f"{label}: expected {count} full lowercase SHA-1 fields")
    return fields


def entries(git, tree):
    result = {}
    for row in git("ls-tree", "-rz", tree).split(b"\0"):
        if row:
            metadata, name = row.split(b"\t", 1)
            result[name.decode()] = metadata.decode().split()
    return result


def product_tree(git, full, layer):
    paths = {}
    for name, item in full.items():
        if name not in layer:
            paths[name] = item
    paths.update({name: row["product"] for name, row in layer.items() if row["product"] is not None})
    folders = {}
    for name, item in paths.items():
        current = folders
        *parents, leaf = name.split("/")
        for folder in parents:
            current = current.setdefault(folder, {})
        current[leaf] = item

    def write_level(level):
        rows = []
        for name, item in level.items():
            value = ["040000", "tree", write_level(item)] if isinstance(item, dict) else item
            rows.append((" ".join(value) + "\t" + name).encode())
        return git_oids(git("mktree", "-z", "--missing", stdin=b"\0".join(rows) + b"\0"), 1, "Product tree")[0]

    return write_level(folders)


def changed(left, right):
    return {name for name in left.keys() | right.keys() if left.get(name) != right.get(name)}


def verify_files(folder, expected):
    found = {file.relative_to(folder).as_posix() for file in folder.rglob("*") if file.is_file() or file.is_symlink()}
    check(found == set(expected), f"Snapshot file inventory differs in {folder.name}")
    for name, (mode, kind, oid) in expected.items():
        file = folder / name
        check(kind == "blob" and mode in {"100644", "100755"} and not file.is_symlink(), f"Unexpected type for {name}")
        raw = file.read_bytes()
        actual = sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        check(actual == oid, f"Snapshot bytes differ in {folder.name}/{name}")
        if os.name != "nt":
            check(bool(file.stat().st_mode & 0o100) == (mode == "100755"), f"File mode differs for {name}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("repository", type=Path)
    parser.add_argument("output", type=Path, help="New directory for source snapshots")
    parser.add_argument("--evidence", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--local-overlay", type=Path)
    mode.add_argument("--carrier", help="Full SHA of the new CI-only commit")
    mode.add_argument("--recheck", action="store_true")
    parser.add_argument("--tree-only", action="store_true", help="Local proof from a portable tree store with no historical commit")
    args = parser.parse_args()
    if args.tree_only and not args.local_overlay:
        parser.error("--tree-only requires --local-overlay")
    cfg = json.loads((HERE / "trees.json").read_text(encoding="utf-8-sig"))
    args.evidence.mkdir(parents=True, exist_ok=True)
    stamp = args.evidence / ("post-snapshot.json" if args.recheck else "identity.json")
    result = {"status": "BLOCKED"}
    try:
        build(args, cfg, result)
        result["status"] = "PASS"
    except ValueError as error:
        result.update(status="FAIL", reason=str(error))
        raise
    except Exception as error:
        result["reason"] = str(error)
        raise
    finally:
        stamp.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def build(args, cfg, result):
    if args.recheck:
        expected = json.loads((args.evidence / "snapshot-index.json").read_text(encoding="utf-8"))
        for label, indexed in expected.items():
            verify_files(args.output / label, indexed)
        result["verified"] = sorted(expected)
        return

    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    origin = subprocess.check_output(
        ["git", "-C", str(args.repository), "rev-parse", "--path-format=absolute", "--git-path", "objects"], env=env
    ).decode().strip()
    with tempfile.TemporaryDirectory(prefix="pqm-startup-verify-") as temp:
        repo = Path(temp) / "audit.git"
        subprocess.run(["git", "init", "--bare", "-q", str(repo)], env=env, check=True)
        (repo / "objects/info/alternates").write_bytes((Path(origin).as_posix() + "\n").encode())
        env["GIT_INDEX_FILE"] = str(Path(temp) / "index")
        command = ["git", f"--git-dir={repo}", "-c", "core.autocrlf=false"]

        def git(*arguments, stdin=None):
            return subprocess.check_output([*command, *map(str, arguments)], input=stdin, env=env)

        base = cfg["baseCommit"]
        baseline = cfg["variants"]["base"]["fullTree"]
        final = cfg["variants"]["final"]["fullTree"]
        if not args.tree_only:
            check(git_oids(git("show", "-s", "--format=%H %T %P", base), 3, "Historical base")
                  == [base, baseline, cfg["baseParent"]], "Historical base identity mismatch")
        result.update(baseCommit=base, baseCommitVerified=not args.tree_only, variants={}, protectedFiles=len(cfg["ciLayer"]))
        original = entries(git, baseline)
        layer = {row["path"]: row for row in cfg["ciLayer"]}
        check(len(layer) == 14, "Protected Production CI path count differs")
        args.output.mkdir(parents=True, exist_ok=True)
        index = {}
        for label, record in cfg["variants"].items():
            git("read-tree", baseline)
            if record["patch"]:
                patch = HERE / record["patch"]
                check(sha256(patch.read_bytes()).hexdigest() == record["patchSha256"], f"{label} patch SHA-256 differs")
                git("apply", "--cached", "--check", patch)
                git("apply", "--cached", patch)
            tree = git_oids(git("write-tree"), 1, "Variant tree")[0]
            check(tree == record["fullTree"], f"{label} full tree differs")
            full = entries(git, tree)
            check(changed(original, full) == set(record["changed"]), f"{label} changed paths differ")
            check(all(full.get(path) == row["full"] for path, row in layer.items()), f"{label} protected test/CI paths differ")
            product = product_tree(git, full, layer)
            check(product == record["productTree"], f"{label} product tree differs")
            index[label] = full
            result["variants"][label] = {"tree": tree, "productTree": product, "changedPaths": record["changed"]}

        if args.carrier:
            check(len(args.carrier) == 40 and all(c in "0123456789abcdef" for c in args.carrier), "Invalid carrier SHA")
            ref = git_oids(subprocess.check_output(["git", "-C", str(args.repository), "rev-parse", "HEAD"], env=env), 1, "Checkout HEAD")[0]
            check(ref == args.carrier, "Checkout HEAD differs from the Actions event")
            commit, carrier_tree, parent = git_oids(git("show", "-s", "--format=%H %T %P", args.carrier), 3, "CI carrier")
            parent_tree, grandparent = git_oids(git("show", "-s", "--format=%T %P", parent), 2, "Product parent")
            check(commit == args.carrier and parent_tree == final and grandparent == base, "CI commit ancestry differs")
        else:
            overlay = args.local_overlay.resolve(strict=True)
            found = {file.relative_to(overlay).as_posix() for file in overlay.rglob("*") if file.is_file()}
            check(found == ADDITIONS, "Unexpected local CI overlay files")
            git("read-tree", final)
            for name in sorted(found):
                blob = git_oids(git("hash-object", "-w", "--no-filters", overlay / name), 1, "Overlay blob")[0]
                git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
            carrier_tree = git_oids(git("write-tree"), 1, "CI overlay tree")[0]
            commit = parent = None
        result.update(carrierCommit=commit, candidateCommit=parent, carrierTree=carrier_tree, addedPaths=sorted(ADDITIONS))
        carrier = entries(git, carrier_tree)
        check(changed(index["final"], carrier) == ADDITIONS and not (ADDITIONS & index["final"].keys()), "CI carrier changes protected files")
        check(all(carrier[name][:2] == ["100644", "blob"] for name in ADDITIONS), "Unexpected CI file modes")
        for label, indexed in index.items():
            target = args.output / label
            target.mkdir()
            tree = cfg["variants"][label]["fullTree"]
            with subprocess.Popen([*command, "archive", "--format=tar", tree], env=env, stdout=subprocess.PIPE) as archive:
                with tarfile.open(fileobj=archive.stdout, mode="r|") as stream:
                    stream.extractall(target, filter="data")
                if archive.wait():
                    raise RuntimeError(f"Failed to export {label}")
            verify_files(target, indexed)
        (args.evidence / "snapshot-index.json").write_text(json.dumps(index), encoding="utf-8")


if __name__ == "__main__":
    main()
