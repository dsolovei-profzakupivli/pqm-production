"""Scoped real Git fixture with frozen objects; no git commit command is run."""
from pathlib import Path
import base64
import hashlib
import json
import os
import subprocess
import zlib

ROOT = Path(__file__).resolve().parents[1]


def wrapper(native):
    repository = [None]

    def execute(command, *args, **kwargs):
        if not isinstance(command, list) or not command or command[0] != 'git':
            return native(command, *args, **kwargs)
        env = dict(kwargs.get('env') or os.environ)
        for key in list(env):
            if key in ('GIT_CONFIG_COUNT', 'GIT_CONFIG_PARAMETERS') or key.startswith(('GIT_CONFIG_KEY_', 'GIT_CONFIG_VALUE_')):
                env.pop(key, None)
        kwargs['env'] = env
        if command[1:3] == ['init', '-q']:
            assert len(command) == 4
            repository[0] = Path(command[3]).resolve()
            assert repository[0].name == 'repo' and not (repository[0] / '.git').exists()
        if 'commit' in command:
            assert repository[0] is not None
            assert command == ['git', '-C', str(repository[0]), 'commit', '-qm', 'snapshot fixture']
            assert (repository[0] / 'test_example_integrity.py').read_bytes() == b'# exact historical test\n'
            spec = json.loads((ROOT / 'validation/v330_gate_git_objects.json').read_bytes())
            for item in spec['objects']:
                raw = base64.b64decode(item['base64'], validate=True)
                assert hashlib.sha256(raw).hexdigest() == item['sha256']
                encoded = item['kind'].encode() + b' ' + str(len(raw)).encode() + b'\0' + raw
                assert hashlib.sha1(encoded).hexdigest() == item['oid']
                target = repository[0] / '.git/objects' / item['oid'][:2] / item['oid'][2:]
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    assert zlib.decompress(target.read_bytes()) == encoded
                else:
                    target.write_bytes(zlib.compress(encoded))
            ref = repository[0] / '.git/refs/heads/v330-test-fixture'
            ref.parent.mkdir(parents=True, exist_ok=True)
            ref.write_bytes((spec['commit'] + '\n').encode())
            (repository[0] / '.git/HEAD').write_bytes(b'ref: refs/heads/v330-test-fixture\n')
            # This restores an immutable fixture, while subsequent rev-parse,
            # archive, tree and negative-pin checks use the actual Git executable.
            return subprocess.CompletedProcess(command, 0)
        return native(command, *args, **kwargs)

    return execute
