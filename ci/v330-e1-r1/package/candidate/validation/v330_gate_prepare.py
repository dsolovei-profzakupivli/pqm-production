"""Materialize a complete, verified gitless test stage without external stores."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import sys


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def calculated_tree(entries):
    root = {}
    for entry in entries:
        node = root
        parts = entry['path'].split('/')
        assert all(part not in ('', '.', '..') for part in parts)
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = (entry['mode'], entry['oid'])
    def build(node):
        raw = b''
        for name, value in sorted(node.items(), key=lambda row: row[0].encode() + (b'/' if isinstance(row[1], dict) else b'')):
            mode, key = ('40000', build(value)) if isinstance(value, dict) else value
            raw += mode.encode() + b' ' + name.encode() + b'\0' + bytes.fromhex(key)
        return hashlib.sha1(b'tree ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    return build(root)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--package', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--expected-tree', required=True)
    parser.add_argument('--expected-manifest-sha256', required=True)
    args = parser.parse_args()
    package, output = Path(args.package).resolve(), Path(args.output).resolve()
    assert package != output and not output.is_relative_to(package / 'candidate')
    seal = (package / 'SEAL.sha256').read_text(encoding='ascii').split()
    assert seal[1] == 'MANIFEST.json' and sha((package / seal[1]).read_bytes()) == seal[0]
    assert seal[0] == args.expected_manifest_sha256, 'Unapproved package manifest'
    manifest = json.loads((package / 'MANIFEST.json').read_bytes())
    for entry in manifest['packageFiles']:
        path = (package / entry['path']).resolve()
        assert path.is_relative_to(package) and sha(path.read_bytes()) == entry['sha256'], entry['path']
    tree = json.loads((package / 'CANDIDATE-TREE.json').read_bytes())
    assert calculated_tree(tree['entries']) == tree['calculatedTree'] == args.expected_tree
    owner = output / '.v330-stage-owner.json'
    if output.exists() and any(output.iterdir()):
        assert owner.is_file(), 'Refuse to overwrite an unowned nonempty stage'
        state = json.loads(owner.read_bytes())
        assert state['tree'] == tree['calculatedTree'] and state['packageManifest'] == seal[0]
    else:
        output.mkdir(parents=True, exist_ok=True)
        owner.write_text(json.dumps({'tree': tree['calculatedTree'], 'packageManifest': seal[0], 'scope': 'Owned disposable test stage; no working data'}), encoding='utf-8')
    source = package / 'candidate'
    sys.path.insert(0, str(source))
    os.environ['PQM_V330_CLOSURE'] = str(package / 'closure')
    from validation.v330_gate_closure import read
    for entry in tree['entries']:
        raw = ((source / entry['path']).read_bytes() if entry.get('materialized') else read(entry['oid']))
        assert hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest() == entry['oid'], entry['path']
        target = (output / entry['path']).resolve()
        assert target.is_relative_to(output), 'Unsafe stage path'
        if target.exists():
            assert target.read_bytes() == raw, entry['path']
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        if os.name != 'nt' and entry['mode'] == '100755':
            target.chmod(0o755)
    print(json.dumps({'status': 'PASS', 'tree': tree['calculatedTree'], 'files': len(tree['entries']), 'gitless': True, 'sourceWrites': 0, 'output': str(output)}))


if __name__ == '__main__':
    main()
