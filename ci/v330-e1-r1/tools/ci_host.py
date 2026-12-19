"""IMG1-v1 metadata-only packaging and addressed Linux preflight; no full Gate or deployment."""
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
    check(mode in ('selfcheck', 'collect'), 'FROZEN_DRIVER_MODE_REQUIRED')
    check(bool(re.fullmatch(r'ghcr\.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:[0-9a-f]{64}', image)), 'IMMUTABLE_GATE_IMAGE_REQUIRED')
    return ['sudo', '-n', '/usr/bin/python3.12', '-B', '-m', 'validation.v330_ci_driver_v4',
            '--mode', mode, '--image', image, '--evidence', str(root / 'evidence/containers'),
            '--closure', str(HERE / 'package/closure'), '--memory', '12g', '--cpus', '3']


def resource_limits(cpu, memory, free):
    # 12 GiB future technical workload plus 3 GiB host headroom; no new product limit.
    check(cpu >= 4 and memory >= 15 * 1024**3, 'RUNNER_CPU_OR_MEMORY_INSUFFICIENT')
    check(free >= 30 * 1024**3, 'FULL_GATE_DISK_RESERVE_30G_INSUFFICIENT')


def product_identity(stage):
    rows = json.loads((HERE / 'package/CANDIDATE-TREE.json').read_bytes())['entries']
    actual = {p.relative_to(stage).as_posix() for p in stage.rglob('*') if p.is_file() or p.is_symlink()}
    check(actual == {r['path'] for r in rows}, 'EFFECTIVE_SOURCE_FILE_SET')
    for row in rows:
        p = stage / row['path']
        check(not p.is_symlink() and blob(p.read_bytes()) == row['oid'], 'EFFECTIVE_SOURCE_BLOB')
        if sys.platform.startswith('linux'):
            check(bool(p.stat().st_mode & 0o111) == (row['mode'] == '100755'), 'EFFECTIVE_SOURCE_MODE')
    return {'status': 'PASS', 'tree': CONFIG['productTree'], 'files': len(rows)}


def ancestry(git,ci,ci_tree,product):
    check(product=='2a81abdde120149860c1809b115428922a703fe9','EXACT_PRODUCT_AS')
    check(git('rev-parse','HEAD')==ci and git('rev-parse','HEAD^{tree}')==ci_tree,'CI_IDENTITY')
    chain=[ci,'6fe56727fbdf3150473de7cfad31a47f06628f73','3a0e230036904778686b38d5ea2680fb049afc4e','5a74e21e9f03af87b56295003979c91af5c0ddf0','eda8335feaa8387b60585f552f6f5d3761da71d3','bcd2c984c504edec6d0f96c7c0a144d29caefc74','bac2de511eaf32eaf2b9c0bf56d9b9e4732f9683',product,CONFIG['baseCommit']]
    trees=['bc641d82ae247c8facc57b08d0dc3b6d5256a671','17f98e1c509bddccb5a577126e4c3cd7680bcfc4','8589b8445b6b3720a1b6758a8b83780347ee5750','1bd445993b1d7f2ab9d811f9df5fecb8273d370e','7fa1ce01e52527e59684be9d9931af283fc942d1','a8c6200c452ebd611daa8c24aaa0bbf0a36a0ffe',CONFIG['productTree']]
    for child,parent in zip(chain,chain[1:]):check(git('rev-list','--parents','-n','1',child).split()==[child,parent],'EXACT_ANCESTRY:'+child)
    for commit,tree in zip(chain[1:-1],trees):check(git('rev-parse',commit+'^{tree}')==tree,'EXACT_ANCESTOR_TREE:'+commit)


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
    check(os.environ['OPERATION'] == 'img1-metadata-linux-preflight', 'FULL_TECHNICAL_ONLY')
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
    save(root / 'evidence/host/PRODUCT-BEFORE.json', product_identity(root / 'source'))
    deliver_composite(root / 'source')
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
    expected_path = ('Dockerfile.img1-permissions' if kind=='derived' else 'delta/validation/Dockerfile.v330-gate-v4' if kind == 'composite' else 'Dockerfile' if kind == 'input' else 'validation/Dockerfile.v330-gate-v3')
    check(path in (expected_path, Path(expected_path).name), 'PROVENANCE_DOCKERFILE')
    if kind=='derived':
        check(not any(k.startswith(('build-arg:','label:','secret:','ssh:'))for k in args),'NO_UNAPPROVED_DERIVED_BUILD_ARGUMENTS')
        dependencies=(definition.get('resolvedDependencies',[])if 'buildDefinition'in slsa else slsa.get('materials',[]))
        packaging_graph(graph,dependencies)
    elif kind == 'composite':
        required_args={'PQM_VALIDATION_MANIFEST_SHA256':CONFIG['composite']['manifestSHA256'],
            'PQM_EFFECTIVE_SOURCE_TREE':CONFIG['composite']['effectiveTree'],'PQM_VALIDATION_DELTA_TREE':CONFIG['composite']['validationTree']}
        for key,value in required_args.items():check(args.get('build-arg:'+key)==value,'COMPOSITE_PROVENANCE_ARG:'+key)
        # FROM is literal in the sealed Dockerfile. Require an exact base reference
        # in max LLB/resolved materials, mapped through the verified index/runtime.
        graph_text=json.dumps(graph,sort_keys=True)
        dependencies=(definition.get('resolvedDependencies',[]) if 'buildDefinition' in slsa else slsa.get('materials',[]))
        check(base_binding(graph_text,dependencies),'COMPOSITE_PROVENANCE_BASE')
        def no_exec(value):
            if isinstance(value,dict):
                check('exec' not in value,'UNEXPECTED_COMPOSITE_RUN_DEPENDENCY_REINSTALL')
                for child in value.values():no_exec(child)
            elif isinstance(value,list):
                for child in value:no_exec(child)
        no_exec(graph)
        for key,value in image_labels(kind).items():
            if 'label:'+key in args:check(args['label:'+key]==value,'COMPOSITE_LABEL_ARG:'+key)
    else:
        for key,value in image_labels(kind).items():check(args.get('label:'+key)==value,'PROVENANCE_SOURCE_LABEL:'+key)
        if kind!='input':check(args.get('build-arg:PQM_INPUT_IMAGE')==input_image,'PROVENANCE_IMMUTABLE_INPUT_FROM')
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
    for key,value in image_labels(kind).items():
        check(image_config['config']['Labels'].get(key)==value,'REGISTRY_CONFIG_SOURCE_LABEL:'+key)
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


def manifest_data():
    path=HERE/CONFIG['composite']['manifest'];check(digest(path)==CONFIG['composite']['manifestSHA256'],'VALIDATION_MANIFEST_SHA')
    check((path.parent/'VALIDATION-SEAL.sha256').read_text().split()==[CONFIG['composite']['manifestSHA256'],'VALIDATION-MANIFEST.json'],'VALIDATION_MANIFEST_SEAL')
    data=json.loads(path.read_bytes());check(digest(HERE/CONFIG['composite']['contract'])==CONFIG['composite']['contractSHA256'],'SEALED_R1_CONTRACT')
    contract=json.loads((HERE/CONFIG['composite']['contract']).read_bytes())
    from ci_integrity import tree
    check(data['product']['AS']=='2a81abdde120149860c1809b115428922a703fe9' and data['product']['tree']==CONFIG['productTree'] and len(data['product']['files'])==1452,'PRODUCT_BINDING')
    check(tree(data['product']['files'])==data['product']['tree'],'SEPARATE_PRODUCT_TREE')
    rows=data['validation']['files'];check(len(rows)==19 and tree(rows)==data['validation']['tree']==CONFIG['composite']['validationTree'],'VALIDATION19_TREE')
    check(len({x['path'] for x in data['product']['files']+rows})==1471 and tree(data['product']['files']+rows)==data['effective']['tree']==CONFIG['composite']['effectiveTree'],'COMPOSITE1471_TREE')
    check(contract['productAS']==data['product']['AS'] and contract['productTree']==data['product']['tree'] and contract['validationTree']==data['validation']['tree'] and contract['effectiveTree']==data['effective']['tree'] and contract['validationManifestSha256']==CONFIG['composite']['manifestSHA256'],'R1_IDENTITY_BINDING')
    check(len(contract['separateR1Tests']['ids'])==len(set(contract['separateR1Tests']['ids']))==10 and contract['linuxBlockingAddition']['allowSkip'] is False,'MANDATORY_R1_TEN')
    check(contract['linuxBlockingAddition']['command']==['python','-B','validation/v330_lnx3_r1_checks.py','--require-linux','--output','/evidence/lnx3-r1/results.json'],'EXACT_R1_COMMAND')
    return data,contract


def deliver_composite(stage):
    data,_=manifest_data();delta=HERE/'composite/delta'
    check({p.relative_to(delta).as_posix() for p in delta.rglob('*') if p.is_file() or p.is_symlink()}=={x['path'] for x in data['validation']['files']},'EXACT_DELIVERED19')
    for row in data['validation']['files']:
        source=delta/row['path'];dest=stage/row['path']
        check(not source.is_symlink() and digest(source)==row['sha256'] and blob(source.read_bytes())==row['oid'],'VALIDATION_FILE_BYTES')
        check(not dest.exists() and not dest.is_symlink() and dest.resolve().is_relative_to(stage.resolve()),'PRODUCT_OVERLAY_FORBIDDEN')
        dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,dest)


def source_identity(stage):
    import importlib.util
    spec=importlib.util.spec_from_file_location('accepted_composite_verifier',stage/'validation/v330_gate_source_v4.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.verify(stage,HERE/CONFIG['composite']['manifest'],CONFIG['composite']['manifestSHA256'])


def image_labels(kind):
    if kind in ('composite','derived'):return {
        'org.opencontainers.image.revision':'validation-v4:'+CONFIG['composite']['manifestSHA256'],
        'org.opencontainers.image.source':'','pqm.source.tree':CONFIG['composite']['effectiveTree'],'pqm.package.manifest':'',
        'pqm.product.package.manifest':CONFIG['packageManifestSHA256'],'pqm.product.as':'2a81abdde120149860c1809b115428922a703fe9',
        'pqm.product.tree':CONFIG['productTree'],'pqm.validation.manifest.sha256':CONFIG['composite']['manifestSHA256'],
        'pqm.validation.tree':CONFIG['composite']['validationTree']}
    return {'org.opencontainers.image.revision':'2a81abdde120149860c1809b115428922a703fe9','pqm.source.tree':CONFIG['productTree'],
            'pqm.package.manifest':CONFIG['packageManifestSHA256'],'org.opencontainers.image.source':'https://github.com/'+CONFIG['repository']}


def base_binding(graph_text,dependencies,expected=None):
    import urllib.parse
    expected=expected or CONFIG['gateReuse'];image=expected['image'];repo=image.split('@')[0]
    permitted={image,repo+'@'+expected['runtimeManifestDigest']};sources=[]
    def walk(value):
        if isinstance(value,dict):
            source=value.get('source')
            if isinstance(source,dict) and isinstance(source.get('identifier'),str) and source['identifier'].startswith('docker-image://'):
                sources.append(source['identifier'].removeprefix('docker-image://'))
            for child in value.values():walk(child)
        elif isinstance(value,list):
            for child in value:walk(child)
    walk(json.loads(graph_text))
    # Only actual LLB source identifiers count, never an unrelated label/string.
    if not sources or not set(sources)<=permitted:return False
    material_found=False
    for dep in dependencies:
        uri=urllib.parse.unquote(dep.get('uri',''))
        if not uri.startswith('pkg:docker/'):continue
        name=uri.removeprefix('pkg:docker/').split('?',1)[0].split('@',1)[0]
        if name!=repo:return False
        value=dep.get('digest',{}).get('sha256')
        if value not in (image.split(':')[-1],expected['runtimeManifestDigest'].split(':')[-1]):return False
        query=urllib.parse.parse_qs(uri.partition('?')[2])
        if 'digest' in query and query['digest']!=['sha256:'+value]:return False
        material_found=True
    return not dependencies or material_found


def builder_ready(output,name):
    fields={}
    for line in output.splitlines():
        key,sep,value=line.strip().partition(':')
        if sep:fields.setdefault(key,[]).append(value.strip())
    check(fields.get('Name',[None])[0]==name and fields.get('Driver')==['docker-container'],'EXPLICIT_DOCKER_CONTAINER_BUILDER')
    check(fields.get('Status') and all(s=='running' for s in fields['Status']),'BUILDER_NOT_RUNNING')
    check(any('linux/amd64' in p for p in fields.get('Platforms',[])),'BUILDER_AMD64_REQUIRED')


def require_tag_absent(root,env,builder,tag):
    args=['docker','buildx','--builder',builder,'imagetools','inspect',tag]
    p=subprocess.run(args,env=env,capture_output=True,text=True,timeout=60)
    save(root/'evidence/host/TAG-ABSENCE.json',{'argv':args,'exitCode':p.returncode,'stdout':redacted(p.stdout),'stderr':redacted(p.stderr)})
    text=(p.stdout+' '+p.stderr).lower()
    check(p.returncode!=0 and ('not found' in text or 'manifest unknown' in text) and not any(x in text for x in ('unauthorized','denied','forbidden','timeout','timed out')),'TAG_EXISTING_OR_ABSENCE_UNPROVEN')


def packaging_contract():
    c=json.loads((HERE/CONFIG['packaging']['contract']).read_bytes())
    check(digest(HERE/CONFIG['packaging']['contract'])==CONFIG['packaging']['contractSHA256'],'PACKAGING_CONTRACT_SHA')
    check(c['schema']=='pqm-img1-metadata-packaging-provenance-v1'and c['version']==1,'PACKAGING_V1_ONLY')
    check(c['productAS']=='2a81abdde120149860c1809b115428922a703fe9'and c['productTree']==CONFIG['productTree']and c['validationTree']==CONFIG['composite']['validationTree']and c['effectiveTree']==CONFIG['composite']['effectiveTree']and c['validationManifestSHA256']==CONFIG['composite']['manifestSHA256'],'PACKAGING_SOURCE_BINDINGS')
    check(c['base']['image']=='ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:33ad0efe2c0d142f59cff2cec5cf75657515deff77445087070e5bbe5017de3d'and c['base']['buildStatus']=='PASS'and c['base']['runtimeStatus']=='FAIL','BASE_BUILD_PASS_RUNTIME_FAIL_RETAINED')
    check(c['recipe']['execArgs']==['/usr/bin/chmod','0555','/gate-provenance']and c['recipe']['execUser']=='0:0'and c['runtimeUser']=='10001:10001','SINGLE_METADATA_OPERATION')
    check(c['recipe']['path']==CONFIG['packaging']['recipe']=='composite/Dockerfile.img1-permissions'and c['recipe']['cwd']=='/app'and c['filesystem']['type']=='directory','SERVICE_RECIPE_OUTSIDE_SOURCE')
    before=c['filesystem']['before'];after=c['filesystem']['after']
    check(c['filesystem']['path']=='gate-provenance'and before['mode']==0o444 and before['uid']==before['gid']==0 and after==dict(before,mode=0o555),'ONLY_DIRECTORY_MODE_CHANGE')
    check(c['filesystem']['newEntries']==1 and c['filesystem']['regularFilesChanged']==c['filesystem']['sourceFilesChanged']==0 and c['filesystem']['whiteoutsAllowed']is False and c['filesystem']['manifestChanged']is False,'NO_SOURCE_OR_MANIFEST_MUTATIONS')
    check(c['registry']['inheritedLayerCount']==37 and c['registry']['newLayerCount']==1 and len(c['registry']['baseLayers'])==len(c['registry']['baseDiffIDs'])==37,'EXACT_37_PLUS_1')
    recipe=(HERE/CONFIG['packaging']['recipe']).read_bytes()
    expected=('FROM '+c['base']['image']+'\nUSER 0:0\nRUN ["/usr/bin/chmod", "0555", "/gate-provenance"]\nUSER 10001:10001\n').encode()
    check(recipe==expected and digest(HERE/CONFIG['packaging']['recipe'])==c['recipe']['sha256']==CONFIG['packaging']['recipeSHA256'],'EXACT_PACKAGING_RECIPE')
    return c


def packaging_graph(graph,dependencies):
    c=packaging_contract();check(isinstance(dependencies,list)and len(dependencies)==1,'DERIVED_RESOLVED_BASE_REQUIRED')
    check(base_binding(json.dumps(graph),dependencies,c['base']),'DERIVED_EXACT_BASE_LLB')
    executions=[]
    def walk(value):
        if isinstance(value,dict):
            check(not any(k in value for k in ('file','copy','mkdir','mkfile','rm','symlink','merge','diff','build')),'UNAPPROVED_DERIVED_BUILD_OPERATION')
            if'exec'in value:executions.append(value['exec'])
            for child in value.values():walk(child)
        elif isinstance(value,list):
            for child in value:walk(child)
    walk(graph);check(len(executions)==1,'EXACTLY_ONE_DERIVED_EXEC')
    execute=executions[0];check(set(execute)<= {'meta','mounts','network','security'},'UNAPPROVED_EXEC_OPTIONS')
    meta=execute['meta'];check(meta['args']==c['recipe']['execArgs']and meta.get('user')=='0:0'and meta.get('cwd')=='/app','EXACT_CHMOD_ARGV_USER_CWD')
    check(set(meta)<= {'args','user','cwd','env','removeMountStubsRecursive'},'UNAPPROVED_EXEC_META')
    check(hashlib.sha256(json.dumps(meta.get('env'),separators=(',',':')).encode()).hexdigest()==c['recipe']['baseEnvSHA256'],'UNCHANGED_BUILD_ENV')
    mounts=execute['mounts'];check(len(mounts)==1 and mounts[0].get('dest')=='/'and not mounts[0].get('readonly',False)and not mounts[0].get('selector',''),'ROOT_BIND_ONLY')
    check(set(mounts[0])<= {'dest','readonly','selector','input','output','mountType'}and mounts[0].get('mountType',0)in(0,'BIND'),'NO_SECRET_CACHE_SSH_OR_EXTRA_MOUNTS')
    check(execute.get('network',0)in(0,'UNSET','NONE')and execute.get('security',0)in(0,'SANDBOX'),'NO_INSECURE_EXEC')
    return {'contract':'IMG1-v1','execs':1,'argv':meta['args'],'base':c['base']['image'],'unexpectedExecs':0}


def composite_origin(archive,c):
    spec=c['base'];check(digest(archive)==spec['archiveSHA256'],'COMPOSITE_ORIGIN_ARCHIVE_SHA')
    files={};selected={}
    wanted={'MANIFEST.json','SEAL.sha256','host/build-composite.json','host/build-composite-logs.json','host/IDENTITY.json','host/SOURCE-BEFORE.json','host/PHASE-build.json','host/PHASE-prepare.json','host/PHASE-image-source.json','host/BASE-VERIFICATION.json','host/builder-bootstrap.json','addressed/image-source/container-always.log','addressed/image-source/inspect-always-after-logs.json'}
    with zipfile.ZipFile(archive)as z:
        check(len(z.namelist())==2 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'},'COMPOSITE_ORIGIN_ZIP_SET')
        with z.open('evidence.tar.gz')as f:
            h=hashlib.sha256()
            for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
        check(z.read('evidence.tar.gz.sha256').decode().split()==[h.hexdigest(),'evidence.tar.gz'],'COMPOSITE_ORIGIN_TAR_SHA')
        with z.open('evidence.tar.gz')as f,tarfile.open(fileobj=f,mode='r|gz')as t:
            for member in t:
                path=PurePosixPath(member.name);check(not path.is_absolute()and'..'not in path.parts and path.as_posix()==member.name and path.parts[0]=='evidence','COMPOSITE_ORIGIN_PATH')
                if member.isdir():continue
                name=path.relative_to('evidence').as_posix();check(member.isfile()and name not in files,'COMPOSITE_ORIGIN_UNIQUE_REGULAR')
                raw=t.extractfile(member).read();files[name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
                if name in wanted:selected[name]=raw
    manifest=json.loads(selected['MANIFEST.json']);check(files['MANIFEST.json']['sha256']==spec['manifestSEAL']and selected['SEAL.sha256'].decode().split()==[spec['manifestSEAL'],'MANIFEST.json'],'COMPOSITE_ORIGIN_SEAL')
    expected={x['path']:{'bytes':x['bytes'],'sha256':x['sha256']}for x in manifest['members']}
    check(len(expected)==len(manifest['members'])==91 and expected=={k:v for k,v in files.items()if k not in('MANIFEST.json','SEAL.sha256')},'COMPOSITE_ORIGIN_91_COMPLETE')
    check(str(manifest['runId'])==spec['originRunId']and str(manifest['attempt'])==spec['originAttempt'],'COMPOSITE_ORIGIN_RUN')
    def item(n):return json.loads(selected['host/'+n+'.json'])
    identity=item('IDENTITY');check(identity['ciSHA']==spec['originCICommit']and identity['ciTree']==spec['originCITree']and identity['productSHA']==c['productAS']and identity['productTree']==c['productTree'],'COMPOSITE_ORIGIN_IDENTITIES')
    source=item('SOURCE-BEFORE');check(source['productFiles']==1452 and source['validationFiles']==19 and source['effectiveFiles']==1471 and source['effectiveTree']==c['effectiveTree']and source['manifestSha256']==c['validationManifestSHA256'],'COMPOSITE_ORIGIN_SOURCE')
    check(item('PHASE-prepare')['status']==item('PHASE-build')['status']=='PASS'and item('PHASE-image-source')['status']=='FAIL','COMPOSITE_BUILD_PASS_RUNTIME_FAIL')
    state=json.loads(selected['addressed/image-source/inspect-always-after-logs.json'])[0]['State']
    check(state['ExitCode']==1 and state['OOMKilled']is False and b"PermissionError: [Errno 13] Permission denied: '/gate-provenance/VALIDATION-MANIFEST.json'"in selected['addressed/image-source/container-always.log'],'ORIGINAL_RUNTIME_FAIL_PRESERVED')
    log=item('build-composite-logs');metadata=item('build-composite');check(log['exitCode']==0 and '--provenance=mode=max'in log['argv']and'--push'in log['argv'],'COMPOSITE_BUILD_ACTUAL')
    builder='pqm-v330-'+spec['originRunId']+'-'+spec['originAttempt'];check(log['argv'][log['argv'].index('--builder')+1]==builder,'COMPOSITE_EXPLICIT_BUILDER')
    builder_ready(item('builder-bootstrap')['stdout'],builder)
    check(metadata['containerimage.digest']==spec['image'].split('@')[1],'COMPOSITE_ORIGIN_INDEX')
    check(metadata['image.name']==CONFIG['registry']['gate']+':lnx3r1-'+c['validationTree']+'-'+spec['originRunId']+'-'+spec['originAttempt'],'COMPOSITE_ORIGIN_TAG')
    check(item('BASE-VERIFICATION')['proof']['image']==CONFIG['gateReuse']['image'],'FULL_428_TO_33_CHAIN')
    return {'role':'PRIMARY_COMPOSITE_BUILD_RECEIPT_WITH_RUNTIME_FAIL','runId':spec['originRunId'],'attempt':spec['originAttempt'],'ciSHA':spec['originCICommit'],'originalMetadata':metadata,'archiveSHA256':spec['archiveSHA256'],'manifestSEAL':spec['manifestSEAL'],'sealedMembers':91,'originalBuildStatus':'PASS','originalRuntimeStatus':'FAIL','actualImageInventory':'NOT_VERIFIED'}


def layer_metadata_delta(compressed,descriptor,expected_diff_id,c):
    import gzip,io
    check(descriptor['mediaType']=='application/vnd.oci.image.layer.v1.tar+gzip','SUPPORTED_METADATA_LAYER_FORMAT')
    check(len(compressed)==descriptor['size']and'sha256:'+hashlib.sha256(compressed).hexdigest()==descriptor['digest'],'DERIVED_LAYER_COMPRESSED_DIGEST')
    check(len(compressed)<=c['registry']['newCompressedLayerMaximumBytes'],'METADATA_LAYER_SIZE')
    with gzip.GzipFile(fileobj=io.BytesIO(compressed))as f:raw=f.read(c['registry']['newUncompressedLayerMaximumBytes']+1)
    check(len(raw)<=c['registry']['newUncompressedLayerMaximumBytes']and'sha256:'+hashlib.sha256(raw).hexdigest()==expected_diff_id,'DERIVED_DIFF_ID')
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:')as t:
        entries=t.getmembers();check(len(entries)==1 and not t.pax_headers,'ONE_DIRECTORY_ENTRY_ONLY')
        m=entries[0];name=m.name
        while name.startswith('./'):name=name[2:]
        check(not name.startswith('/')and'..'not in PurePosixPath(name).parts and name.rstrip('/')==c['filesystem']['path']and m.isdir(),'ONLY_GATE_PROVENANCE_DIRECTORY')
        actual={key:getattr(m,key)for key in c['filesystem']['after']}
        check(actual==c['filesystem']['after'],'ONLY_ALLOWED_MODE0555_METADATA')
        check(not any(raw[m.offset_data:]),'NO_DATA_AFTER_DIRECTORY_HEADER')
    return {'status':'PASS','path':'/gate-provenance','beforeMode':'0o444','afterMode':'0o555','uid':0,'gid':0,'mtime':actual['mtime'],'entries':1,'regularFileChanges':0,'sourceChanges':0,'manifestChanges':0,'digest':descriptor['digest'],'diffID':expected_diff_id}


def derived_filesystem(base_runtime,base_config,derived_runtime,derived_config,compressed,c):
    prefix=c['registry']['baseLayers'];diffs=c['registry']['baseDiffIDs']
    check(base_runtime['layers']==prefix and base_config['rootfs']['diff_ids']==diffs,'PINNED_BASE37_DESCRIPTOR_DIFFID_SET')
    check(len(derived_runtime['layers'])==38 and derived_runtime['layers'][:37]==prefix,'EXACT_37_LAYER_PREFIX_ONE_NEW')
    check(derived_config['rootfs']['type']==base_config['rootfs']['type']and len(derived_config['rootfs']['diff_ids'])==38 and derived_config['rootfs']['diff_ids'][:37]==diffs,'EXACT_37_DIFFID_PREFIX')
    check(derived_config['config']==base_config['config']and derived_config['config']['User']=='10001:10001','UNCHANGED_COMPLETE_RUNTIME_CONFIG_INCLUDING_HEALTHCHECK')
    check(derived_config['architecture']==base_config['architecture']=='amd64'and derived_config['os']==base_config['os']=='linux','UNCHANGED_LINUX_AMD64')
    old=base_config['history'];new=derived_config['history'];check(new[:len(old)]==old and len(new)==len(old)+3,'UNCHANGED_BASE_HISTORY_AND_THREE_RECIPE_INSTRUCTIONS')
    extra=new[len(old):]
    check(extra[0].get('empty_layer')is True and extra[0]['created_by']=='USER 0:0'and extra[2].get('empty_layer')is True and extra[2]['created_by']=='USER 10001:10001','BUILD_ROOT_RUNTIME_NONROOT')
    check(not extra[1].get('empty_layer',False)and extra[1]['created_by']=='RUN /usr/bin/chmod 0555 /gate-provenance # buildkit','EXACT_METADATA_HISTORY_EXEC')
    return layer_metadata_delta(compressed,derived_runtime['layers'][-1],derived_config['rootfs']['diff_ids'][-1],c)


def base_permission_evidence(compressed,descriptor,diff_id,c):
    import gzip,io
    check(descriptor['mediaType']=='application/vnd.oci.image.layer.v1.tar+gzip','SUPPORTED_BASE_METADATA_LAYER_FORMAT')
    check(len(compressed)==descriptor['size']and'sha256:'+hashlib.sha256(compressed).hexdigest()==descriptor['digest']==c['filesystem']['baseLayerDigest'],'BASE_PERMISSION_LAYER_DIGEST')
    with gzip.GzipFile(fileobj=io.BytesIO(compressed))as f:raw=f.read(1024**2+1)
    check(len(raw)<=1024**2 and'sha256:'+hashlib.sha256(raw).hexdigest()==diff_id,'BASE_PERMISSION_DIFF_ID')
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:')as t:
        members=t.getmembers();check(len(members)==2 and not t.pax_headers,'EXACT_BASE_PERMISSION_ENTRIES')
        by={m.name.rstrip('/'):m for m in members};check(set(by)=={'gate-provenance','gate-provenance/VALIDATION-MANIFEST.json'},'EXACT_BASE_PERMISSION_PATHS')
        directory=by['gate-provenance'];check(directory.isdir()and{k:getattr(directory,k)for k in c['filesystem']['before']}==c['filesystem']['before'],'BASE_BEFORE_METADATA_ACTUAL')
        manifest=by['gate-provenance/VALIDATION-MANIFEST.json'];check(manifest.isfile()and manifest.mode==0o444 and manifest.uid==manifest.gid==0 and not manifest.pax_headers and not manifest.linkname,'BASE_MANIFEST_REGULAR_ROOT0444')
        value=hashlib.sha256(t.extractfile(manifest).read()).hexdigest();check(value==c['validationManifestSHA256'],'BASE_MANIFEST_BYTES')
    return {'status':'PASS','mode':'0o444','uid':0,'gid':0,'manifestSHA256':value,'baseRuntimeStatus':'FAIL','directorySearchBits':0,'layer':descriptor['digest'],'diffID':diff_id}


class RegistryRead:
    """Anonymous pull-scope GET only, no user/CI-token transfer or token persistence."""
    def __init__(self,root):
        import urllib.request,urllib.parse
        self.root=root;path=root/'evidence/host/REGISTRY-BLOB-GETS.json';self.receipts=json.loads(path.read_bytes())if path.is_file()else[];self.token=None
        class Redirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,req,fp,code,msg,headers,newurl):
                nxt=super().redirect_request(req,fp,code,msg,headers,newurl)
                if nxt and urllib.parse.urlsplit(req.full_url).netloc!=urllib.parse.urlsplit(newurl).netloc:nxt.remove_header('Authorization')
                return nxt
        self.opener=urllib.request.build_opener(Redirect())
        path='token?'+urllib.parse.urlencode({'service':'ghcr.io','scope':'repository:dsolovei-profzakupivli/pqm-v330-gate-ci:pull'})
        response=self.request(path,65536,auth=False,secret=True);data=json.loads(response);self.token=data.get('token')or data.get('access_token');check(bool(self.token),'ANONYMOUS_REGISTRY_PULL_UNAVAILABLE')
    def request(self,path,maximum,auth=True,secret=False):
        import urllib.request,urllib.error
        headers={'User-Agent':'PQM-IMG1-v1-read-only-proof','Accept':'application/vnd.oci.image.manifest.v1+json, application/octet-stream'}
        if auth:headers['Authorization']='Bearer '+self.token
        receipt={'Method':'GET','path':path,'authorizationSaved':False}
        try:
            with self.opener.open(urllib.request.Request('https://ghcr.io/'+path,headers=headers),timeout=45)as response:
                raw=response.read(maximum+1);check(len(raw)<=maximum,'REGISTRY_PROOF_SIZE_BOUND');receipt['HTTP']=response.status
                if not secret:receipt.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
                return raw
        except urllib.error.HTTPError as error:receipt['HTTP']=error.code;raise RuntimeError('REGISTRY_GET_PROOF_DENIED:'+str(error.code))from None
        finally:self.receipts.append(receipt);save(self.root/'evidence/host/REGISTRY-BLOB-GETS.json',self.receipts)
    def blob(self,descriptor):
        size=descriptor['size'];check(0<size<=2*1024**2,'SMALL_METADATA_BLOB_ONLY')
        raw=self.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/blobs/'+descriptor['digest'],size)
        check(len(raw)==size and'sha256:'+hashlib.sha256(raw).hexdigest()==descriptor['digest'],'RAW_OCI_BLOB_DIGEST_SIZE')
        return raw


def verify_derived_delta(root,base_proof,derived_proof,c):
    def runtime(kind):return json.loads(json.loads((root/('evidence/host/'+kind+'-registry-runtime.json')).read_bytes())['stdout'])
    base_runtime=runtime('composite');derived_runtime=runtime('derived')
    check(base_proof['platformManifestDigest']==c['base']['runtimeManifestDigest']and base_proof['configDigest']==c['base']['configDigest'],'BASE_FULL_CONFIG_DESCRIPTOR')
    reader=RegistryRead(root)
    try:
        old_raw=(root/'evidence/host/base-full-config.json').read_bytes();check('sha256:'+hashlib.sha256(old_raw).hexdigest()==c['base']['configDigest'],'REUSE_VERIFIED_BASE_RAW_CONFIG')
        new_raw=reader.blob(derived_runtime['config'])
        old=json.loads(old_raw);new=json.loads(new_raw)
        check(base_runtime['layers']==c['registry']['baseLayers']and len(derived_runtime['layers'])==38 and derived_runtime['layers'][:37]==base_runtime['layers'],'PREFIX_BEFORE_LAYER_DOWNLOAD')
        layer=derived_runtime['layers'][-1];check(layer['size']<=c['registry']['newCompressedLayerMaximumBytes'],'METADATA_ONLY_LAYER_BOUND')
        compressed=reader.blob(layer);proof=derived_filesystem(base_runtime,old,derived_runtime,new,compressed,c)
        (root/'evidence/host/base-full-config.json').write_bytes(old_raw);(root/'evidence/host/derived-full-config.json').write_bytes(new_raw);(root/'evidence/host/derived-metadata-layer.tar.gz').write_bytes(compressed)
        proof.update(contractSHA256=CONFIG['packaging']['contractSHA256'],recipeSHA256=c['recipe']['sha256'],baseImage=c['base']['image'],derivedImage=derived_proof['image'],prefixLayers=37)
        save(root/'evidence/host/DERIVED-METADATA-DELTA.json',proof);return proof
    finally:reader.token=None


def verify_packaging_base(root,proof,c):
    runtime=json.loads(json.loads((root/'evidence/host/composite-registry-runtime.json').read_bytes())['stdout'])
    check(proof['image']==c['base']['image']and runtime['layers']==c['registry']['baseLayers'],'ACTUAL_BASE37_PREFIX')
    reader=RegistryRead(root)
    try:
        raw=reader.blob(runtime['config']);config=json.loads(raw)
        check('sha256:'+hashlib.sha256(raw).hexdigest()==c['base']['configDigest']and config['rootfs']['diff_ids']==c['registry']['baseDiffIDs'],'ACTUAL_BASE_FULL_CONFIG')
        check(hashlib.sha256(json.dumps(config['config']['Env'],separators=(',',':')).encode()).hexdigest()==c['recipe']['baseEnvSHA256'],'ACTUAL_BASE_ENV_PIN')
        index=c['filesystem']['baseLayerIndex'];check(index==35,'BASE_METADATA_LAYER35')
        compressed=reader.blob(runtime['layers'][index]);permissions=base_permission_evidence(compressed,runtime['layers'][index],config['rootfs']['diff_ids'][index],c)
        (root/'evidence/host/base-full-config.json').write_bytes(raw);(root/'evidence/host/base-permission-layer.tar.gz').write_bytes(compressed)
        save(root/'evidence/host/BASE-PACKAGING-METADATA.json',permissions);return permissions
    finally:reader.token=None


def build_context(root):
    c=packaging_contract();context=root/'build-context';context.mkdir(exist_ok=False)
    shutil.copyfile(HERE/CONFIG['packaging']['recipe'],context/'Dockerfile.img1-permissions')
    check({p.name for p in context.iterdir()}=={'Dockerfile.img1-permissions'},'PACKAGING_RECIPE_ONLY_CONTEXT')
    save(root/'evidence/host/BUILD-CONTEXT.json',{'files':1,'sourceFilesCopied':0,'manifestCopied':False,'recipeSHA256':c['recipe']['sha256'],'contractSHA256':CONFIG['packaging']['contractSHA256']})
    return context


def build(root):
    c=packaging_contract();manifest_data();token=os.environ.get('GHCR_TOKEN');check(bool(token),'EPHEMERAL_BUILD_TOKEN_REQUIRED')
    with(root/'evidence/host/BUILD-INTENT.json').open('x')as f:json.dump({'maximumDerivedBuilds':1,'compositeBuilds':0,'inputBuilds':0,'retry':False,'contractSHA256':CONFIG['packaging']['contractSHA256']},f)
    gate_origin=primary_origin(HERE/CONFIG['gateReuse']['evidenceFile'],CONFIG['gateReuse'])
    composite=composite_origin(HERE/c['base']['evidenceFile'],c)
    save(root/'evidence/host/PRIMARY-GATE-ORIGIN.json',gate_origin);save(root/'evidence/host/PRIMARY-COMPOSITE-ORIGIN.json',composite)
    new={'runId':os.environ['GITHUB_RUN_ID'],'attempt':os.environ['GITHUB_RUN_ATTEMPT'],'ciSHA':os.environ['EXPECTED_CI_SHA']}
    check(new['attempt']=='1'and new['runId']not in(gate_origin['runId'],composite['runId']),'NEW_RUN_ATTEMPT1_REQUIRED')
    auth=root/'docker-auth';auth.mkdir(mode=0o700);builder='pqm-v330-'+new['runId']+'-'+new['attempt'];check(re.fullmatch(r'pqm-v330-[0-9]+-[0-9]+',builder),'UNIQUE_BUILDER_NAME')
    env=dict(os.environ,DOCKER_CONFIG=str(auth),BUILDX_CONFIG=str(auth/'buildx'),BUILDX_BUILDER=builder);env.pop('GHCR_TOKEN',None);created=False
    try:
        names=call(['docker','buildx','ls','--format','{{.Name}}'],root,'builder-list',env=env,timeout=60)
        check(builder not in[n.strip().rstrip('*')for n in names.splitlines()],'BUILDER_NAME_CONFLICT')
        call(['docker','buildx','create','--name',builder,'--driver','docker-container'],root,'builder-create',env=env,timeout=60);created=True
        builder_ready(call(['docker','buildx','inspect',builder,'--bootstrap','--timeout','120s'],root,'builder-bootstrap',env=env,timeout=150),builder)
        call(['docker','login','ghcr.io','--username',os.environ['GITHUB_ACTOR'],'--password-stdin'],root,'registry-login',env=env,stdin=token,timeout=60)
        old=registry_image(root,env,builder,'base',CONFIG['registry']['gate'],gate_origin['originalMetadata'],{k:gate_origin[k]for k in('runId','attempt','ciSHA')},expected=CONFIG['gateReuse'],input_image=CONFIG['inputReuse']['image'])
        base=registry_image(root,env,builder,'composite',CONFIG['registry']['gate'],composite['originalMetadata'],{k:composite[k]for k in('runId','attempt','ciSHA')},expected=c['base'])
        verify_packaging_base(root,base,c)
        save(root/'evidence/host/BASE-VERIFICATION.json',{'status':'PASS','gateBase':old,'compositeBase':base,'originalCompositeBuild':'PASS','originalCompositeRuntime':'FAIL','verificationRun':new})
        context=build_context(root);tag=CONFIG['registry']['gate']+':img1-v1-'+CONFIG['packaging']['contractSHA256'][:12]+'-'+new['runId']+'-'+new['attempt']
        require_tag_absent(root,env,builder,tag);metadata=root/'evidence/host/build-derived.json'
        args=['docker','buildx','build','--builder',builder,'--platform','linux/amd64','--progress','plain','--provenance=mode=max','--push','--metadata-file',str(metadata),'-t',tag,'-f',str(context/'Dockerfile.img1-permissions'),str(context)]
        call(args,root,'build-derived-logs',env=env,timeout=900)
        proof=registry_image(root,env,builder,'derived',CONFIG['registry']['gate'],json.loads(metadata.read_bytes()),new)
        delta=verify_derived_delta(root,base,proof,c)
        image=proof['image'];call(['docker','pull','--platform','linux/amd64',image],root,'pull-derived',env=env,timeout=600)
        info=json.loads(call(['docker','image','inspect',image],root,'image-inspect',env=env))[0]
        check(info['Id']==proof['configDigest']and image in info['RepoDigests']and info['Os']=='linux'and info['Architecture']=='amd64','DERIVED_PULL_IDENTITY')
        check(info['Config']['User']=='10001:10001'and info['Config']['Entrypoint']==['python','-B','validation/docker_release_gate_v330_v4.py']and info['Config']['WorkingDir']=='/app','RUNTIME_EXECUTION_IDENTITY')
        for key,value in image_labels('derived').items():check(info['Config']['Labels'].get(key)==value,'PULLED_LABEL:'+key)
        actual_env=dict(v.split('=',1)for v in info['Config']['Env']if'='in v)
        check(actual_env.get('PQM_V330_VALIDATION_MANIFEST')=='/gate-provenance/VALIDATION-MANIFEST.json'and actual_env.get('PQM_V330_VALIDATION_MANIFEST_SHA256')==CONFIG['composite']['manifestSHA256'],'INHERITED_MANIFEST_ENV')
        save(root/'evidence/host/IMAGES.json',{'gate':image,'base':c['base']['image'],'originalGateBase':CONFIG['gateReuse']['image']})
        save(root/'evidence/host/DERIVED-BUILD-RECEIPT.json',{'status':'PASS','contract':'IMG1-v1','contractSHA256':CONFIG['packaging']['contractSHA256'],'buildRun':new,'primaryGateOrigin':{k:gate_origin[k]for k in('runId','attempt','ciSHA')},'primaryCompositeOrigin':{k:composite[k]for k in('runId','attempt','ciSHA')},'originalCompositeRuntime':'FAIL','tag':tag,'digest':image,'proof':proof,'filesystemDelta':delta,'imageBytes':info['Size'],'derivedBuilds':1,'compositeBuilds':0,'inputBuilds':0,'dependencyReinstalls':0})
        save(root/'evidence/host/SOURCE-AFTER-BUILD.json',source_identity(root/'source'));check(shutil.disk_usage(root).free>=30*1024**3,'POST_BUILD_DISK_RESERVE_30G')
    finally:
        primary=sys.exc_info()[1]
        try:
            if created:
                try:call(['docker','buildx','rm',builder],root,'builder-cleanup',env=env,timeout=60)
                except BaseException as cleanup:
                    save(root/'evidence/host/BUILDER-CLEANUP-FAIL.json',{'error':redacted(repr(cleanup)),'primaryPreserved':primary is not None})
                    if primary is None:raise
        finally:
            if auth.is_dir()and auth.parent==root:shutil.rmtree(auth)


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


def probe(root,mode):
    check(mode in ('selfcheck','collect') and os.getuid()==0,'ROOT_HOST_CONTROLLER_REQUIRED')
    if mode=='selfcheck':require_phases(root,['layout','image-source'])
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate'];args=driver_argv(mode,image,root)
    timed_out=False
    with (root/('evidence/host/driver-'+mode+'.stdout.log')).open('w') as out,(root/('evidence/host/driver-'+mode+'.stderr.log')).open('w') as err:
        p=subprocess.Popen(args,cwd=root/'source',stdout=out,stderr=err,start_new_session=True)
        try:code=p.wait(timeout=480)
        except subprocess.TimeoutExpired:
            timed_out=True;os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=10)
            code=p.returncode
        finally:
            save(root/('evidence/host/driver-'+mode+'.json'),{'argv':args,'exitCode':p.returncode,'timeout':timed_out,'deadlineSeconds':480})
            if timed_out:
                for folder in (root/'evidence/containers').glob('*'):stop_owned(root,folder,image)
    check(not timed_out and code==0,'DRIVER_FAIL_OR_TIMEOUT:'+mode)
    if mode=='selfcheck':current(root)


def require_phases(root,names):
    for name in names:
        path=root/('evidence/host/PHASE-'+name+'.json')
        check(path.is_file()and json.loads(path.read_bytes())['status']=='PASS','MANDATORY_PREDECESSOR:'+name)


def collect_postidentity(root):
    statuses=[]
    for name in('layout','image-source'):
        path=root/('evidence/host/PHASE-'+name+'.json');statuses.append(path.is_file()and json.loads(path.read_bytes()).get('status')=='PASS')
    if all(statuses):addressed(root,'postidentity')
    else:save(root/'evidence/host/POSTIDENTITY-NOT-RUN.json',{'status':'NOT_RUN','reason':'Layout/source not PASS; failed accepted source guard is not retried during collection','primaryPreserved':True})


LAYOUT_CODE='''import hashlib,json,os,pathlib,re,stat,sys,traceback
out=pathlib.Path('/evidence/layout-precheck.json');report={'status':'FAIL','phase':'layout','ancestors':[],'files':[],'sourceGuardExecuted':False,'statSavedBeforeSourceGuard':True}
def snapshot(path):
 p=pathlib.Path(path);s=p.lstat()
 return {'path':str(p),'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid,'dev':s.st_dev,'ino':s.st_ino,'nlink':s.st_nlink,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'directory':stat.S_ISDIR(s.st_mode),'regular':stat.S_ISREG(s.st_mode),'symlink':stat.S_ISLNK(s.st_mode),'readable':os.access(p,os.R_OK,effective_ids=True),'writable':os.access(p,os.W_OK,effective_ids=True),'searchable':os.access(p,os.X_OK,effective_ids=True)}
def keep_ancestors(paths):
 seen={r['path']for r in report['ancestors']}
 for path in paths:
  if str(path)not in seen:report['ancestors'].append(snapshot(path));seen.add(str(path));out.write_text(json.dumps(report,indent=2))
def assert_ancestors():
 for row in report['ancestors']:
  assert row['directory']and not row['symlink']and row['searchable']and not row['writable'],row
  if row['path']in('/app','/app/docs','/app/validation'):assert row['mode']=='0o755'and row['uid']==row['gid']==0,row
try:
 report.update(actualLinux=sys.platform.startswith('linux'),uid=os.getuid(),euid=os.geteuid(),gid=os.getgid(),egid=os.getegid(),groups=os.getgroups())
 out.write_text(json.dumps(report,indent=2))
 assert report['actualLinux']and report['uid']==report['euid']==report['gid']==report['egid']==10001
 keep_ancestors(['/','/app','/app/docs','/app/validation','/gate-provenance'])
 gate=next(r for r in report['ancestors']if r['path']=='/gate-provenance')
 assert gate['mode']=='0o555'and gate['uid']==gate['gid']==0
 assert_ancestors()
 manifest=pathlib.Path('/gate-provenance/VALIDATION-MANIFEST.json');before=snapshot(manifest);report['manifest']={'before':before};out.write_text(json.dumps(report,indent=2))
 assert before['regular']and not before['symlink']and before['nlink']==1 and before['mode']=='0o444'and before['uid']==before['gid']==0 and before['readable']and not before['writable']
 raw=manifest.read_bytes();pin=hashlib.sha256(raw).hexdigest();assert pin==sys.argv[1]
 data=json.loads(raw);report['manifest'].update(sha256=pin,bytes=len(raw),after=snapshot(manifest));assert report['manifest']['before']==report['manifest']['after']
 assert data['product']['AS']=='2a81abdde120149860c1809b115428922a703fe9'and data['validation']['tree']=='ce6c67d87e984f620a5958d4a8ec6f88ef543b8c'and data['effective']['tree']=='effe5b2f464ec1021019b0071f9c42b8c5c33a80'
 rows=data['validation']['files'];assert len(rows)==19 and len({r['path']for r in rows})==19
 for row in rows:
  relative=pathlib.PurePosixPath(row['path']);assert not relative.is_absolute()and '..'not in relative.parts
  path=pathlib.Path('/app')/row['path'];keep_ancestors(reversed(list(path.parents)));assert_ancestors();before=snapshot(path)
  assert before['regular']and not before['symlink']and before['nlink']==1 and before['mode']=='0o444'and before['uid']==before['gid']==0 and before['readable']and not before['writable']
  raw=path.read_bytes();value=hashlib.sha256(raw).hexdigest();assert value==row['sha256']and len(raw)==row['bytes']
  after=snapshot(path);assert before==after
  report['files'].append({'path':row['path'],'before':before,'after':after,'sha256':value,'bytes':len(raw)});out.write_text(json.dumps(report,indent=2))
 mounts=[]
 def unescape(value):
  for code,number in(('040',32),('011',9),('012',10),('134',92)):value=value.replace(chr(92)+code,chr(number))
  return value
 raw_mounts=pathlib.Path('/proc/self/mountinfo').read_text();report['mountinfo']=raw_mounts
 for line in raw_mounts.splitlines():
  fields=line.split();mounts.append({'target':unescape(fields[4]),'options':fields[5].split(',')})
 for target in('/app','/gate-provenance'):
  covering=[m for m in mounts if m['target']=='/'or target==m['target']or target.startswith(m['target'].rstrip('/')+'/')]
  parent=max(covering,key=lambda m:len(m['target']));assert 'ro'in parent['options'],parent
  assert not any('rw'in m['options']and(m['target']==target or m['target'].startswith(target+'/'))for m in mounts)
 report.update(status='PASS',sourceGuardExecuted=False,validationFilesRead=19,sourceMountsReadonly=True,statSavedBeforeSourceGuard=True)
except BaseException as error:
 report.update(error=type(error).__name__+': '+str(error),traceback=traceback.format_exc());raise
finally:out.write_text(json.dumps(report,indent=2))
'''


def layout_semantic(d):
    check(d['status']=='PASS'and d['actualLinux']is True and d['uid']==d['euid']==d['gid']==d['egid']==10001,'ACTUAL_LAYOUT_UID_GID')
    check(d['sourceGuardExecuted']is False and d['sourceMountsReadonly']is True and d['statSavedBeforeSourceGuard']is True,'LAYOUT_BEFORE_SOURCE_GUARD')
    parents={r['path']:r for r in d['ancestors']};check({'/','/app','/app/docs','/app/validation','/gate-provenance'}<=set(parents),'ALL_ANCESTOR_STATS')
    for row in parents.values():check(row['directory']and not row['symlink']and row['searchable']and not row['writable'],'ANCESTOR_SEARCH_READONLY')
    for name in('/app','/app/docs','/app/validation'):
        row=parents[name];check(row['mode']=='0o755'and row['uid']==row['gid']==0,'ACTUAL_SOURCE_DIRECTORY_METADATA')
    gate=parents['/gate-provenance'];check(gate['mode']=='0o555'and gate['uid']==gate['gid']==0,'ACTUAL_DIRECTORY0555_ROOT')
    manifest=d['manifest'];before=manifest['before'];check(before==manifest['after']and before['regular']and before['nlink']==1 and before['mode']=='0o444'and before['uid']==before['gid']==0 and not before['writable']and manifest['sha256']==CONFIG['composite']['manifestSHA256'],'ACTUAL_CANONICAL_MANIFEST')
    data=json.loads((HERE/CONFIG['composite']['manifest']).read_bytes());wanted={r['path']:r for r in data['validation']['files']}
    check(len(d['files'])==d['validationFilesRead']==19 and {r['path']for r in d['files']}==set(wanted),'ACTUAL_EXACT19_READS')
    for row in d['files']:
        s=row['before'];check(s==row['after']and s['regular']and not s['symlink']and s['nlink']==1 and s['mode']=='0o444'and s['uid']==s['gid']==0 and s['readable']and not s['writable'],'ACTUAL_VALIDATION_FILE_READONLY')
        check(row['sha256']==wanted[row['path']]['sha256']and row['bytes']==wanted[row['path']]['bytes'],'ACTUAL_VALIDATION_BYTES')
    return {'status':'PASS','contract':'IMG1-v1','actualLinux':True,'uid':10001,'gid':10001,'ancestors':len(parents),'validationFiles':19,'manifestSHA256':manifest['sha256'],'sourceGuardExecuted':False}


SOURCE_CODE='''import json,os,pathlib,stat,sys
from validation.v330_gate_source_v4 import verify
root=pathlib.Path('/app');manifest=pathlib.Path('/gate-provenance/VALIDATION-MANIFEST.json')
assert sys.platform.startswith('linux') and os.getuid()==10001 and not os.access(root,os.W_OK)
proof=verify(root,manifest,sys.argv[1]);data=json.loads(manifest.read_bytes());modes=[]
for row in data['validation']['files']:
 p=root/row['path'];s=p.stat();assert stat.S_ISREG(s.st_mode) and stat.S_IMODE(s.st_mode)==0o444 and s.st_uid==s.st_gid==0
 modes.append({'path':row['path'],'mode':oct(stat.S_IMODE(s.st_mode)),'uid':s.st_uid,'gid':s.st_gid})
for d in (root,root/'validation',root/'docs',manifest.parent):assert d.is_dir() and os.access(d,os.X_OK)
pathlib.Path('/evidence/source-proof.json').write_text(json.dumps({'status':'PASS','sourceIdentity':proof,'validationModes':modes,'uid':os.getuid()}))
'''


def phase_command(phase):
    if phase=='layout':return ['-B','-c',LAYOUT_CODE,CONFIG['composite']['manifestSHA256']]
    if phase in ('image-source','postidentity'):return ['-B','-c',SOURCE_CODE,CONFIG['composite']['manifestSHA256']]
    if phase=='preflight':return ['-B','validation/v330_lnx_preflight_v4.py','--mode','linux','--output','/evidence/preflight']
    if phase=='restart':return ['-B','validation/v330_gate_child_v4.py','validation/v330_notice_restart.py','/evidence/restart.json']
    if phase=='r1':return ['-B','validation/v330_lnx3_r1_checks.py','--require-linux','--output','/evidence/lnx3-r1/results.json']
    raise ValueError('UNKNOWN_ADDRESSED_PHASE')


def semantic_proof(folder,phase):
    import importlib.util
    def load(p):return json.loads((folder/p).read_bytes())
    if phase=='layout':return layout_semantic(load('layout-precheck.json'))
    if phase in ('image-source','postidentity'):
        data=load('source-proof.json')
        proof=data['sourceIdentity'];check(data['status']=='PASS' and data['uid']==10001,'SOURCE_PROOF_UID')
        check(proof['productAS']=='2a81abdde120149860c1809b115428922a703fe9' and proof['productTree']==CONFIG['productTree'] and proof['productFiles']==1452,'ACTUAL_PRODUCT_SOURCE')
        check(proof['validationTree']==CONFIG['composite']['validationTree'] and proof['validationFiles']==19 and proof['effectiveTree']==CONFIG['composite']['effectiveTree'] and proof['effectiveFiles']==1471 and proof['manifestSha256']==CONFIG['composite']['manifestSHA256'] and proof['sourceInventoryComplete'] is True,'ACTUAL_COMPOSITE_SOURCE')
        check(len(data['validationModes'])==19,'ACTUAL_19_FILE_MODES');return data
    # Reuse the accepted exact accounting function, not test implementations.
    accounting=HERE/'package/candidate/validation/v330_gate_accounting_v3.py'
    spec=importlib.util.spec_from_file_location('accepted_exact_accounting',accounting)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    if phase=='r1':
        _,contract=manifest_data();data=load('lnx3-r1/results.json')
        proof=module.actual(data,contract['separateR1Tests']['ids'],0)
        check(all(x['status']=='PASS' for x in data['outcomes']) and data['testsRun']==10,'R1_TEN_PASS_NO_SKIP')
        probes=load('lnx3-r1/destination-probes.json');check(probes['actualOS'].startswith('linux') and probes['actualLinuxConfirmation'] is True and probes['probes'],'R1_ACTUAL_LINUX_PROBES')
        for p in probes['probes']:
            check(p['status']=='PASS','R1_PROBE_STATUS')
            if 'sourceBefore' in p:check(p['sourceBefore']==p['sourceAfter'] and p['controlBefore']==p['controlAfter'],'R1_SOURCE_SENTINEL_METADATA')
        return {'status':'PASS','actualMethods':10,'proof':proof,'destinationProbes':len(probes['probes']),'foreignOwnerNegative':'MODEL; actual POSIX ownership checks/stat remain in phase B'}
    if phase=='restart':
        d=load('restart.json');check(d['status']=='PASS' and d['actualProcesses']==2 and d['sameOwnedDatabase'] is True and d['tasksUnchanged'] is True and d['noticeBefore']==d['noticeAfter'] and d['noticeBefore']['required'],'ACTUAL_NESTED_RESTART')
        return d
    d=load('preflight/PREFLIGHT.json')
    check(d['status']=='PASS' and d['actualLinux'] is True and d['linuxConfirmation']=='PASS' and d['standardGateJobsExecuted']==0,'ACTUAL_LNX_PREFLIGHT')
    cases=['private-copy-stat','runtime','messages','taxonomy','taxonomy-http','primary-error-and-cleanup','browser-startup']
    check([x['name'] for x in d['cases']]==cases and all(x['status']=='PASS' for x in d['cases']),'FULL_PREFLIGHT_CASE_SET')
    source=d['sourceIdentity'];check(source['effectiveTree']==CONFIG['composite']['effectiveTree'] and source['manifestSha256']==CONFIG['composite']['manifestSHA256'] and source['effectiveFiles']==1471,'PREFLIGHT_SOURCE_IDENTITY')
    statproof=load('preflight/copy-stat.json');check(statproof['actualLinux'] is True and statproof['sourceBefore']==statproof['sourceAfter'] and statproof['sourceUntouched'] is True and statproof['privateOverlay']=='PASS','ACTUAL_COPY_STAT')
    check(statproof['sourceBefore']['mode']=='0o444' and statproof['destinationFirst']['uid']==statproof['destinationDuplicate']['uid']==10001 and int(statproof['destinationDuplicate']['mode'],8)&0o200,'PRIVATE_COPY_UID_MODE')
    runtime=load('preflight/runtime/runtime.json');check(runtime['status']=='PASS' and runtime['actualLinux'] and len(runtime['originalGuardNegatives'])==5 and runtime['serverStartup']=='actual loopback HTTP200','STARTUP_PATH_GUARDS')
    check(runtime['PROTOCOLS']==runtime['DATA']+'/protocols' and runtime['CACHE']==runtime['DATA']+'/cache' and runtime['DB']==runtime['DATA']+'/pqm_sandbox.sqlite3','ACTUAL_RUNTIME_PATH_BINDING')
    catalog=json.loads((HERE/'package/candidate/validation/v330_gate_history_ids.json').read_bytes())['run_v329_messages_history_v2.py']
    history=load('preflight/messages/result.json');module.actual(load('preflight/messages/child-results.json'),catalog['ids'])
    check(history['status']=='PASS' and history['ids']==catalog['ids'] and history['testsRun']==21 and history['actualChildReport']=='/evidence/preflight/messages/child-results.json','MESSAGES21_CHILD_BINDING')
    hydrate=load('preflight/messages/hydrate-113.json')
    original=json.loads((HERE/'package/candidate/validation/fixtures/v329_messages_execution_closure_v2.json').read_bytes())['entries']
    check(hydrate['status']=='PASS' and hydrate['sourceCount']==113 and hydrate['entries']=={n:e['oid'] for n,e in original.items()},'MESSAGES113_HYDRATION')
    ids=json.loads((HERE/'package/candidate/validation/v330_gate_current_ids_v3.json').read_bytes())['test_v330_taxonomy']['ids']
    module.actual(load('preflight/taxonomy.json'),ids)
    module.actual(load('preflight/taxonomy-http.json'),['test_supplier_manual_classification.ManualClassificationHttpTests.test_admin_post_saves_manual_classification_through_real_http_route'])
    sites=load('preflight/taxonomy.json.temp-sites.json')+load('preflight/taxonomy-http.json.temp-sites.json');check(len({s['line'] for s in sites})==2,'BOTH_TAXONOMY_TEMP_SITES')
    processes=load('preflight/cleanup/process-probes.json');check(processes['status']=='PASS' and processes['realOwnedProcesses'] is True and len(processes['probes'])==4,'BROWSER_ERROR_CLEANUP')
    check([x['result'] for x in processes['probes']]==['PASS','ERROR','ERROR','ERROR'],'PRIMARY_ERRORS_NOT_PASS')
    browser=load('preflight/browser-startup/browser-startup.json');check(browser['status']=='PASS' and browser['actualBrowserStartup'] and browser['actualLinux'] and (folder/'preflight/browser-startup/startup.png').stat().st_size>0,'ACTUAL_CHROMIUM_STARTUP')
    return {'status':'PASS','cases':cases,'messages':21,'hydrate':113,'taxonomy':12,'http':1,'originalGuardNegatives':5,'actualBrowserStartup':True}


def container_contract(info,folder,image):
    check(info['Config']['Image']==image and info['Config']['User']=='10001:10001' and info['Config']['WorkingDir']=='/app','ADDRESSED_IMAGE_UID_WORKDIR')
    h=info['HostConfig'];check(h['Memory']==12*1024**3 and h['NanoCpus']==3*10**9 and h['ShmSize']==1024**3,'ADDRESSED_TECHNICAL_LIMITS')
    check(h['ReadonlyRootfs'] is True and h['NetworkMode']=='none' and h['Tmpfs']=={'/tmp':'rw,nosuid,nodev,size=8g'},'ADDRESSED_ISOLATION')
    mounts=[m for m in info['Mounts'] if m['Type']=='bind'];check(len(mounts)==2,'ONLY_TWO_BIND_MOUNTS')
    by={m['Destination']:m for m in mounts};check(set(by)=={'/evidence','/gate-inputs/closure'},'NO_SHADOW_MOUNTS')
    check(by['/evidence']['RW'] is True and Path(by['/evidence']['Source']).resolve()==folder.resolve() and by['/gate-inputs/closure']['RW'] is False and Path(by['/gate-inputs/closure']['Source']).resolve()==(HERE/'package/closure').resolve(),'MOUNT_SOURCE_IDENTITY')


def addressed_collect(root,phase,primary):
    sys.path[:0]=[str(root/'source'),str(root/'source/validation')]
    from validation.v330_ci_driver_v4 import identity,inspect_current,collect_logs
    folder=root/'evidence/addressed'/phase;target=primary['containerId'];commands=[];record={'status':'FAIL','phase':phase}
    def docker(args,check=True):
        p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=60)
        commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr});save(folder/'host-commands-always.json',commands)
        if check and p.returncode:raise RuntimeError('CURRENT_DOCKER_COLLECTION_FAILED')
        return p
    try:
        before=inspect_current(docker,folder,'inspect-always',target);logs=collect_logs(docker,folder,'container-always',target);after=inspect_current(docker,folder,'inspect-always-after-logs',target)
        check(before is not None and after is not None,'CURRENT_INSPECT_REQUIRED');run=identity(after)
        check(run==identity(before) and run['id']==target and run['name']==primary['container'],'ACTUAL_RUN_IDENTITY')
        if 'containerIdentity' in primary:check(run==primary['containerIdentity'],'PRIMARY_RUN_IDENTITY')
        check(after['State']['Running'] is False and after['State']['ExitCode']==0 and after['State']['OOMKilled'] is False and primary['waitExitCode']==0,'ACTUAL_EXIT_OOM_WAIT')
        container_contract(after,folder,primary['image'])
        check(after['Config']['Entrypoint']==['python'] and after['Config']['Cmd']==phase_command(phase),'ACTUAL_PHASE_COMMAND')
        check(logs['status']=='PASS' and logs['exitCode']==0 and (folder/logs['logFile']).stat().st_size==logs['bytes'] and digest(folder/logs['logFile'])==logs['sha256'],'MANDATORY_LOG_BYTES')
        proof=semantic_proof(folder,phase);record.update(status='PASS',containerIdentity=run,logs=logs,proof=proof)
    finally:save(folder/'ALWAYS-ADDRESSED.json',record)
    return record


def addressed(root,phase):
    image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
    if phase in ('preflight','restart','r1'):current(root)
    predecessors={'layout':['build'],'image-source':['layout'],'preflight':['layout','image-source','selfcheck'],'restart':['preflight'],'r1':['preflight','restart']}.get(phase,[])
    for p in predecessors:check(json.loads((root/('evidence/host/PHASE-'+p+'.json')).read_bytes())['status']=='PASS','MANDATORY_PREDECESSOR:'+p)
    folder=root/'evidence/addressed'/phase;folder.mkdir(parents=True,exist_ok=False);os.chown(folder,10001,10001)
    name='pqm-v330-addressed-'+uuid.uuid4().hex[:16];state={'status':'FAIL','phase':phase,'image':image,'container':name};commands=[]
    def docker(args,timeout=60):
        p=subprocess.run(['docker',*args],capture_output=True,text=True,timeout=timeout)
        commands.append({'args':['docker',*args],'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr});save(folder/'host-commands.json',commands)
        check(p.returncode==0,'ADDRESSED_DOCKER_COMMAND');return p.stdout.strip()
    try:
        args=['create','--name',name,'--network','none','--read-only','--user','10001:10001','--memory','12g','--cpus','3','--shm-size','1g',
              '--tmpfs','/tmp:rw,nosuid,nodev,size=8g','--mount','type=bind,src='+str(folder)+',dst=/evidence',
              '--mount','type=bind,src='+str((HERE/'package/closure').resolve())+',dst=/gate-inputs/closure,readonly',
              '-e','PQM_V330_CLOSURE=/gate-inputs/closure','-e','PQM_V330_JOB_HOME=/evidence/restart-state','--entrypoint','python',image,*phase_command(phase)]
        state['containerId']=docker(args);save(folder/'EXTERNAL-ADDRESSED.json',state);docker(['start',state['containerId']])
        try:state['waitExitCode']=int(docker(['wait',state['containerId']],{'preflight':1200,'r1':480}.get(phase,240)))
        except subprocess.TimeoutExpired:
            save(folder/'TIMEOUT.json',{'phase':phase,'containerId':state['containerId'],'retry':False});stop_owned(root,folder,image);raise
        state.update(addressed_collect(root,phase,state))
    finally:
        primary=sys.exc_info()[1]
        if primary is not None:state['primaryError']=type(primary).__name__+': '+str(primary)
        try:
            try:stop_owned(root,folder,image)
            except BaseException as cleanup:
                save(folder/'QUIESCE-FAIL.json',{'error':type(cleanup).__name__+': '+str(cleanup),'primaryPreserved':primary is not None})
                if primary is None:raise
        finally:save(folder/'EXTERNAL-ADDRESSED.json',state)
    check(state['status']=='PASS','ADDRESSED_PHASE_FAILED:'+phase)


def stop_owned(root,folder,image):
    ledger=folder/'host-commands.json'
    if not ledger.is_file():return
    made=[x for x in json.loads(ledger.read_bytes()) if x.get('args',[])[:2]==['docker','create'] and x.get('exitCode')==0]
    check(len(made)<=1,'ONE_CURRENT_CREATE');
    if not made:return
    row=made[0];id=row['stdout'].strip();args=row['args'];name=args[args.index('--name')+1]
    check(re.fullmatch('[0-9a-f]{64}',id) and re.fullmatch(r'pqm-v330-(?:addressed|v3)-[0-9a-f]{16}',name),'OWNED_LEDGER_ID_NAME')
    i=json.loads(call(['docker','inspect',id],root,'quiesce-'+name,timeout=30))[0]
    check(i['Id']==id and i['Name'].lstrip('/')==name and i['Config']['Image']==image,'NO_FOREIGN_CONTAINER_STOP')
    if i['State']['Running']:
        call(['docker','stop','--time','10',id],root,'stop-'+name,timeout=30);call(['docker','wait',id],root,'wait-stopped-'+name,timeout=30)
        after=json.loads(call(['docker','inspect',id],root,'stopped-'+name,timeout=30))[0];check(after['State']['Running'] is False,'STABLE_EVIDENCE_BEFORE_EXPORT')


def collect(root):
    errors=[];rows=[]
    try:
        image=json.loads((root/'evidence/host/IMAGES.json').read_bytes())['gate']
        for folder in [*(root/'evidence/containers').glob('*'),*(root/'evidence/addressed').glob('*')]:
            try:stop_owned(root,folder,image)
            except BaseException as e:errors.append('quiesce '+folder.name+': '+repr(e))
        for label,operation in [('driver',lambda:probe(root,'collect')),('retention',lambda:current(root)),('postidentity',lambda:collect_postidentity(root))]:
            try:operation()
            except BaseException as e:errors.append(label+': '+repr(e))
        for p in (root/'evidence/addressed').glob('*/EXTERNAL-ADDRESSED.json'):
            try:rows.append(addressed_collect(root,p.parent.name,json.loads(p.read_bytes())))
            except BaseException as e:errors.append(p.parent.name+': '+repr(e))
    except BaseException as e:errors.append('image not ready: '+repr(e))
    try:save(root/'evidence/host/SOURCE-POSTIDENTITY.json',source_identity(root/'source'))
    except BaseException as e:errors.append('host source: '+repr(e))
    save(root/'evidence/host/EXTERNAL-COLLECTION.json',{'status':'FAIL' if errors else 'PASS','errors':errors,'availableAddressed':rows,'primaryStatusesNeverRewritten':True})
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



def main():
    p = argparse.ArgumentParser(); p.add_argument('phase', choices=['prepare','build','layout','image-source','selfcheck','preflight','restart','r1','collect','verify-current','export']); p.add_argument('--root', required=True)
    a = p.parse_args(); root = Path(a.root).resolve()
    check(root.is_dir() and (root / 'OWNER.json').is_file(), 'OWNED_CURRENT_RUN_ROOT_REQUIRED')
    if a.phase == 'verify-current': current(root); return
    if a.phase == 'export': export(root); return
    record = {'phase': a.phase, 'status': 'FAIL', 'startedAt': time.time()}
    try:
        {'prepare':prepare,'build':build,'layout':lambda r:addressed(r,'layout'),'image-source':lambda r:addressed(r,'image-source'),'selfcheck':lambda r:probe(r,'selfcheck'),'preflight':lambda r:addressed(r,'preflight'),'restart':lambda r:addressed(r,'restart'),'r1':lambda r:addressed(r,'r1'),'collect':collect}[a.phase](root)
        record['status'] = 'PASS'
    except BaseException as e:
        record['error'] = redacted(type(e).__name__ + ': ' + str(e)); raise
    finally:
        record['finishedAt'] = time.time()
        save(root / 'evidence/host' / ('PHASE-' + a.phase + '.json'), record)


if __name__ == '__main__':
    main()
