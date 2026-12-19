"""Service-only verification. No Git writes, network calls or product tests."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import os
import zipfile


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def safe(root, name):
    p = PurePosixPath(name)
    check(isinstance(name, str) and p.as_posix() == name and not p.is_absolute()
          and all(x not in ('', '.', '..') for x in name.split('/'))
          and '\\' not in name and ':' not in name, 'UNSAFE_PATH')
    target = Path(root).joinpath(*p.parts)
    check(not any(q.is_symlink() for q in [target, *target.parents]), 'SYMLINK')
    check(target.resolve().is_relative_to(Path(root).resolve()), 'PATH_ESCAPE')
    return target


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()


def tree(entries):
    root = {}
    seen = set()
    for e in entries:
        safe(Path.cwd(), e['path'])
        check(e['path'] not in seen, 'DUPLICATE_TREE_PATH')
        seen.add(e['path'])
        node = root
        parts = e['path'].split('/')
        for part in parts[:-1]:
            node = node.setdefault(part, {})
            check(isinstance(node, dict), 'TREE_FILE_COLLISION')
        check(parts[-1] not in node, 'TREE_DIRECTORY_COLLISION')
        check(e['mode'] in ('100644', '100755'), 'UNSUPPORTED_MODE')
        node[parts[-1]] = (e['mode'], e['oid'])
    def build(node):
        raw = b''
        for name, value in sorted(node.items(), key=lambda row: row[0].encode() + (b'/' if isinstance(row[1], dict) else b'')):
            mode, oid = ('40000', build(value)) if isinstance(value, dict) else value
            raw += mode.encode() + b' ' + name.encode() + b'\0' + bytes.fromhex(oid)
        return hashlib.sha1(b'tree ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    return build(root)


def parts(root, manifest):
    rows = manifest['parts']
    check(rows and [r['index'] for r in rows] == list(range(len(rows))), 'PART_ORDER')
    names = [r['path'] for r in rows]
    check(len(names) == len(set(names)), 'DUPLICATE_PART')
    check(names == [f'complete/part-{i:03d}.bin' for i in range(len(rows))], 'PART_NAMES')
    actual = {p.relative_to(root).as_posix() for p in Path(root).rglob('*') if p.is_file() or p.is_symlink()}
    check(actual == set(names), 'MISSING_OR_EXTRA_PARTS')
    check(sum(r['bytes'] for r in rows) == manifest['archive']['bytes'], 'PART_TOTAL_SIZE')
    for r in rows:
        p = safe(root, r['path'])
        check(0 < r['bytes'] <= manifest['partLimitBytes'], 'PART_SIZE_LIMIT')
        check(p.stat().st_size == r['bytes'] and digest(p) == r['sha256'], 'PART_BYTES_OR_HASH')
    return rows


def assemble(root, manifest, output):
    rows = parts(root, manifest)
    output = Path(output)
    check(not output.exists() and not output.is_symlink(), 'REFUSE_EXISTING_ARCHIVE')
    temp = output.with_name(output.name + '.assembling')
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation: never remove or overwrite another operation's file.
    with temp.open('xb') as f:
        try:
            h = hashlib.sha256()
            total = 0
            for r in rows:
                local = hashlib.sha256()
                count = 0
                with safe(root, r['path']).open('rb') as part:
                    for block in iter(lambda: part.read(1024 * 1024), b''):
                        f.write(block); h.update(block); local.update(block)
                        total += len(block); count += len(block)
                check(count == r['bytes'] and local.hexdigest() == r['sha256'], 'PART_CHANGED_DURING_ASSEMBLY')
            check(total == manifest['archive']['bytes'] and h.hexdigest() == manifest['archive']['sha256'], 'ARCHIVE_HASH')
            f.flush(); os.fsync(f.fileno())
        except BaseException:
            f.close(); temp.unlink()
            raise
    os.replace(temp, output)
    return {'bytes': total, 'sha256': h.hexdigest(), 'parts': len(rows)}


def closure(index_file, complete, history):
    index = json.loads(Path(index_file).read_bytes())
    count = 0
    for archive, expected_hash, objects in [
        (complete, index['bundleSha256'], index['objects']),
        (history, index['historyBundle']['sha256'], index['historyObjects'])]:
        check(digest(archive) == expected_hash, 'CLOSURE_ARCHIVE_HASH')
        with zipfile.ZipFile(archive) as z:
            expected = {'blobs/' + oid for oid in objects}
            check(len(z.namelist()) == len(expected) and set(z.namelist()) == expected, 'CLOSURE_MEMBERS')
            for oid, row in objects.items():
                raw = z.read('blobs/' + oid)
                check(len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256']
                      and blob(raw) == oid, 'CLOSURE_OBJECT')
                count += 1
    return {'objects': count, 'archives': 2, 'status': 'PASS'}


def package(root, manifest_sha, product_tree, complete_override=None):
    root = Path(root)
    check(digest(root / 'MANIFEST.json') == manifest_sha, 'PACKAGE_MANIFEST_HASH')
    check((root / 'SEAL.sha256').read_text('ascii').split() == [manifest_sha, 'MANIFEST.json'], 'PACKAGE_SEAL')
    manifest = json.loads((root / 'MANIFEST.json').read_bytes())
    expected = {'MANIFEST.json', 'SEAL.sha256'}
    for row in manifest['packageFiles']:
        check(row['path'] not in expected, 'PACKAGE_DUPLICATE')
        expected.add(row['path'])
        p = Path(complete_override) if row['path'] == 'closure/v330-complete.zip' and complete_override else safe(root, row['path'])
        check(p.stat().st_size == row['bytes'] and digest(p) == row['sha256'], 'PACKAGE_MEMBER:' + row['path'])
    entries = json.loads((root / 'CANDIDATE-TREE.json').read_bytes())['entries']
    check(len(entries) == 1452 and tree(entries) == product_tree == manifest['calculatedTree'], 'PRODUCT_TREE')
    with zipfile.ZipFile(complete_override or root / 'closure/v330-complete.zip') as z:
        for row in entries:
            if row.get('materialized'):
                expected.add('candidate/' + row['path'])
                raw = safe(root / 'candidate', row['path']).read_bytes()
            else:
                raw = z.read('blobs/' + row['oid'])
            check(blob(raw) == row['oid'], 'PRODUCT_BLOB:' + row['path'])
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() or p.is_symlink()}
    if complete_override:
        actual.add('closure/v330-complete.zip')
    check(actual == expected, 'PACKAGE_EXTRA_OR_MISSING_FILES')
    proof = closure(root / 'closure/INDEX.json', complete_override or root / 'closure/v330-complete.zip', root / 'closure/v330-history-extra.zip')
    return {'status': 'PASS', 'productTree': product_tree, 'logicalFiles': len(entries), 'manifest': manifest_sha, 'closure': proof}
