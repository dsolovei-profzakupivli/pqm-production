"""Manual retention-only CI orchestration; not a deployment mechanism."""
from pathlib import Path, PurePosixPath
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


def ancestry(git, ci, ci_tree, product):
    check(product == '2a81abdde120149860c1809b115428922a703fe9', 'EXACT_PRODUCT_AS')
    check(git('rev-parse', 'HEAD') == ci and git('rev-parse', 'HEAD^{tree}') == ci_tree, 'CI_IDENTITY')
    chain = [ci, 'eda8335feaa8387b60585f552f6f5d3761da71d3',
             'bcd2c984c504edec6d0f96c7c0a144d29caefc74',
             'bac2de511eaf32eaf2b9c0bf56d9b9e4732f9683', product, CONFIG['baseCommit']]
    for child, parent in zip(chain, chain[1:]):
        check(git('rev-list', '--parents', '-n', '1', child).split() == [child, parent], 'EXACT_ANCESTRY:' + child)
    for commit, tree in [(chain[1], '1bd445993b1d7f2ab9d811f9df5fecb8273d370e'),
                         (chain[2], '7fa1ce01e52527e59684be9d9931af283fc942d1'),
                         (chain[3], 'a8c6200c452ebd611daa8c24aaa0bbf0a36a0ffe'),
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
    check(os.environ['OPERATION'] == 'retention-only', 'RETENTION_ONLY')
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


def builder_ready(output, name):
    # buildx inspect has no --format option; validate its documented plain output.
    fields = {}
    for line in output.splitlines():
        key, sep, value = line.strip().partition(':')
        if sep: fields.setdefault(key, []).append(value.strip())
    check(fields.get('Name', [None])[0] == name, 'BUILDER_NAME')
    check(fields.get('Driver') == ['docker-container'], 'BUILDER_DRIVER')
    check(fields.get('Status') and all(s == 'running' for s in fields['Status']), 'BUILDER_NOT_RUNNING')
    platforms = [p.strip().rstrip('*') for v in fields.get('Platforms', []) for p in v.split(',')]
    check('linux/amd64' in platforms, 'BUILDER_AMD64_UNAVAILABLE')


def primary_origin(archive, spec):
    check(spec['rebuildAllowed'] is False, 'INPUT_REBUILD_FORBIDDEN')
    check(digest(archive) == spec['archiveSHA256'], 'ORIGIN_ARCHIVE_DIGEST')
    files = {}; selected = {}
    wanted = {'MANIFEST.json', 'SEAL.sha256', 'host/build-input.json', 'host/build-input-logs.json',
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
    identity = item('IDENTITY.json'); metadata = item('build-input.json'); log = item('build-input-logs.json')
    check(identity['ciSHA'] == spec['originCICommit'] and identity['ciTree'] == spec['originCITree'], 'ORIGIN_CI_IDENTITY')
    check(identity['productSHA'] == '2a81abdde120149860c1809b115428922a703fe9' and identity['productTree'] == CONFIG['productTree'], 'ORIGIN_PRODUCT_IDENTITY')
    check(item('PHASE-prepare.json')['status'] == 'PASS' and item('SOURCE-BEFORE.json') == {'status': 'PASS', 'tree': CONFIG['productTree'], 'files': 1452}, 'ORIGIN_SOURCE_PREPARATION')
    check(log['exitCode'] == 0 and '--push' in log['argv'] and '--provenance=mode=max' in log['argv'], 'ORIGIN_INPUT_BUILD_NOT_SUCCESSFUL')
    builder = item('BUILDER.json')
    check(builder['driver'] == 'docker-container' and builder['bootstrap'] == 'PASS' and log['argv'][log['argv'].index('--builder') + 1] == builder['name'], 'ORIGIN_BUILD_BACKEND')
    check(metadata['containerimage.digest'] == spec['image'].split('@')[1], 'ORIGIN_IMAGE_DIGEST')
    expected_tag = CONFIG['registry']['input'] + ':' + identity['productSHA'] + '-' + spec['originRunId'] + '-' + spec['originAttempt']
    check(metadata['image.name'] == expected_tag and log['argv'][log['argv'].index('-t') + 1] == expected_tag, 'ORIGIN_RUN_TAG')
    env = metadata['buildx.build.provenance']['invocation']['environment']
    check(env['github_run_id'] == spec['originRunId'] and env['github_run_attempt'] == spec['originAttempt'] and env['github_workflow_sha'] == spec['originCICommit'], 'ORIGIN_METADATA_RUN')
    inputs = env['github_event_payload']['inputs']
    check(inputs['product_sha'] == identity['productSHA'] and inputs['product_tree'] == CONFIG['productTree'] and inputs['package_manifest_sha256'] == CONFIG['packageManifestSHA256'], 'ORIGIN_SOURCE_INPUTS')
    return {'role': 'PRIMARY_BUILD_RECEIPT', 'runId': spec['originRunId'], 'attempt': spec['originAttempt'],
            'ciSHA': spec['originCICommit'], 'archiveSHA256': spec['archiveSHA256'], 'manifestSEAL': spec['manifestSEAL'],
            'sealedMembers': len(expected), 'originalMetadata': metadata, 'originalMetadataSHA256': files['host/build-input.json']['sha256'],
            'originalBuildLogSHA256': files['host/build-input-logs.json']['sha256'], 'inputBuildExitCode': log['exitCode'],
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


def build(root):
    token = os.environ.get('GHCR_TOKEN')
    check(bool(token), 'EPHEMERAL_GITHUB_TOKEN_REQUIRED')
    spec = CONFIG['inputReuse']
    origin = primary_origin(HERE / spec['evidenceFile'], spec)
    save(root / 'evidence/host/PRIMARY-INPUT-BUILD-RECEIPT.json', origin)
    verification_run = {'runId': os.environ['GITHUB_RUN_ID'], 'attempt': os.environ['GITHUB_RUN_ATTEMPT'],
                        'ciSHA': os.environ['EXPECTED_CI_SHA']}
    check(verification_run['runId'] != origin['runId'] and verification_run['attempt'] == '1', 'SEPARATE_NEW_VERIFICATION_RUN_REQUIRED')
    auth = root / 'docker-auth'; auth.mkdir(mode=0o700)
    builder = 'pqm-v330-' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
    check(bool(re.fullmatch(r'pqm-v330-[0-9]+-[0-9]+', builder)), 'UNIQUE_BUILDER_NAME')
    env = dict(os.environ, DOCKER_CONFIG=str(auth), BUILDX_CONFIG=str(auth / 'buildx'), BUILDX_BUILDER=builder)
    env.pop('GHCR_TOKEN', None)
    created = False
    try:
        names = call(['docker', 'buildx', 'ls', '--format', '{{.Name}}'], root, 'builder-list', env=env, timeout=60)
        check(builder not in [n.strip().rstrip('*') for n in names.splitlines()], 'BUILDER_NAME_CONFLICT')
        call(['docker', 'buildx', 'create', '--name', builder, '--driver', 'docker-container'],
             root, 'builder-create', env=env, timeout=60)
        created = True
        output = call(['docker', 'buildx', 'inspect', builder, '--bootstrap', '--timeout', '120s'],
                      root, 'builder-bootstrap', env=env, timeout=150)
        builder_ready(output, builder)
        save(root / 'evidence/host/BUILDER.json', {'name': builder, 'driver': 'docker-container',
             'bootstrap': 'PASS', 'selection': 'explicit --builder on Gate build and registry verification; no input build', 'privateConfig': True})
        call(['docker', 'login', 'ghcr.io', '--username', os.environ['GITHUB_ACTOR'], '--password-stdin'], root, 'registry-login', env=env, stdin=token, timeout=60)
        identity = json.loads((root / 'evidence/host/IDENTITY.json').read_bytes())
        check(identity['ciSHA'] == verification_run['ciSHA'] and identity['productSHA'] == origin['identity']['productSHA'], 'VERIFICATION_SOURCE_IDENTITY')
        tag = identity['productSHA'] + '-' + os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
        check(bool(re.fullmatch(r'[0-9a-f]{40}-[0-9]+-[0-9]+', tag)), 'UNIQUE_RUN_TAG')
        labels = ['--label', 'org.opencontainers.image.revision=' + identity['productSHA'], '--label', 'pqm.source.tree=' + CONFIG['productTree'], '--label', 'pqm.package.manifest=' + CONFIG['packageManifestSHA256'], '--label', 'org.opencontainers.image.source=https://github.com/' + CONFIG['repository']]
        check(CONFIG['registry'] == {'input': 'ghcr.io/dsolovei-profzakupivli/pqm-v330-input-ci',
                                     'gate': 'ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci'}, 'REGISTRY_DESTINATION')
        verification = {'role': 'NEW_INPUT_VERIFICATION_RECEIPT', 'status': 'FAIL',
                        'verificationRun': verification_run, 'originalBuildRun': {
                            'runId': origin['runId'], 'attempt': origin['attempt'], 'ciSHA': origin['ciSHA']},
                        'image': spec['image'], 'primaryArchiveSHA256': origin['archiveSHA256'], 'rebuildAllowed': False}
        try:
            input_proof = registry_image(root, env, builder, 'input', CONFIG['registry']['input'],
                origin['originalMetadata'], verification['originalBuildRun'], expected=spec)
            verification['status'] = 'PASS'; verification['registryProof'] = input_proof
        except BaseException as error:
            verification['error'] = redacted(type(error).__name__ + ': ' + str(error)); raise
        finally:
            save(root / 'evidence/host/INPUT-REUSE-VERIFICATION.json', verification)
        images = {'input': input_proof['image']}; proofs = {'input': input_proof}
        save(root / 'evidence/host/IMAGES.json', images)
        metadata = root / 'evidence/host/build-gate.json'
        args = ['docker', 'buildx', 'build', '--builder', builder, '--platform', 'linux/amd64',
                '--progress', 'plain', '--provenance=mode=max', '--push', '--metadata-file', str(metadata),
                '-t', CONFIG['registry']['gate'] + ':' + tag, '-f', str(root / 'source/validation/Dockerfile.v330-gate-v3'),
                *labels, '--build-arg', 'PQM_INPUT_IMAGE=' + images['input'], str(root / 'source')]
        call(args, root, 'build-gate-logs', env=env, timeout=900)
        raw = json.loads(metadata.read_bytes())
        proofs['gate'] = registry_image(root, env, builder, 'gate', CONFIG['registry']['gate'], raw,
                                        verification_run, input_image=images['input'])
        images['gate'] = proofs['gate']['image']
        save(root / 'evidence/host/IMAGES.json', images)
        call(['docker', 'pull', '--platform', 'linux/amd64', images['gate']], root, 'pull-gate', env=env, timeout=300)
        info = json.loads(call(['docker', 'image', 'inspect', images['gate']], root, 'image-inspect'))[0]
        check(info['Os'] == 'linux' and info['Architecture'] == 'amd64', 'IMAGE_PLATFORM')
        check(info['Config']['User'] == '10001:10001', 'IMAGE_UID')
        check(info['Config']['Entrypoint'] == ['python', '-B', 'validation/docker_release_gate_v330_v3.py'], 'IMAGE_GATE_ENTRYPOINT')
        check(images['gate'] in info['RepoDigests'], 'PULLED_IMAGE_DIGEST')
        check(info['Id'] == proofs['gate']['configDigest'], 'PULLED_IMAGE_CONFIG_DIGEST')
        for key, value in {'org.opencontainers.image.revision': identity['productSHA'], 'pqm.source.tree': CONFIG['productTree'], 'pqm.package.manifest': CONFIG['packageManifestSHA256']}.items():
            check(info['Config']['Labels'][key] == value, 'IMAGE_PROVENANCE_LABEL')
        check(shutil.disk_usage(root).free >= 2 * 1024**3, 'POST_BUILD_DISK_RESERVE')
        save(root / 'evidence/host/SOURCE-AFTER-BUILD.json', source_identity(root / 'source'))
    finally:
        primary = sys.exc_info()[1]
        try:
            if created:
                try:
                    # Only our confirmed-created builder; published images and other caches stay intact.
                    call(['docker', 'buildx', 'rm', builder], root, 'builder-cleanup', env=env, timeout=60)
                except BaseException as error:
                    save(root / 'evidence/host/BUILDER-CLEANUP-FAIL.json',
                         {'error': redacted(type(error).__name__ + ': ' + str(error)),
                          'primaryFailurePreserved': primary is not None})
                    if primary is None: raise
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
