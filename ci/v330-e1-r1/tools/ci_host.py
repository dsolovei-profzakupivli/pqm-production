"""Manual retention-only CI orchestration; not a deployment mechanism."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
from ci_integrity import check, digest, package, assemble, blob

HERE = Path(__file__).resolve().parents[1]
CONFIG = json.loads((HERE / 'config.json').read_bytes())


def save(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def redacted(value):
    token = os.environ.get('GHCR_TOKEN', '')
    return value.replace(token, '[REDACTED]') if token else value


def call(args, root, stem, cwd=None, env=None, stdin=None, timeout=1800):
    # Tokens only arrive on stdin for docker login; never in argv or evidence.
    try:
        p = subprocess.run(args, cwd=cwd, env=env, input=stdin, text=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        def text(raw):
            return raw.decode('utf-8', errors='replace') if isinstance(raw, bytes) else (raw or '')
        save(root / 'evidence/host' / (stem + '.json'), {
            'argv': args, 'status': 'TIMEOUT', 'seconds': timeout,
            'stdout': redacted(text(error.stdout)), 'stderr': redacted(text(error.stderr))})
        raise
    save(root / 'evidence/host' / (stem + '.json'), {
        'argv': args, 'exitCode': p.returncode,
        'stdout': redacted(p.stdout), 'stderr': redacted(p.stderr)})
    check(p.returncode == 0, 'COMMAND_FAILED:' + stem)
    return p.stdout.strip()


def sha40(s):
    check(bool(re.fullmatch('[0-9a-f]{40}', s or '')), 'SHA40_REQUIRED')
    return s


def driver_argv(mode, image, root):
    check(mode in ('selfcheck', 'collect'), 'ONLY_RETENTION_OR_COLLECTION_ALLOWED')
    check(bool(re.fullmatch(r'ghcr\.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:[0-9a-f]{64}', image)), 'IMMUTABLE_GATE_IMAGE_REQUIRED')
    return ['sudo', '-n', '/usr/bin/python3.12', '-B', '-m', 'validation.v330_ci_driver_v4',
            '--mode', mode, '--image', image, '--evidence', str(root / 'evidence/containers'),
            '--closure', str(HERE / 'package/closure'), '--memory', '12g', '--cpus', '3']


def resource_limits(cpu, memory, free):
    # 12 GiB future technical workload plus 3 GiB host headroom; no new product limit.
    check(cpu >= 4 and memory >= 15 * 1024**3, 'RUNNER_CPU_OR_MEMORY_INSUFFICIENT')
    check(free >= 8 * 1024**3, 'RUNNER_DISK_PREFLIGHT_INSUFFICIENT')


def source_identity(stage):
    rows = json.loads((HERE / 'package/CANDIDATE-TREE.json').read_bytes())['entries']
    actual = {p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file() or p.is_symlink()}
    check(actual == {r['path'] for r in rows}, 'EFFECTIVE_SOURCE_FILE_SET')
    for row in rows:
        p = stage / row['path']
        check(not p.is_symlink() and blob(p.read_bytes()) == row['oid'], 'EFFECTIVE_SOURCE_BLOB')
        if sys.platform.startswith('linux'):
            check(bool(p.stat().st_mode & 0o111) == (row['mode'] == '100755'), 'EFFECTIVE_SOURCE_MODE')
    return {'status': 'PASS', 'tree': CONFIG['productTree'], 'files': len(rows)}


def prepare(root):
    check(sys.platform.startswith('linux') and platform.machine() == 'x86_64', 'LINUX_AMD64_REQUIRED')
    check(os.environ['GITHUB_EVENT_NAME'] == 'workflow_dispatch', 'MANUAL_ONLY')
    check(os.environ['GITHUB_REPOSITORY'] == CONFIG['repository'], 'REPOSITORY_MISMATCH')
    check(os.environ['GITHUB_REF'] == 'refs/heads/' + CONFIG['ciBranch'], 'CI_REF_MISMATCH')
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
    check(event['repository']['private'] is False, 'PUBLIC_STANDARD_RUNNER_ASSUMPTION_CHANGED')
    ci = sha40(os.environ['EXPECTED_CI_SHA']); product = sha40(os.environ['PRODUCT_SHA'])
    ci_tree = sha40(os.environ['EXPECTED_CI_TREE'])
    check(os.environ['GITHUB_SHA'] == ci, 'DISPATCH_SHA_MISMATCH')
    check(os.environ['PRODUCT_TREE'] == CONFIG['productTree'], 'PRODUCT_TREE_INPUT')
    check(os.environ['PACKAGE_MANIFEST_SHA256'] == CONFIG['packageManifestSHA256'], 'PACKAGE_MANIFEST_INPUT')
    check(os.environ['OPERATION'] == 'retention-only', 'RETENTION_ONLY')
    def git(*args):
        return call(['git', *args], root, 'git-' + hashlib.sha256(repr(args).encode()).hexdigest()[:12])
    check(git('rev-parse', 'HEAD') == ci and git('rev-parse', 'HEAD^{tree}') == ci_tree, 'CI_IDENTITY')
    predecessor = 'bac2de511eaf32eaf2b9c0bf56d9b9e4732f9683'
    check(git('rev-list', '--parents', '-n', '1', ci).split() == [ci, predecessor], 'CI_DIRECT_PARENT')
    check(git('rev-list', '--parents', '-n', '1', predecessor).split() == [predecessor, product], 'CI_PREDECESSOR_PARENT')
    check(git('rev-parse', predecessor + '^{tree}') == 'a8c6200c452ebd611daa8c24aaa0bbf0a36a0ffe', 'CI_PREDECESSOR_TREE')
    check(git('rev-parse', product + '^{tree}') == CONFIG['productTree'], 'PRODUCT_TREE_OBJECT')
    check(git('rev-list', '--parents', '-n', '1', product).split() == [product, CONFIG['baseCommit']], 'PRODUCT_PARENT')
    remote = git('ls-remote', 'origin', 'refs/heads/' + CONFIG['productBranch'], 'refs/heads/' + CONFIG['ciBranch'])
    refs = dict((line.split()[1], line.split()[0]) for line in remote.splitlines())
    check(refs == {'refs/heads/' + CONFIG['productBranch']: product, 'refs/heads/' + CONFIG['ciBranch']: ci}, 'REMOTE_REFS_DRIFT')
    save(root / 'evidence/host/IDENTITY.json', {'productSHA': product, 'productTree': CONFIG['productTree'], 'ciSHA': ci, 'ciTree': ci_tree, 'baseCommit': CONFIG['baseCommit']})
    for path, expected in CONFIG['frozenFiles'].items():
        check(digest(HERE / 'package/candidate' / path) == expected, 'FROZEN_FILE_HASH:' + path)
    manifest = json.loads((HERE / 'transport-manifest.json').read_bytes())
    assemble(HERE / 'transport', manifest, HERE / 'package/closure/v330-complete.zip')
    save(root / 'evidence/host/PACKAGE.json', package(HERE / 'package', CONFIG['packageManifestSHA256'], CONFIG['productTree']))
    mem_total = int(next(x.split()[1] for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemTotal:'))) * 1024
    cpu = float(os.cpu_count())
    facts = {'machine': platform.machine(), 'python': sys.version, 'cpuVisible': cpu, 'memoryPhysical': mem_total}
    for name in ['cpu.max', 'memory.max', 'memory.swap.max']:
        p = Path('/sys/fs/cgroup') / name
        facts[name] = p.read_text().strip() if p.exists() else 'NOT_AVAILABLE'
    if facts['cpu.max'] != 'NOT_AVAILABLE':
        q, period = facts['cpu.max'].split()
        if q != 'max': cpu = min(cpu, int(q) / int(period))
    if facts['memory.max'] not in ('NOT_AVAILABLE', 'max'):
        mem_total = min(mem_total, int(facts['memory.max']))
    docker = json.loads(call(['docker', 'info', '--format', '{{json .}}'], root, 'docker-info'))
    check(docker.get('OSType') == 'linux' and docker.get('Architecture') in ('x86_64', 'amd64'), 'DOCKER_PLATFORM')
    check(not any('memory' in str(w).lower() and 'not support' in str(w).lower() for w in docker.get('Warnings', []) or []), 'DOCKER_MEMORY_CGROUP_UNSUPPORTED')
    roots = [root, HERE, Path(docker['DockerRootDir'])]
    free = min(shutil.disk_usage(p).free for p in roots)
    facts.update(cpuEffective=cpu, memoryEffective=mem_total, minimumFreeBytes=free,
                 tmpfsBytes=8 * 1024**3, shmBytes=1024**3,
                 probeMemoryBytes=64 * 1024**2, probeCPU=1,
                 tmpfsAccounting='ceilings, charged to memory cgroup; not additional RAM')
    save(root / 'evidence/host/RUNNER.json', facts)
    call(['findmnt', '--json', '--target', str(root)], root, 'evidence-filesystem')
    call(['findmnt', '--json', '--target', str(HERE)], root, 'input-filesystem')
    call(['df', '-h', str(root), str(HERE), docker['DockerRootDir']], root, 'disk-before')
    resource_limits(cpu, mem_total, free)
    call(['docker', 'buildx', 'version'], root, 'buildx-version')
    call(['/usr/bin/python3.12', '-B', str(HERE / 'package/candidate/validation/v330_gate_prepare.py'),
          '--package', str(HERE / 'package'), '--output', str(root / 'source'),
          '--expected-tree', CONFIG['productTree'], '--expected-manifest-sha256', CONFIG['packageManifestSHA256']], root, 'materialize', timeout=240)
    # The accepted materializer's ownership marker is service metadata, not product input.
    marker = root / 'source/.v330-stage-owner.json'
    save(root / 'evidence/host/STAGE-OWNER.json', json.loads(marker.read_bytes())); marker.unlink()
    save(root / 'evidence/host/SOURCE-BEFORE.json', source_identity(root / 'source'))
    for p in (root / 'source').rglob('*'):
        if p.is_file(): p.chmod(0o555 if p.stat().st_mode & 0o111 else 0o444)
    call(['sudo', '-n', 'install', '-d', '-o', '10001', '-g', '10001', '-m', '0750', str(root / 'evidence/containers')], root, 'evidence-owner')


def build(root):
    token = os.environ.get('GHCR_TOKEN')
    check(bool(token), 'EPHEMERAL_GITHUB_TOKEN_REQUIRED')
    auth = root / 'docker-auth'; auth.mkdir(mode=0o700)
    env = dict(os.environ, DOCKER_CONFIG=str(auth)); env.pop('GHCR_TOKEN', None)
    try:
        call(['docker', 'login', 'ghcr.io', '--username', os.environ['GITHUB_ACTOR'], '--password-stdin'], root, 'registry-login', env=env, stdin=token, timeout=60)
        identity = json.loads((root / 'evidence/host/IDENTITY.json').read_bytes())
        tag = identity['productSHA'] + '-' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
        check(bool(re.fullmatch(r'[0-9a-f]{40}-[0-9]+-[0-9]+', tag)), 'UNIQUE_RUN_TAG')
        labels = ['--label', 'org.opencontainers.image.revision=' + identity['productSHA'], '--label', 'pqm.source.tree=' + CONFIG['productTree'], '--label', 'pqm.package.manifest=' + CONFIG['packageManifestSHA256'], '--label', 'org.opencontainers.image.source=https://github.com/' + CONFIG['repository']]
        images = {}
        for kind, dockerfile in [('input', 'Dockerfile'), ('gate', 'validation/Dockerfile.v330-gate-v3')]:
            destination = CONFIG['registry'][kind]
            check(destination == 'ghcr.io/dsolovei-profzakupivli/pqm-v330-' + kind + '-ci', 'REGISTRY_DESTINATION')
            metadata = root / ('evidence/host/build-' + kind + '.json')
            args = ['docker', 'buildx', 'build', '--platform', 'linux/amd64', '--progress', 'plain', '--provenance=mode=max', '--push', '--metadata-file', str(metadata), '-t', destination + ':' + tag, '-f', str(root / 'source' / dockerfile), *labels]
            if kind == 'gate': args += ['--build-arg', 'PQM_INPUT_IMAGE=' + images['input']]
            args += [str(root / 'source')]
            call(args, root, 'build-' + kind + '-logs', env=env, timeout=900)
            raw = json.loads(metadata.read_bytes())
            d = raw['containerimage.digest']; check(bool(re.fullmatch('sha256:[0-9a-f]{64}', d)), 'REGISTRY_DIGEST')
            images[kind] = destination + '@' + d
            save(root / 'evidence/host/IMAGES.json', images)
        call(['docker', 'pull', '--platform', 'linux/amd64', images['gate']], root, 'pull-gate', env=env, timeout=300)
        info = json.loads(call(['docker', 'image', 'inspect', images['gate']], root, 'image-inspect'))[0]
        check(info['Os'] == 'linux' and info['Architecture'] == 'amd64', 'IMAGE_PLATFORM')
        check(info['Config']['User'] == '10001:10001', 'IMAGE_UID')
        check(info['Config']['Entrypoint'] == ['python', '-B', 'validation/docker_release_gate_v330_v3.py'], 'IMAGE_GATE_ENTRYPOINT')
        check(images['gate'] in info['RepoDigests'], 'PULLED_IMAGE_DIGEST')
        for key, value in {'org.opencontainers.image.revision': identity['productSHA'], 'pqm.source.tree': CONFIG['productTree'], 'pqm.package.manifest': CONFIG['packageManifestSHA256']}.items():
            check(info['Config']['Labels'][key] == value, 'IMAGE_PROVENANCE_LABEL')
        check(shutil.disk_usage(root).free >= 2 * 1024**3, 'POST_BUILD_DISK_RESERVE')
        save(root / 'evidence/host/SOURCE-AFTER-BUILD.json', source_identity(root / 'source'))
    finally:
        # Only this run's temporary credentials; never included in evidence or archives.
        if auth.is_dir() and auth.parent == root:
            shutil.rmtree(auth)


def current(root):
    image = json.loads((root / 'evidence/host/IMAGES.json').read_bytes())['gate']
    sys.path.insert(0, str(root / 'source'))
    from validation.v330_ci_driver_v4 import validate_selfcheck
    proof = validate_selfcheck(root / 'evidence/containers', image)
    for row in proof['results']:
        folder = root / 'evidence/containers' / ('selfcheck-' + row['scenario'])
        i = json.loads((folder / 'container-inspect-after-logs.json').read_bytes())[0]
        h = i['HostConfig']
        check(h['Memory'] == 64 * 1024**2 and h['NanoCpus'] == 10**9 and h['ShmSize'] == 1024**3, 'PROBE_CGROUP_OR_SHM')
        check(h['Tmpfs'] == {'/tmp': 'rw,nosuid,nodev,size=8g'}, 'PROBE_TMPFS')
        for p in (folder / 'probe').rglob('*'):
            if p.is_file(): check(p.stat().st_uid == 10001, 'PERSISTED_FILE_UID')
    print(json.dumps({'status': 'PASS', 'scenarios': 4, 'uid': 10001, 'image': image}))


def probe(root, mode):
    image = json.loads((root / 'evidence/host/IMAGES.json').read_bytes())['gate']
    call(driver_argv(mode, image, root), root, 'driver-' + mode, cwd=root / 'source', timeout=480 if mode == 'selfcheck' else 180)
    if mode == 'selfcheck':
        call(['sudo', '-n', '/usr/bin/python3.12', '-B', str(Path(__file__).resolve()), 'verify-current', '--root', str(root)], root, 'verify-current', timeout=90)


def collect(root):
    check((root / 'evidence/host/IMAGES.json').is_file() and (root / 'source').is_dir(), 'RETENTION_NOT_RUN')
    probe(root, 'collect')
    # Collector PASS cannot erase any primary failure, missing case or earlier phase.
    call(['sudo', '-n', '/usr/bin/python3.12', '-B', str(Path(__file__).resolve()), 'verify-current', '--root', str(root)], root, 'verify-current-always', timeout=90)
    save(root / 'evidence/host/SOURCE-POSTIDENTITY.json', source_identity(root / 'source'))


def export(root):
    evidence = root / 'evidence'
    inventory = []
    for p in sorted(evidence.rglob('*')):
        check(not p.is_symlink(), 'EVIDENCE_SYMLINK')
        if p.is_file():
            inventory.append({'path': p.relative_to(evidence).as_posix(), 'bytes': p.stat().st_size, 'sha256': digest(p)})
    save(evidence / 'MANIFEST.json', {'schema': 1, 'members': inventory, 'runId': os.environ['GITHUB_RUN_ID'], 'attempt': os.environ['GITHUB_RUN_ATTEMPT']})
    (evidence / 'SEAL.sha256').write_text(digest(evidence / 'MANIFEST.json') + '  MANIFEST.json\n', encoding='ascii')
    out = root / 'upload'; out.mkdir(mode=0o700, exist_ok=False)
    archive = out / 'evidence.tar.gz'
    with tarfile.open(archive, 'w:gz') as t:
        t.add(evidence, arcname='evidence', recursive=True)
    uid, gid = int(os.environ['UPLOAD_UID']), int(os.environ['UPLOAD_GID'])
    os.chown(out, uid, gid); os.chown(archive, uid, gid); archive.chmod(0o600)
    checksum = out / 'evidence.tar.gz.sha256'
    checksum.write_text(digest(archive) + '  evidence.tar.gz\n', encoding='ascii'); os.chown(checksum, uid, gid); checksum.chmod(0o600)
    print(json.dumps({'archiveSHA256': digest(archive), 'manifestSHA256': digest(evidence / 'MANIFEST.json'), 'members': len(inventory)}))


def main():
    p = argparse.ArgumentParser(); p.add_argument('phase', choices=['prepare', 'build', 'selfcheck', 'collect', 'verify-current', 'export']); p.add_argument('--root', required=True)
    a = p.parse_args(); root = Path(a.root).resolve()
    check(root.is_dir() and (root / 'OWNER.json').is_file(), 'OWNED_CURRENT_RUN_ROOT_REQUIRED')
    if a.phase == 'verify-current': current(root); return
    if a.phase == 'export': export(root); return
    record = {'phase': a.phase, 'status': 'FAIL', 'startedAt': time.time()}
    try:
        {'prepare': prepare, 'build': build, 'selfcheck': lambda r: probe(r, 'selfcheck'), 'collect': collect}[a.phase](root)
        record['status'] = 'PASS'
    except BaseException as e:
        record['error'] = redacted(type(e).__name__ + ': ' + str(e)); raise
    finally:
        record['finishedAt'] = time.time()
        save(root / 'evidence/host' / ('PHASE-' + a.phase + '.json'), record)


if __name__ == '__main__':
    main()
