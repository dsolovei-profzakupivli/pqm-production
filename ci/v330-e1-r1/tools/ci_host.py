"""Manual full technical CI orchestration; immutable image verification, no builds/deployment."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import uuid
import subprocess
import sys
import tarfile
import time
import zipfile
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
    check(mode in ('selfcheck', 'gate', 'collect'), 'FROZEN_DRIVER_MODE_REQUIRED')
    check(bool(re.fullmatch(r'ghcr\.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:[0-9a-f]{64}', image)), 'IMMUTABLE_GATE_IMAGE_REQUIRED')
    return ['sudo', '-n', '/usr/bin/python3.12', '-B', '-m', 'validation.v330_ci_driver_v4',
            '--mode', mode, '--image', image, '--evidence', str(root / 'evidence/containers'),
            '--closure', str(HERE / 'package/closure'), '--memory', '12g', '--cpus', '3']


def resource_limits(cpu, memory, free):
    # 12 GiB future technical workload plus 3 GiB host headroom; no new product limit.
    check(cpu >= 4 and memory >= 15 * 1024**3, 'RUNNER_CPU_OR_MEMORY_INSUFFICIENT')
    check(free >= 30 * 1024**3, 'FULL_GATE_DISK_RESERVE_30G_INSUFFICIENT')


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


def ancestry(git, ci, ci_tree, product):
    check(product == '2a81abdde120149860c1809b115428922a703fe9', 'EXACT_PRODUCT_AS')
    check(git('rev-parse', 'HEAD') == ci and git('rev-parse', 'HEAD^{tree}') == ci_tree, 'CI_IDENTITY')
    chain = [ci, '5a74e21e9f03af87b56295003979c91af5c0ddf0', 'eda8335feaa8387b60585f552f6f5d3761da71d3',
             'bcd2c984c504edec6d0f96c7c0a144d29caefc74',
             'bac2de511eaf32eaf2b9c0bf56d9b9e4732f9683', product, CONFIG['baseCommit']]
    for child, parent in zip(chain, chain[1:]):
        check(git('rev-list', '--parents', '-n', '1', child).split() == [child, parent], 'EXACT_ANCESTRY:' + child)
    for commit, tree in [(chain[1], '8589b8445b6b3720a1b6758a8b83780347ee5750'),
                         (chain[2], '1bd445993b1d7f2ab9d811f9df5fecb8273d370e'),
                         (chain[3], '7fa1ce01e52527e59684be9d9931af283fc942d1'),
                         (chain[4], 'a8c6200c452ebd611daa8c24aaa0bbf0a36a0ffe'),
                         (product, CONFIG['productTree'])]:
        check(git('rev-parse', commit + '^{tree}') == tree, 'EXACT_ANCESTOR_TREE:' + commit)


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
    check(os.environ['OPERATION'] == 'full-technical-gate', 'FULL_TECHNICAL_ONLY')
    def git(*args):
        return call(['git', *args], root, 'git-' + hashlib.sha256(repr(args).encode()).hexdigest()[:12])
    ancestry(git, ci, ci_tree, product)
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


def primary_origin(archive, spec):
    check(spec['rebuildAllowed'] is False, 'GATE_REBUILD_FORBIDDEN')
    check(digest(archive) == spec['archiveSHA256'], 'ORIGIN_ARCHIVE_DIGEST')
    files = {}; selected = {}
    wanted = {'MANIFEST.json', 'SEAL.sha256', 'host/build-gate.json', 'host/build-gate-logs.json',
              'host/IDENTITY.json', 'host/SOURCE-BEFORE.json', 'host/PHASE-prepare.json',
              'host/PHASE-build.json', 'host/BUILDER.json'}
    with zipfile.ZipFile(archive) as z:
        check(len(z.namelist()) == 2 and set(z.namelist()) == {'evidence.tar.gz', 'evidence.tar.gz.sha256'}, 'ORIGIN_ZIP_MEMBERS')
        checksum = z.read('evidence.tar.gz.sha256').decode('ascii').split()
        with z.open('evidence.tar.gz') as stream:
            h = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b''): h.update(block)
        check(checksum == [h.hexdigest(), 'evidence.tar.gz'], 'ORIGIN_TAR_DIGEST')
        with z.open('evidence.tar.gz') as stream, tarfile.open(fileobj=stream, mode='r|gz') as t:
            for member in t:
                path = PurePosixPath(member.name)
                check(path.as_posix() == member.name and not path.is_absolute() and '..' not in path.parts and path.parts[0] == 'evidence', 'ORIGIN_MEMBER_PATH')
                if member.isdir(): continue
                name = path.relative_to('evidence').as_posix()
                check(member.isfile() and name not in files, 'ORIGIN_SPECIAL_OR_DUPLICATE')
                raw = t.extractfile(member).read()
                files[name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                if name in wanted: selected[name] = raw
    manifest = json.loads(selected['MANIFEST.json'])
    check(files['MANIFEST.json']['sha256'] == spec['manifestSEAL'], 'ORIGIN_MANIFEST_SEAL')
    check(selected['SEAL.sha256'].decode('ascii').split() == [spec['manifestSEAL'], 'MANIFEST.json'], 'ORIGIN_SEAL_FILE')
    expected = {x['path']: {'bytes': x['bytes'], 'sha256': x['sha256']} for x in manifest['members']}
    check(len(expected) == len(manifest['members']) and expected == {k: v for k, v in files.items() if k not in ('MANIFEST.json', 'SEAL.sha256')}, 'ORIGIN_SEALED_MEMBER_SET')
    check(manifest['runId'] == spec['originRunId'] and manifest['attempt'] == spec['originAttempt'], 'ORIGIN_RUN_BINDING')
    def item(name): return json.loads(selected['host/' + name])
    check(item('PHASE-build.json')['status'] == 'PASS', 'ORIGIN_GATE_BUILD_PHASE')
    identity = item('IDENTITY.json'); metadata = item('build-gate.json'); log = item('build-gate-logs.json')
    check(identity['ciSHA'] == spec['originCICommit'] and identity['ciTree'] == spec['originCITree'], 'ORIGIN_CI_IDENTITY')
    check(identity['productSHA'] == '2a81abdde120149860c1809b115428922a703fe9' and identity['productTree'] == CONFIG['productTree'], 'ORIGIN_PRODUCT_IDENTITY')
    check(item('PHASE-prepare.json')['status'] == 'PASS' and item('SOURCE-BEFORE.json') == {'status': 'PASS', 'tree': CONFIG['productTree'], 'files': 1452}, 'ORIGIN_SOURCE_PREPARATION')
    check(log['exitCode'] == 0 and '--push' in log['argv'] and '--provenance=mode=max' in log['argv'], 'ORIGIN_GATE_BUILD_NOT_SUCCESSFUL')
    builder = item('BUILDER.json')
    check(builder['driver'] == 'docker-container' and builder['bootstrap'] == 'PASS' and log['argv'][log['argv'].index('--builder') + 1] == builder['name'], 'ORIGIN_BUILD_BACKEND')
    check(metadata['containerimage.digest'] == spec['image'].split('@')[1], 'ORIGIN_IMAGE_DIGEST')
    expected_tag = CONFIG['registry']['gate'] + ':' + identity['productSHA'] + '-' + spec['originRunId'] + '-' + spec['originAttempt']
    check(metadata['image.name'] == expected_tag and log['argv'][log['argv'].index('-t') + 1] == expected_tag, 'ORIGIN_RUN_TAG')
    env = metadata['buildx.build.provenance']['invocation']['environment']
    check(env['github_run_id'] == spec['originRunId'] and env['github_run_attempt'] == spec['originAttempt'] and env['github_workflow_sha'] == spec['originCICommit'], 'ORIGIN_METADATA_RUN')
    inputs = env['github_event_payload']['inputs']
    check(inputs['product_sha'] == identity['productSHA'] and inputs['product_tree'] == CONFIG['productTree'] and inputs['package_manifest_sha256'] == CONFIG['packageManifestSHA256'], 'ORIGIN_SOURCE_INPUTS')
    return {'role': 'PRIMARY_GATE_BUILD_RECEIPT', 'runId': spec['originRunId'], 'attempt': spec['originAttempt'],
            'ciSHA': spec['originCICommit'], 'archiveSHA256': spec['archiveSHA256'], 'manifestSEAL': spec['manifestSEAL'],
            'sealedMembers': len(expected), 'originalMetadata': metadata, 'originalMetadataSHA256': files['host/build-gate.json']['sha256'],
            'originalBuildLogSHA256': files['host/build-gate-logs.json']['sha256'], 'gateBuildExitCode': log['exitCode'],
            'originalOverallBuildPhase': item('PHASE-build.json'), 'identity': identity}


def provenance_identity(slsa, kind, origin, input_image=None):
    check(isinstance(slsa, dict) and bool(slsa), 'PUBLISHED_SLSA_PROVENANCE_REQUIRED')
    if 'buildDefinition' in slsa:  # SLSA v1, BuildKit documented layout.
        definition = slsa['buildDefinition']
        check(definition['buildType'] == 'https://github.com/moby/buildkit/blob/master/docs/attestations/slsa-definitions.md', 'SLSA_BUILD_TYPE')
        external = definition['externalParameters']; args = external['request']['args']
        path = external['configSource']['path']
        graph = definition.get('internalParameters', {}).get('buildConfig', {}).get('llbDefinition')
    else:  # SLSA v0.2.
        check(slsa.get('buildType') == 'https://mobyproject.org/buildkit@v1', 'SLSA_BUILD_TYPE')
        args = slsa['invocation']['parameters']['args']; path = slsa['invocation']['configSource']['entryPoint']
        graph = slsa.get('buildConfig', {}).get('llbDefinition')
    check(isinstance(graph, list) and bool(graph), 'PROVENANCE_MODE_MAX_REQUIRED')
    expected_path = 'Dockerfile' if kind == 'input' else 'validation/Dockerfile.v330-gate-v3'
    check(path in (expected_path, Path(expected_path).name), 'PROVENANCE_DOCKERFILE')
    for key, value in {'org.opencontainers.image.revision': '2a81abdde120149860c1809b115428922a703fe9',
                       'pqm.source.tree': CONFIG['productTree'], 'pqm.package.manifest': CONFIG['packageManifestSHA256'],
                       'org.opencontainers.image.source': 'https://github.com/' + CONFIG['repository']}.items():
        check(args.get('label:' + key) == value, 'PROVENANCE_SOURCE_LABEL:' + key)
    if kind == 'gate': check(args.get('build-arg:PQM_INPUT_IMAGE') == input_image, 'PROVENANCE_IMMUTABLE_INPUT_FROM')
    # Run binding is anchored by the exact sealed primary receipt and immutable digests.
    # If registry provenance also exposes GitHub run fields, none may contradict it.
    found = {}
    expected_run = {'github_run_id': origin['runId'], 'github_run_attempt': origin['attempt'], 'github_workflow_sha': origin['ciSHA']}
    def scan(value):
        if isinstance(value, dict):
            for key, v in value.items():
                if key in expected_run:
                    check(v == expected_run[key], 'PROVENANCE_ORIGIN_RUN_CONTRADICTION:' + key); found[key] = v
                scan(v)
        elif isinstance(value, list):
            for v in value: scan(v)
    scan(slsa)
    return {'modeMaxBuildGraph': True, 'sourceLabels': 'PASS', 'buildRun': origin,
            'registryRunFields': found, 'runBinding': 'exact primary receipt plus immutable registry identity'}


def metadata_contract(metadata, index_digest, media_type, config_digest, index_bytes):
    check(metadata['containerimage.digest'] == index_digest, 'METADATA_INDEX_DIGEST')
    if 'containerimage.descriptor' in metadata:
        descriptor = metadata['containerimage.descriptor']
        check(descriptor['digest'] == index_digest and descriptor['mediaType'] == media_type, 'METADATA_INDEX_DESCRIPTOR')
        if 'size' in descriptor: check(descriptor['size'] == index_bytes, 'METADATA_INDEX_SIZE')
    if 'containerimage.config.digest' in metadata:
        check(metadata['containerimage.config.digest'] == config_digest, 'METADATA_CONFIG_DIGEST_CONTRADICTION')


def registry_image(root, env, builder, kind, destination, metadata, origin, expected=None, input_image=None):
    d = metadata['containerimage.digest']
    check(isinstance(d, str) and bool(re.fullmatch('sha256:[0-9a-f]{64}', d)), 'REGISTRY_DIGEST')
    image = destination + '@' + d
    sizes = {}
    def document(value, label):
        check(isinstance(value, str) and bool(re.fullmatch('sha256:[0-9a-f]{64}', value)), 'REGISTRY_DESCRIPTOR_DIGEST:' + label)
        stem = kind + '-registry-' + label
        call(['docker', 'buildx', '--builder', builder, 'imagetools', 'inspect', '--raw',
              destination + '@' + value], root, stem, env=env, timeout=60)
        # Preserve original stdout, including whitespace, for the registry digest check.
        raw = json.loads((root / 'evidence/host' / (stem + '.json')).read_bytes())['stdout'].encode('utf-8')
        check('sha256:' + hashlib.sha256(raw).hexdigest() == value, 'REGISTRY_DOCUMENT_DIGEST:' + label)
        sizes[label] = len(raw)
        document = json.loads(raw)
        check(isinstance(document, dict), 'REGISTRY_DOCUMENT_OBJECT:' + label)
        return document
    index = document(d, 'index')
    check(index.get('schemaVersion') == 2 and index.get('mediaType') in (
        'application/vnd.oci.image.index.v1+json',
        'application/vnd.docker.distribution.manifest.list.v2+json'), 'ATTESTED_IMAGE_INDEX_REQUIRED')
    runtime = []; attestations = []
    for row in index['manifests']:
        a = row.get('annotations', {})
        if a.get('vnd.docker.reference.type') == 'attestation-manifest':
            attestations.append(row)
        else:
            runtime.append(row)
    check(len(runtime) == 1 and runtime[0].get('platform', {}).get('os') == 'linux'
          and runtime[0]['platform'].get('architecture') == 'amd64', 'SINGLE_AMD64_MANIFEST_REQUIRED')
    child = runtime[0]['digest']
    manifest = document(child, 'runtime')
    check(manifest.get('schemaVersion') == 2 and manifest.get('mediaType') in (
        'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'), 'RUNTIME_MANIFEST_REQUIRED')
    config = manifest['config']['digest']
    check(isinstance(config, str) and bool(re.fullmatch('sha256:[0-9a-f]{64}', config)), 'RUNTIME_CONFIG_DIGEST')
    metadata_contract(metadata, d, index['mediaType'], config, sizes['index'])
    check(bool(attestations), 'PROVENANCE_ATTESTATION_MISSING')
    for n, row in enumerate(attestations):
        check(row.get('platform') == {'architecture': 'unknown', 'os': 'unknown'}, 'ATTESTATION_IS_NOT_RUNTIME')
        check(row['annotations'].get('vnd.docker.reference.digest') == child, 'ATTESTATION_TARGET')
        attestation = document(row['digest'], 'attestation-' + str(n))
        check(attestation.get('schemaVersion') == 2 and attestation.get('mediaType') in (
            'application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.v2+json'), 'ATTESTATION_MANIFEST_REQUIRED')
        if 'artifactType' in attestation:
            check(attestation['artifactType'] == 'application/vnd.docker.attestation.manifest.v1+json'
                  and attestation.get('subject', {}).get('digest') == child, 'OCI_ATTESTATION_SUBJECT')
        if 'subject' in attestation: check(attestation['subject']['digest'] == child, 'ATTESTATION_SUBJECT')
        check(any(layer.get('mediaType') == 'application/vnd.in-toto+json' and
                  layer.get('annotations', {}).get('in-toto.io/predicate-type') in
                  ('https://slsa.dev/provenance/v0.2', 'https://slsa.dev/provenance/v1')
                  for layer in attestation.get('layers', [])), 'SLSA_LAYER_MISSING')
    if expected is not None:
        check(image == expected['image'] and child == expected['runtimeManifestDigest'] and config == expected['configDigest'], 'EXACT_REUSE_IMAGE_PINS')
        check([a['digest'] for a in attestations] == [expected['attestationManifestDigest']], 'EXACT_REUSE_ATTESTATION_PIN')
    image_config = json.loads(call(['docker', 'buildx', '--builder', builder, 'imagetools', 'inspect',
        '--format', '{{json .Image}}', image], root, kind + '-registry-config', env=env, timeout=60))
    if 'linux/amd64' in image_config: image_config = image_config['linux/amd64']
    check(image_config['os'] == 'linux' and image_config['architecture'] == 'amd64', 'REGISTRY_CONFIG_PLATFORM')
    for key, value in {'org.opencontainers.image.revision': '2a81abdde120149860c1809b115428922a703fe9',
                       'pqm.source.tree': CONFIG['productTree'], 'pqm.package.manifest': CONFIG['packageManifestSHA256'],
                       'org.opencontainers.image.source': 'https://github.com/' + CONFIG['repository']}.items():
        check(image_config['config']['Labels'].get(key) == value, 'REGISTRY_CONFIG_SOURCE_LABEL:' + key)
    provenance = json.loads(call(['docker', 'buildx', '--builder', builder, 'imagetools', 'inspect',
        '--format', '{{json .Provenance}}', image], root, kind + '-registry-provenance', env=env, timeout=60))
    # Buildx emits a bare object for one platform and a platform map for multiple platforms.
    slsa = provenance.get('SLSA') or provenance.get('linux/amd64', {}).get('SLSA')
    provenance_proof = provenance_identity(slsa, kind, origin, input_image)
    result = {'image': image, 'indexDigest': d, 'platformManifestDigest': child,
              'configDigest': config, 'attestationDigests': [a['digest'] for a in attestations],
              'provenanceRequested': 'mode=max', 'publishedSLSAVerified': True,
              'metadataConfigDigestPresent': 'containerimage.config.digest' in metadata,
              'registryConfigVerifiedBy': 'Buildx descriptor-addressed content loader; platform/source checks here',
              'provenanceIdentity': provenance_proof}
    save(root / ('evidence/host/IMAGE-' + kind + '.json'), result)
    return result


def verify_image(root):
    spec = CONFIG['gateReuse']
    origin = primary_origin(HERE / spec['evidenceFile'], spec)
    save(root / 'evidence/host/PRIMARY-GATE-BUILD-RECEIPT.json', origin)
    verification_run = {'runId': os.environ['GITHUB_RUN_ID'], 'attempt': os.environ['GITHUB_RUN_ATTEMPT'],
                        'ciSHA': os.environ['EXPECTED_CI_SHA']}
    check(verification_run['runId'] != origin['runId'] and verification_run['attempt'] == '1', 'NEW_VERIFICATION_RUN_REQUIRED')
    auth = root / 'docker-auth'; auth.mkdir(mode=0o700)
    env = dict(os.environ, DOCKER_CONFIG=str(auth), BUILDX_CONFIG=str(auth / 'buildx'))
    env.pop('GHCR_TOKEN', None); env.pop('BUILDX_BUILDER', None)
    receipt = {'status': 'FAIL', 'role': 'NEW_GATE_VERIFICATION_RECEIPT',
               'verificationRun': verification_run, 'originalBuildRun': {k:origin[k] for k in ('runId','attempt','ciSHA')},
               'rebuildAllowed': False, 'image': spec['image']}
    try:
        token = os.environ.get('GHCR_TOKEN'); check(bool(token), 'EPHEMERAL_READ_TOKEN_REQUIRED')
        call(['docker', 'login', 'ghcr.io', '--username', os.environ['GITHUB_ACTOR'], '--password-stdin'], root, 'registry-login', env=env, stdin=token, timeout=60)
        # imagetools is a registry reader, not a build. No builder is created or bootstrapped.
        proof = registry_image(root, env, 'default', 'gate', CONFIG['registry']['gate'],
            origin['originalMetadata'], receipt['originalBuildRun'], expected=spec, input_image=CONFIG['inputReuse']['image'])
        call(['docker','pull','--platform','linux/amd64',spec['image']],root,'pull-gate',env=env,timeout=600)
        info = json.loads(call(['docker','image','inspect',spec['image']],root,'image-inspect',env=env))[0]
        check(info['Os']=='linux' and info['Architecture']=='amd64', 'IMAGE_PLATFORM')
        check(info['Config']['User']=='10001:10001', 'IMAGE_UID')
        check(info['Config']['Entrypoint']==['python','-B','validation/docker_release_gate_v330_v3.py'], 'IMAGE_GATE_ENTRYPOINT')
        check(spec['image'] in info['RepoDigests'] and info['Id']==proof['configDigest'], 'ACTUAL_PULL_IDENTITY')
        check(shutil.disk_usage(root).free >= 30*1024**3, 'POST_PULL_DISK_RESERVE_30G')
        save(root/'evidence/host/IMAGES.json', {'gate':spec['image']})
        save(root/'evidence/host/SOURCE-AFTER-VERIFY.json',source_identity(root/'source'))
        receipt.update(status='PASS',registryProof=proof,pulledConfig=info['Id'],imageBytes=info['Size'])
    except BaseException as error:
        receipt['error']=redacted(type(error).__name__+': '+str(error)); raise
    finally:
        save(root/'evidence/host/GATE-REUSE-VERIFICATION.json',receipt)
        if auth.is_dir() and auth.parent==root: shutil.rmtree(auth)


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
    call(driver_argv(mode, image, root), root, 'driver-' + mode, cwd=root / 'source', timeout=480 if mode in ('selfcheck','collect') else 180)
    if mode == 'selfcheck':
        call(['sudo', '-n', '/usr/bin/python3.12', '-B', str(Path(__file__).resolve()), 'verify-current', '--root', str(root)], root, 'verify-current', timeout=90)


def required_inventory(source=None):
    """Read frozen catalogs/AST only. No product test is loaded or executed here."""
    import ast
    source = Path(source or HERE/'package/candidate')
    def load(name): return json.loads((source/'validation'/name).read_bytes())
    current_ids=load('v330_gate_current_ids_v3.json')
    history=load('v330_gate_history_ids.json')
    jobs=[{'name':n,'kind':'unittest','expected':s['ids']} for n,s in current_ids.items()]
    jobs += [{'name':'notice-process-restart','kind':'json','expected':None},
             {'name':'full-current-2565','kind':'regression','expected':None}]
    jobs += [{'name':n,'kind':'history','expected':s['ids']} for n,s in history.items()]
    jobs += [{'name':'document-history-ten','kind':'document','expected':None}]
    jobs += [{'name':'document-negative-'+n,'kind':'negative','expected':n} for n in ('empty','missing','not-executed')]
    jobs += [{'name':'browser-'+n,'kind':'json','expected':None} for n in ('reader','successor')]
    names=['one-'+str(n) for n in (100,500,1000,10000)]+['hundred-tasks']
    names += [str(n)+'-'+str(reg)+'-'+str(tasks) for n,reg in ((10000,31069),(10000,100000)) for tasks in (False,True)]
    jobs += [{'name':'resource-'+n,'kind':'resource','expected':None} for n in names]
    jobs += [{'name':'large-first-preview','kind':'preview','expected':None}]
    prior=load('v330_gate_prior_ids.json')['ids']
    platform_ids=[]
    for name in ('test_sandbox_execution_transport','test_google_writer_prewrite_stage_contract'):
        module=ast.parse((source/(name+'.py')).read_bytes())
        for cls in [x for x in module.body if isinstance(x,ast.ClassDef)]:
            for method in [x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name.startswith('test_')]:
                if any(isinstance(x,ast.Attribute) and x.attr in ('skipUnless','skipTest') for x in ast.walk(method)):
                    platform_ids.append(name+'.'+cls.name+'.'+method.name)
    methods=next(ast.literal_eval(n.value) for n in ast.parse((source/'validation/v330_gate_document_history.py').read_bytes()).body
                 if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='METHODS' for t in n.targets))
    replace={'test_text_newlines_are_portable_and_binary_is_byte_exact','test_github_and_render_require_current_and_historical_checks'}
    docs=[('validation.v329_completed_test_document_release_integrity_v1' if n in replace else 'test_document_release_integrity_v1')+'.DocumentReleaseIntegrity.'+n for n in methods]
    result={'gateJobs':jobs,'current':current_ids,'regression':prior,'routedSlots':load('v330_gate_mapping_v3.json')['slots'],
            'history':history,'document':docs,'platform':platform_ids,
            'targeted':json.loads((HERE/'package/TARGETED-IDS.json').read_bytes()),
            'scope':'all','strictLinux':True,'targetResourceAcceptance':'NOT_RUN'}
    check(len(jobs)==57 and sum(len(s['ids']) for s in current_ids.values())==142, 'CURRENT_OR_GATE_CATALOG_COUNT')
    check(len(prior)==2565 and len(result['routedSlots'])==16 and len(history)==25 and sum(len(s['ids']) for s in history.values())==84, 'REGRESSION_HISTORY_COUNT')
    check(len(docs)==10 and len(platform_ids)==10 and set(platform_ids)<=set(prior) and len(result['targeted'])==18,'PLATFORM_DOCUMENT_TARGETED_COUNT')
    return result


def container_contract(info,folder,image):
    check(info['Config']['Image']==image and info['Config']['User']=='10001:10001','FULL_IMAGE_UID')
    h=info['HostConfig']
    check(h['Memory']==12*1024**3 and h['NanoCpus']==3*10**9 and h['ShmSize']==1024**3,'FULL_CGROUP_LIMITS')
    check(h['ReadonlyRootfs'] is True and h['NetworkMode']=='none' and h['Tmpfs']=={'/tmp':'rw,nosuid,nodev,size=8g'},'FULL_ISOLATION')
    mounts=[m for m in info['Mounts'] if m['Type']=='bind']
    check(len(mounts)==2 and {m['Destination'] for m in mounts}=={'/evidence','/gate-inputs/closure'},'FULL_MOUNT_SET')
    for m in mounts:
        expected=folder if m['Destination']=='/evidence' else HERE/'package/closure'
        check(Path(m['Source']).resolve()==expected.resolve() and m['RW'] is (m['Destination']=='/evidence'),'FULL_MOUNT_IDENTITY')


def stop_owned(root,folder,image):
    """Only quiesce a current-run container after immutable ID/name/image proof."""
    ledger=folder/'host-commands.json'
    if not ledger.is_file(): return
    rows=json.loads(ledger.read_bytes())
    creates=[r for r in rows if r.get('args',[])[:2]==['docker','create'] and r.get('exitCode')==0]
    check(len(creates)<=1,'MULTIPLE_OWNED_CREATES')
    if not creates:return
    r=creates[0];target=r['stdout'].strip();args=r['args'];name=args[args.index('--name')+1]
    check(re.fullmatch('[0-9a-f]{64}',target) and re.fullmatch(r'pqm-v330-(?:v3|extra)-[0-9a-f]{16}',name),'STOP_OWNERSHIP_LEDGER')
    info=json.loads(call(['docker','inspect',target],root,'quiesce-'+name,timeout=30))[0]
    check(info['Id']==target and info['Name'].lstrip('/')==name and info['Config']['Image']==image,'STOP_OWNERSHIP_IDENTITY')
    container_contract(info,folder,image) if name.startswith('pqm-v330-extra-') or folder.name=='full-gate' else None
    if info['State']['Running']:
        call(['docker','stop','--time','10',target],root,'stop-'+name,timeout=30)
        call(['docker','wait',target],root,'stop-wait-'+name,timeout=30)
        after=json.loads(call(['docker','inspect',target],root,'stopped-'+name,timeout=30))[0]
        check(after['State']['Running'] is False,'OWNED_CONTAINER_NOT_STOPPED')


def history_path_binding(root,create=False):
    # Frozen history receipts store /evidence/gate/... and the external checker
    # resolves that absolute path. Map it to the very same owned host files.
    # No receipt bytes, accounting routines or Docker mounts are changed.
    alias=Path('/evidence');target=(root/'evidence/containers/full-gate').resolve()
    if create:
        check(not alias.exists() and not alias.is_symlink(),'HOST_EVIDENCE_PATH_ALREADY_OCCUPIED')
        alias.symlink_to(target,target_is_directory=True)
    check(alias.is_symlink() and alias.readlink()==target,'HOST_EVIDENCE_ALIAS_IDENTITY')
    check(alias.resolve()==target,'HOST_EVIDENCE_ALIAS_RESOLUTION')
    receipt=root/'evidence/host/HISTORY-PATH-BINDING.json'
    proof={'status':'PASS','alias':str(alias),'target':str(target),'receiptBytesChanged':False,'createdByCurrentRun':True,'root':str(root)}
    if not create:check(receipt.is_file() and json.loads(receipt.read_bytes())==proof,'HOST_EVIDENCE_ALIAS_OWNER_RECEIPT')
    save(receipt,proof)


def full_gate(root):
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
    current(root)  # Current run root and its four fresh immutable-ID receipts only.
    required=required_inventory();save(root/'evidence/host/REQUIRED-INVENTORIES.json',required)
    check(os.getuid()==0,'ROOT_HOST_COLLECTOR_REQUIRED')
    history_path_binding(root,create=True)
    args=driver_argv('gate',image,root)
    timeout=False
    with (root/'evidence/host/full-gate.stdout.log').open('w') as out,(root/'evidence/host/full-gate.stderr.log').open('w') as err:
        p=subprocess.Popen(args,cwd=root/'source',stdout=out,stderr=err,start_new_session=True)
        try: code=p.wait(timeout=240*60)
        except subprocess.TimeoutExpired:
            timeout=True;os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=10)
            code=p.returncode
        finally:
            save(root/'evidence/host/driver-gate.json',{'argv':args,'exitCode':p.returncode,'timeout':timeout,'deadlineSeconds':240*60})
            if timeout:stop_owned(root,root/'evidence/containers/full-gate',image)
    check(not timeout and code==0,'FULL_GATE_FAIL_OR_TIMEOUT')
    verify_full(root,required)


def verify_full(root,required=None):
    sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
    from validation.v330_gate_artifacts_v3 import verify
    required=required or required_inventory()
    folder=root/'evidence/containers/full-gate';output=folder/'gate'
    plan=json.loads((output/'PLAN.json').read_bytes())
    check(plan['scope']=='all' and plan['strictLinux'] is True,'FULL_SCOPE_STRICT_REQUIRED')
    actual=[{k:j.get(k) for k in ('name','kind','expected')} for j in plan['jobs']]
    check(actual==required['gateJobs'],'FULL_REQUIRED_PLAN_MISMATCH')
    history_path_binding(root)
    proof=verify(output)
    prior=json.loads((output/'full-current/results.json').read_bytes())
    for id in required['platform']:
        rows=[r for r in prior['outcomes'] if r['id']==id]
        check(rows and all(r['status']=='PASS' for r in rows),'PLATFORM_MUST_EXECUTE:'+id)
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
    latest=folder/'container-inspect-always-after-logs.json'
    info=json.loads((latest if latest.is_file() else folder/'container-inspect-after-logs.json').read_bytes())[0]
    container_contract(info,folder,image)
    receipt={'status':'PASS','artifactProof':proof,'platformExecuted':10,'targetResourceAcceptance':'NOT_RUN'}
    save(root/'evidence/host/FULL-GATE-ACCOUNTING.json',receipt)
    return receipt


SUPPLEMENT_CODE = '''import contextlib,json,os,pathlib,sys,unittest
from validation.v330_gate_core import run
out=pathlib.Path('/evidence');required=json.loads(sys.argv[1]);assert len(required)==18
os.environ['PQM_CI_E1_R1_PROOFS']=str(out/'fixtures')
suite=unittest.defaultTestLoader.loadTestsFromName('validation.test_ci_e1_r1_v4')
with (out/'test.log').open('w',encoding='utf-8') as log,contextlib.redirect_stderr(log):
 result=run(suite,required,out/'results.json')
raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)
'''


def supplement_collect(root,primary):
    sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
    from validation.v330_ci_driver_v4 import identity,inspect_current,collect_logs
    from validation.v330_gate_accounting_v3 import actual
    folder=root/'evidence/targeted18';target=primary['containerId'];commands=[]
    def docker(args,check=True):
        p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=60)
        commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
        save(folder/'host-commands-always.json',commands)
        if check and p.returncode:raise RuntimeError('SUPPLEMENT_DOCKER_FAILED')
        return p
    result={'status':'FAIL'}
    try:
        before=inspect_current(docker,folder,'inspect-always',target)
        logs=collect_logs(docker,folder,'container-always',target)
        after=inspect_current(docker,folder,'inspect-always-after-logs',target)
        check(before is not None and after is not None,'SUPPLEMENT_CURRENT_INSPECT')
        run=identity(after)
        check(run==identity(before) and run['id']==target and run['name']==primary['container'],'SUPPLEMENT_RUN_IDENTITY')
        if 'containerIdentity' in primary: check(run==primary['containerIdentity'],'SUPPLEMENT_PRIOR_RUN_IDENTITY')
        check(after['State']['Running'] is False and after['State']['ExitCode']==0 and after['State']['OOMKilled'] is False and primary['waitExitCode']==0,'SUPPLEMENT_ACTUAL_OUTCOME')
        container_contract(after,folder,primary['image'])
        check(after['Config']['Entrypoint']==['python'] and after['Config']['Cmd']==['-B','-c',SUPPLEMENT_CODE,json.dumps(required_inventory()['targeted'])],'SUPPLEMENT_COMMAND_IDENTITY')
        check(logs['status']=='PASS' and logs['exitCode']==0,'SUPPLEMENT_LOGS_REQUIRED')
        file=folder/logs['logFile'];check(file.stat().st_size==logs['bytes'] and digest(file)==logs['sha256'],'SUPPLEMENT_LOG_BYTES')
        proof=actual(json.loads((folder/'results.json').read_bytes()),required_inventory()['targeted'],0)
        check((folder/'test.log').is_file() and (folder/'fixtures').is_dir(),'SUPPLEMENT_CHILD_EVIDENCE')
        check(all(p.stat().st_uid==10001 for p in folder.rglob('*') if p.is_file() and p.name not in ('EXTERNAL-SUPPLEMENT.json','SUPPLEMENT-ALWAYS.json','host-commands.json','host-commands-always.json') and not p.name.startswith(('inspect-','container-always'))),'SUPPLEMENT_PERSISTED_UID')
        result.update(status='PASS',containerIdentity=run,accounting=proof,logs=logs)
    finally:save(folder/'SUPPLEMENT-ALWAYS.json',result)
    return result


def supplement(root):
    current(root);verify_full(root)
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
    folder=root/'evidence/targeted18';folder.mkdir();os.chown(folder,10001,10001)
    name='pqm-v330-extra-'+uuid.uuid4().hex[:16];state={'status':'FAIL','image':image,'container':name}
    commands=[]
    def docker(args,timeout=60):
        try:
            p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=timeout)
            commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr})
            check(p.returncode==0,'SUPPLEMENT_DOCKER_COMMAND');return p.stdout.strip()
        finally:save(folder/'host-commands.json',commands)
    try:
        args=['create','--name',name,'--network','none','--read-only','--user','10001:10001',
              '--memory','12g','--cpus','3','--shm-size','1g','--tmpfs','/tmp:rw,nosuid,nodev,size=8g',
              '--mount','type=bind,src='+str(folder)+',dst=/evidence',
              '--mount','type=bind,src='+str((HERE/'package/closure').resolve())+',dst=/gate-inputs/closure,readonly',
              '--entrypoint','python',image,'-B','-c',SUPPLEMENT_CODE,json.dumps(required_inventory()['targeted'])]
        state['containerId']=docker(args);save(folder/'EXTERNAL-SUPPLEMENT.json',state)
        docker(['start',state['containerId']]);state['waitExitCode']=int(docker(['wait',state['containerId']],240))
        state.update(supplement_collect(root,state))
    finally:
        # Failed waits must not leave an owned writer racing export.
        try:stop_owned(root,folder,image)
        finally:save(folder/'EXTERNAL-SUPPLEMENT.json',state)
    check(state['status']=='PASS','SUPPLEMENT_NOT_PASS')


def collect(root):
    check((root/'evidence/host/IMAGES.json').is_file() and (root/'source').is_dir(),'GATE_NOT_RUN')
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate'];errors=[]
    # Independent collection attempts retain diagnostics from every available contour.
    for folder in [*(root/'evidence/containers').glob('*'),root/'evidence/targeted18']:
        try:stop_owned(root,folder,image)
        except BaseException as e:errors.append('quiesce '+folder.name+': '+repr(e))
    for name,operation in [
        ('driver',lambda:probe(root,'collect')),
        ('retention',lambda:current(root)),
        ('full',lambda:verify_full(root)),
        ('targeted',lambda:supplement_collect(root,json.loads((root/'evidence/targeted18/EXTERNAL-SUPPLEMENT.json').read_bytes()))),
        ('postidentity',lambda:save(root/'evidence/host/SOURCE-POSTIDENTITY.json',source_identity(root/'source')))]:
        try:operation()
        except BaseException as e:errors.append(name+': '+repr(e))
    save(root/'evidence/host/EXTERNAL-COLLECTION.json',{'status':'FAIL' if errors else 'PASS','errors':errors})
    check(not errors,'EXTERNAL_COLLECTION_INCOMPLETE')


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
    alias=Path('/evidence');owner=evidence/'host/HISTORY-PATH-BINDING.json'
    if owner.is_file():
        proof=json.loads(owner.read_bytes())
        if proof.get('createdByCurrentRun') is True and proof.get('root')==str(root) and alias.is_symlink() and alias.readlink()==(root/'evidence/containers/full-gate').resolve():
            alias.unlink()  # Only our owned ephemeral host mapping, after seal/export.


def main():
    p = argparse.ArgumentParser(); p.add_argument('phase', choices=['prepare', 'verify-image', 'selfcheck', 'gate', 'supplement', 'collect', 'verify-current', 'export']); p.add_argument('--root', required=True)
    a = p.parse_args(); root = Path(a.root).resolve()
    check(root.is_dir() and (root / 'OWNER.json').is_file(), 'OWNED_CURRENT_RUN_ROOT_REQUIRED')
    if a.phase == 'verify-current': current(root); return
    if a.phase == 'export': export(root); return
    record = {'phase': a.phase, 'status': 'FAIL', 'startedAt': time.time()}
    try:
        {'prepare': prepare, 'verify-image': verify_image, 'selfcheck': lambda r: probe(r, 'selfcheck'), 'gate': full_gate, 'supplement': supplement, 'collect': collect}[a.phase](root)
        record['status'] = 'PASS'
    except BaseException as e:
        record['error'] = redacted(type(e).__name__ + ': ' + str(e)); raise
    finally:
        record['finishedAt'] = time.time()
        save(root / 'evidence/host' / ('PHASE-' + a.phase + '.json'), record)


if __name__ == '__main__':
    main()
