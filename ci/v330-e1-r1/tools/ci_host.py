"""BRW1-v1 sole derived build and addressed Linux preflight; no input/composite/dependency/fallback routes."""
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
    # Only the explicitly gated BRW1 build receives an ephemeral token on stdin.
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
    check(mode=='selfcheck', 'FROZEN_DRIVER_SELFCHECK_ONLY')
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
    chain=[ci,'e2c7e004fa86b9ddd64a22366520456ec85c9989','1d4678784284671af6630a556a5bd771df8a34d6','6fe56727fbdf3150473de7cfad31a47f06628f73','3a0e230036904778686b38d5ea2680fb049afc4e','5a74e21e9f03af87b56295003979c91af5c0ddf0','eda8335feaa8387b60585f552f6f5d3761da71d3','bcd2c984c504edec6d0f96c7c0a144d29caefc74','bac2de511eaf32eaf2b9c0bf56d9b9e4732f9683',product,CONFIG['baseCommit']]
    trees=['d8a279968bbed4f7d4f76b7e3e25253d8a59a970','1a24347bbe70d75102ea869024f58eff666ac266','bc641d82ae247c8facc57b08d0dc3b6d5256a671','17f98e1c509bddccb5a577126e4c3cd7680bcfc4','8589b8445b6b3720a1b6758a8b83780347ee5750','1bd445993b1d7f2ab9d811f9df5fecb8273d370e','7fa1ce01e52527e59684be9d9931af283fc942d1','a8c6200c452ebd611daa8c24aaa0bbf0a36a0ffe',CONFIG['productTree']]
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
    check(os.environ['OPERATION'] == 'brw1-derived-linux-preflight', 'BRW1_DERIVED_ONLY')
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
    if kind=='brw1':
        from brw1_contract import provenance
        return provenance(slsa,HERE,CONFIG,origin)
    if 'buildDefinition' in slsa:  # SLSA v1, BuildKit documented layout.
        definition = slsa['buildDefinition']
        check(definition['buildType'] == 'https://github.com/moby/buildkit/blob/master/docs/attestations/slsa-definitions.md', 'SLSA_BUILD_TYPE')
        external = definition['externalParameters']; request = external['request']
        args = derived_request_args(request) if kind=='derived' else request['args']
        path = external['configSource']['path']
        graph = definition.get('internalParameters', {}).get('buildConfig', {}).get('llbDefinition')
    else:  # SLSA v0.2.
        check(slsa.get('buildType') == 'https://mobyproject.org/buildkit@v1', 'SLSA_BUILD_TYPE')
        check(kind!='derived','DERIVED_SLSA_V1_REQUIRED')
        args = slsa['invocation']['parameters']['args']; path = slsa['invocation']['configSource']['entryPoint']
        graph = slsa.get('buildConfig', {}).get('llbDefinition')
    check(isinstance(graph, list) and bool(graph), 'PROVENANCE_MODE_MAX_REQUIRED')
    expected_path = ('Dockerfile.img1-permissions' if kind=='derived' else 'delta/validation/Dockerfile.v330-gate-v4' if kind == 'composite' else 'Dockerfile' if kind == 'input' else 'validation/Dockerfile.v330-gate-v3')
    check(path in (expected_path, Path(expected_path).name), 'PROVENANCE_DOCKERFILE')
    if kind=='derived':
        check(slsa['runDetails']['metadata']['buildkit_completeness'].get('request')is True,'DERIVED_COMPLETE_NO_ARGS_REQUEST')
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
    r1_source=CONFIG.get('historicalConfig',CONFIG)['composite']
    check(contract['productAS']==data['product']['AS'] and contract['productTree']==data['product']['tree'] and contract['validationTree']==r1_source['validationTree'] and contract['effectiveTree']==r1_source['effectiveTree'] and contract['validationManifestSha256']==r1_source['manifestSHA256'],'R1_ORIGINAL_IDENTITY_BINDING')
    if 'historicalConfig'in CONFIG:
        from brw1_contract import contract as accepted_contract
        c=accepted_contract(HERE,CONFIG);check(c['source']['validationTree']==data['validation']['tree'] and c['source']['effectiveTree']==data['effective']['tree'] and c['source']['manifestSHA256']==CONFIG['composite']['manifestSHA256'],'NEW_BRW1_IDENTITY_BOUND_TO_UNCHANGED_R1_RULES')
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
    if kind in ('composite','derived','brw1'):return {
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
        headers={'User-Agent':'PQM-IMG1-v1-read-only-proof','Accept':'application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json, application/octet-stream'}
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










def current(root):
    image = current_image(root)['image']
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
    check(mode=='selfcheck' and os.getuid()==0,'ROOT_HOST_SELFCHECK_CONTROLLER_REQUIRED')
    if mode=='selfcheck':require_phases(root,['layout','image-source'])
    image=current_image(root)['image'];args=driver_argv(mode,image,root)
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
 assert data['product']['AS']=='2a81abdde120149860c1809b115428922a703fe9'and data['validation']['tree']=='8ac550d5212706ad64232a243202ce32067202bb'and data['effective']['tree']=='4471a83066f536e92c50d9758f864a0664ff903f'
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
    browser=load('preflight/browser-startup/browser-startup.json');check(browser.get('status')=='PASS' and browser.get('actualBrowserStartup')is True and browser.get('actualLinux')is True and (folder/'preflight/browser-startup/startup.png').stat().st_size>0,'ACTUAL_CHROMIUM_STARTUP')
    from ci_current import browser_proof
    browser_proof(folder)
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
        check(primary.get('phase')==phase,'PRIMARY_PHASE_BINDING')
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
    image=current_image(root)['image']
    if phase in ('preflight','restart','r1'):current(root)
    predecessors={'layout':['build-brw1'],'image-source':['layout'],'preflight':['layout','image-source','selfcheck'],'restart':['preflight'],'r1':['preflight','restart']}.get(phase,[])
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
    from ci_current import ledger
    ledger(folder,id,image,i['Name'].lstrip('/'))
    if i['State']['Running']:
        call(['docker','stop','--time','10',id],root,'stop-'+name,timeout=30);call(['docker','wait',id],root,'wait-stopped-'+name,timeout=30)
        after=json.loads(call(['docker','inspect',id],root,'stopped-'+name,timeout=30))[0];check(after['State']['Running'] is False,'STABLE_EVIDENCE_BEFORE_EXPORT')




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




def derived_request_args(request):
    check(isinstance(request,dict),'DERIVED_REQUEST_OBJECT_REQUIRED')
    check(request.get('frontend')=='dockerfile.v0','DERIVED_DOCKERFILE_FRONTEND')
    check(request.get('locals')==[{'name':'context'},{'name':'dockerfile'}],'DERIVED_EXACT_LOCAL_INPUTS')
    check(set(request)<={'compatibilityVersion','frontend','locals','args','secrets','ssh'},'UNAPPROVED_DERIVED_REQUEST_INPUT')
    for name in ('secrets','ssh'):
        if name in request:check(request[name]==[],'NO_DERIVED_SECRETS_OR_SSH')
    args=request['args'] if 'args'in request else {}
    check(isinstance(args,dict)and all(isinstance(k,str)and isinstance(v,str)for k,v in args.items()),'DERIVED_ARGS_STRING_MAP_REQUIRED')
    check(not args,'DERIVED_EXACT_NO_ARGS_CONTRACT')
    packaging_contract()
    return args


def reuse_spec():
    s=CONFIG['derivedReuse']
    pins={'image':'ghcr.io/dsolovei-profzakupivli/pqm-v330-gate-ci@sha256:e415aa382e15ccc348030feaaff6985241b123e9d862c366919b14aaf7286ab0',
          'runtimeManifestDigest':'sha256:5bf4e7f3966ddd76ec19b2a4cc5270d6ba2a56826d9420ba160e612db7bc7c39',
          'configDigest':'sha256:33d4f53e613ca1163c2525d57232ccad7258be7ed47852440c2790f40a800ee6',
          'attestationManifestDigest':'sha256:40d74741bf10c6fb5a316ae714586613914c0deedf49e5ef9ae1f0050162856e',
          'metadataLayerDigest':'sha256:b8af8e21120046a6ff3c1c99a518305efd3d0c7471dc115a6d54bcda5252c0ab',
          'metadataDiffID':'sha256:e4cd3c87bd37666c48533cecbead8680474678964f93cb5ca1a13096e9b536be',
          'originCICommit':'1d4678784284671af6630a556a5bd771df8a34d6','originCITree':'1a24347bbe70d75102ea869024f58eff666ac266',
          'originRunId':'50535203348','originAttempt':'1','originArtifactId':'17328777734',
          'archiveSHA256':'a511f675312c34ac94cd5b71d0912d2901c8def9886fb5af0030cd26148403fe',
          'manifestSEAL':'dcada771a985875624679c530c5fee373ce0f0a0b55ef6577f69e4ea30ab4ab6'}
    check(all(s[k]==v for k,v in pins.items())and s['rebuildAllowed']is False,'EXACT_ACCEPTED_REUSE_PINS_NO_REBUILD')
    check(s['originBuildCommandExit']==0 and s['originVerificationStatus']=='FAIL'and s['evidenceFile']=='derived-origin.zip','PRIMARY_B6_FAIL_RETAINED')
    return s


def derived_origin(archive):
    s=reuse_spec();check(digest(archive)==s['archiveSHA256'],'DERIVED_ORIGIN_ARCHIVE_SHA')
    files={};selected={};wanted={'MANIFEST.json','SEAL.sha256','host/IDENTITY.json','host/SOURCE-BEFORE.json','host/PHASE-prepare.json','host/PHASE-build.json','host/build-derived.json','host/build-derived-logs.json','host/BASE-VERIFICATION.json','host/BASE-PACKAGING-METADATA.json','host/derived-registry-provenance.json'}
    with zipfile.ZipFile(archive)as z:
        check(set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256'}and len(z.namelist())==2,'DERIVED_ORIGIN_ZIP_SET')
        with z.open('evidence.tar.gz')as f:
            h=hashlib.sha256()
            for block in iter(lambda:f.read(1024**2),b''):h.update(block)
        check(z.read('evidence.tar.gz.sha256').decode().split()==[h.hexdigest(),'evidence.tar.gz'],'DERIVED_ORIGIN_TAR_SHA')
        with z.open('evidence.tar.gz')as f,tarfile.open(fileobj=f,mode='r|gz')as t:
            for m in t:
                path=PurePosixPath(m.name);check(path.as_posix()==m.name and not path.is_absolute()and'..'not in path.parts and path.parts[0]=='evidence','DERIVED_ORIGIN_SAFE_PATH')
                if m.isdir():continue
                name=path.relative_to('evidence').as_posix();check(m.isfile()and name not in files,'DERIVED_ORIGIN_UNIQUE_REGULAR')
                raw=t.extractfile(m).read();files[name]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
                if name in wanted:selected[name]=raw
    check(wanted<=set(selected),'DERIVED_ORIGIN_REQUIRED_RECEIPTS')
    manifest=json.loads(selected['MANIFEST.json']);check(files['MANIFEST.json']['sha256']==s['manifestSEAL']and selected['SEAL.sha256'].decode().split()==[s['manifestSEAL'],'MANIFEST.json'],'DERIVED_ORIGIN_SEAL')
    expected={r['path']:{'bytes':r['bytes'],'sha256':r['sha256']}for r in manifest['members']}
    check(len(expected)==len(manifest['members'])==71 and expected=={k:v for k,v in files.items()if k not in('MANIFEST.json','SEAL.sha256')},'DERIVED_ORIGIN_COMPLETE_71')
    check(str(manifest['runId'])==s['originRunId']and str(manifest['attempt'])==s['originAttempt'],'DERIVED_ORIGIN_RUN')
    def item(name):return json.loads(selected['host/'+name+'.json'])
    i=item('IDENTITY');check(i['ciSHA']==s['originCICommit']and i['ciTree']==s['originCITree']and i['productSHA']=='2a81abdde120149860c1809b115428922a703fe9'and i['productTree']==CONFIG['productTree'],'DERIVED_ORIGIN_SOURCE_BINDING')
    source=item('SOURCE-BEFORE');check(source['productFiles']==1452 and source['validationFiles']==19 and source['effectiveFiles']==1471 and source['effectiveTree']==CONFIG['composite']['effectiveTree']and source['manifestSha256']==CONFIG['composite']['manifestSHA256'],'DERIVED_ORIGIN_EFFECTIVE1471')
    failed=item('PHASE-build');check(item('PHASE-prepare')['status']=='PASS'and failed['status']=='FAIL'and failed['error']=="KeyError: 'args'",'PRIMARY_VERIFICATION_FAIL_NOT_RECLASSIFIED')
    log=item('build-derived-logs');args=log['argv'];check(log['exitCode']==0 and args[:3]==['docker','buildx','build']and'--push'in args and'--provenance=mode=max'in args,'PRIMARY_DERIVED_BUILD_EXIT0')
    check(args[args.index('--builder')+1]=='pqm-v330-50535203348-1'and args[args.index('--platform')+1]=='linux/amd64','PRIMARY_EXPLICIT_BUILDER_PLATFORM')
    check(not any(a.startswith(('--build-arg','--label','--secret','--ssh'))for a in args),'PRIMARY_DERIVED_NO_ARGUMENTS')
    metadata=item('build-derived');tag=CONFIG['registry']['gate']+':img1-v1-'+CONFIG['packaging']['contractSHA256'][:12]+'-50535203348-1'
    check(metadata['image.name']==tag and args[args.index('-t')+1]==tag and metadata['containerimage.digest']==s['image'].split('@')[1],'PRIMARY_DERIVED_TAG_DIGEST')
    env=metadata['buildx.build.provenance']['invocation']['environment'];origin={'runId':s['originRunId'],'attempt':s['originAttempt'],'ciSHA':s['originCICommit']}
    check(all(env[k]==origin[v]for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items()),'PRIMARY_BUILD_ORIGIN_FIELDS')
    base=item('BASE-VERIFICATION');check(base['status']=='PASS'and base['gateBase']['image']==CONFIG['gateReuse']['image']and base['compositeBase']['image']==packaging_contract()['base']['image']and base['originalCompositeRuntime']=='FAIL','ORIGIN_CHAIN_428_33_DERIVED')
    check(item('BASE-PACKAGING-METADATA')['manifestSHA256']==CONFIG['composite']['manifestSHA256'],'PRIMARY_MANIFEST_PIN')
    return {'role':'PRIMARY_B6_BUILD_WITH_VERIFICATION_FAIL','runId':origin['runId'],'attempt':origin['attempt'],'ciSHA':origin['ciSHA'],'ciTree':s['originCITree'],'artifactId':s['originArtifactId'],'archiveSHA256':s['archiveSHA256'],'manifestSEAL':s['manifestSEAL'],'sealedMembers':71,'buildCommandExit':0,'originalVerification':'FAIL','originalPhase':failed,'originalMetadata':metadata,'originalSLSAProjection':json.loads(item('derived-registry-provenance')['stdout'])}


def registry_identity(root,reader,kind,spec,metadata,origin,input_image=None,record=True):
    destination=spec['image'].split('@')[0];d=spec['image'].split('@')[1]
    check(destination==CONFIG['registry']['gate']and re.fullmatch('sha256:[0-9a-f]{64}',d),'EXACT_REGISTRY_REPOSITORY_DIGEST')
    def document(value,label,expected_size=None):
        check(bool(re.fullmatch('sha256:[0-9a-f]{64}',value)),'REGISTRY_DESCRIPTOR_DIGEST')
        raw=reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+value,2*1024**2)
        check('sha256:'+hashlib.sha256(raw).hexdigest()==value and(expected_size is None or len(raw)==expected_size),'REGISTRY_DOCUMENT_DIGEST_SIZE:'+label)
        if record:save(root/('evidence/host/'+kind+'-registry-'+label+'.json'),{'Method':'GET','digest':value,'bytes':len(raw),'stdout':raw.decode(),'exitCode':0})
        result=json.loads(raw);check(isinstance(result,dict),'REGISTRY_DOCUMENT_OBJECT');return result,len(raw)
    index,index_size=document(d,'index');check(index.get('schemaVersion')==2 and index.get('mediaType')in('application/vnd.oci.image.index.v1+json','application/vnd.docker.distribution.manifest.list.v2+json'),'ATTESTED_IMAGE_INDEX_REQUIRED')
    runtime=[];attestations=[]
    for row in index['manifests']:
        (attestations if row.get('annotations',{}).get('vnd.docker.reference.type')=='attestation-manifest'else runtime).append(row)
    check(len(runtime)==1 and runtime[0].get('platform')=={'architecture':'amd64','os':'linux'},'SINGLE_EXACT_AMD64_RUNTIME')
    child=runtime[0];manifest,_=document(child['digest'],'runtime',child['size'])
    check(manifest.get('schemaVersion')==2 and manifest.get('mediaType')in('application/vnd.oci.image.manifest.v1+json','application/vnd.docker.distribution.manifest.v2+json'),'RUNTIME_MANIFEST_REQUIRED')
    config_raw=reader.blob(manifest['config']);config=json.loads(config_raw)
    check(config['os']=='linux'and config['architecture']=='amd64','REGISTRY_CONFIG_PLATFORM')
    for key,value in image_labels(kind).items():check(config['config']['Labels'].get(key)==value,'REGISTRY_SOURCE_LABEL:'+key)
    if record:(root/('evidence/host/'+kind+'-full-config.json')).write_bytes(config_raw)
    metadata_contract(metadata,d,index['mediaType'],manifest['config']['digest'],index_size)
    check(child['digest']==spec['runtimeManifestDigest']and manifest['config']['digest']==spec['configDigest'],'EXACT_RUNTIME_CONFIG_PINS')
    check([x['digest']for x in attestations]==[spec['attestationManifestDigest']],'EXACT_ATTESTATION_PIN')
    statements=[]
    for i,row in enumerate(attestations):
        check(row.get('platform')=={'architecture':'unknown','os':'unknown'}and row['annotations'].get('vnd.docker.reference.digest')==child['digest'],'ATTESTATION_TARGET_PLATFORM')
        att,_=document(row['digest'],'attestation-'+str(i),row['size'])
        check(att.get('schemaVersion')==2 and att.get('mediaType')in('application/vnd.oci.image.manifest.v1+json','application/vnd.docker.distribution.manifest.v2+json'),'ATTESTATION_MANIFEST_REQUIRED')
        if'artifactType'in att:check(att['artifactType']=='application/vnd.docker.attestation.manifest.v1+json'and att.get('subject',{}).get('digest')==child['digest'],'ATTESTATION_ARTIFACT_SUBJECT')
        if'subject'in att:check(att['subject']['digest']==child['digest'],'ATTESTATION_SUBJECT')
        slsa_layers=[b for b in att['layers']if b.get('mediaType')=='application/vnd.in-toto+json'and b.get('annotations',{}).get('in-toto.io/predicate-type')in('https://slsa.dev/provenance/v1','https://slsa.dev/provenance/v0.2')]
        check(len(slsa_layers)==1,'ONE_SLSA_PREDICATE_REQUIRED')
        raw=reader.blob(slsa_layers[0]);statement=json.loads(raw);check(statement.get('_type')in('https://in-toto.io/Statement/v0.1','https://in-toto.io/Statement/v1'),'IN_TOTO_STATEMENT')
        check(statement.get('predicateType')==slsa_layers[0]['annotations']['in-toto.io/predicate-type'],'PREDICATE_TYPE_BINDING')
        check(len(statement['subject'])==1 and statement['subject'][0]['digest'].get('sha256')==child['digest'].split(':')[1],'SLSA_SUBJECT_RUNTIME')
        if record:(root/('evidence/host/'+kind+'-statement-'+str(i)+'.json')).write_bytes(raw)
        statements.append(statement)
    slsa=statements[0]['predicate'];identity=provenance_identity(slsa,kind,origin,input_image)
    if kind=='derived':
        completeness=slsa['runDetails']['metadata']['buildkit_completeness'];check(completeness.get('request')is True,'DERIVED_COMPLETE_NO_ARGS_REQUEST')
        import base64
        infos=slsa['runDetails']['metadata']['buildkit_metadata']['source']['infos'];check(len(infos)==1 and infos[0]['filename']=='Dockerfile.img1-permissions','EXACT_EMBEDDED_RECIPE_SOURCE')
        raw=base64.b64decode(infos[0]['data'],validate=True);check(raw==(HERE/CONFIG['packaging']['recipe']).read_bytes()and hashlib.sha256(raw).hexdigest()==CONFIG['packaging']['recipeSHA256'],'EXACT_EMBEDDED_RECIPE_BYTES')
    if record:save(root/('evidence/host/'+kind+'-registry-provenance.json'),{'Method':'GET','stdout':json.dumps({'SLSA':slsa}),'exitCode':0})
    result={'image':spec['image'],'indexDigest':d,'platformManifestDigest':child['digest'],'configDigest':manifest['config']['digest'],'attestationDigests':[x['digest']for x in attestations],'provenanceRequested':'mode=max','publishedSLSAVerified':True,'provenanceIdentity':identity,'metadataConfigDigestPresent':'containerimage.config.digest'in metadata}
    if record:save(root/('evidence/host/IMAGE-'+kind+'.json'),result)
    return result,manifest,config,slsa


def _verify_base_b7(root):
    require_phases(root,['prepare']);s=reuse_spec();c=packaging_contract();manifest_data()
    current_run={'runId':os.environ['GITHUB_RUN_ID'],'attempt':os.environ['GITHUB_RUN_ATTEMPT'],'ciSHA':os.environ['EXPECTED_CI_SHA']}
    check(current_run['attempt']=='1'and current_run['runId']not in('50485894639','50526807611','50535203348')and current_run['ciSHA']!=s['originCICommit'],'NEW_VERIFICATION_RUN_NOT_NEW_BUILD')
    with(root/'evidence/host/VERIFICATION-INTENT.json').open('x')as f:json.dump({'image':s['image'],'verificationRun':current_run,'builds':0,'registryWrites':0,'rebuildAllowed':False},f)
    gate=primary_origin(HERE/CONFIG['gateReuse']['evidenceFile'],CONFIG['gateReuse']);base=composite_origin(HERE/c['base']['evidenceFile'],c);derived=derived_origin(HERE/s['evidenceFile'])
    save(root/'evidence/host/PRIMARY-GATE-ORIGIN.json',gate);save(root/'evidence/host/PRIMARY-COMPOSITE-ORIGIN.json',base);save(root/'evidence/host/PRIMARY-DERIVED-ORIGIN.json',derived)
    def origin(x):return{k:x[k]for k in('runId','attempt','ciSHA')}
    reader=RegistryRead(root)
    try:
        old_proof,old_runtime,old_config,_=registry_identity(root,reader,'base',CONFIG['gateReuse'],gate['originalMetadata'],origin(gate),CONFIG['inputReuse']['image'])
        base_proof,base_runtime,base_config,_=registry_identity(root,reader,'composite',c['base'],base['originalMetadata'],origin(base))
        proof,runtime,config,slsa=registry_identity(root,reader,'derived',s,derived['originalMetadata'],origin(derived))
        check(base_runtime['layers'][:len(old_runtime['layers'])]==old_runtime['layers']and base_config['rootfs']['diff_ids'][:len(old_config['rootfs']['diff_ids'])]==old_config['rootfs']['diff_ids'],'ORIGINAL_GATE_PREFIX_CHAIN')
        old_layer=reader.blob(base_runtime['layers'][35]);before=base_permission_evidence(old_layer,base_runtime['layers'][35],base_config['rootfs']['diff_ids'][35],c)
        check(runtime['layers'][-1]['digest']==s['metadataLayerDigest']and config['rootfs']['diff_ids'][-1]==s['metadataDiffID'],'EXACT_DERIVED_METADATA_LAYER_DIFFID')
        new_layer=reader.blob(runtime['layers'][-1]);delta=derived_filesystem(base_runtime,base_config,runtime,config,new_layer,c)
        projection=derived['originalSLSAProjection'];check(slsa==(projection.get('SLSA')or projection.get('linux/amd64',{}).get('SLSA')),'PRIMARY_RAW_PREDICATE_BINDING')
        (root/'evidence/host/base-permission-layer.tar.gz').write_bytes(old_layer);(root/'evidence/host/derived-metadata-layer.tar.gz').write_bytes(new_layer)
        save(root/'evidence/host/BASE-PACKAGING-METADATA.json',before);save(root/'evidence/host/DERIVED-METADATA-DELTA.json',delta)
    finally:reader.token=None
    call(['docker','pull','--platform','linux/amd64',s['image']],root,'pull-derived',timeout=600)
    info=json.loads(call(['docker','image','inspect',s['image']],root,'image-inspect'))[0]
    check(info['Id']==s['configDigest']and s['image']in info['RepoDigests']and info['Os']=='linux'and info['Architecture']=='amd64','ACTUAL_PULL_IDENTITY')
    check(info['Config']['User']=='10001:10001'and info['Config']['Entrypoint']==['python','-B','validation/docker_release_gate_v330_v4.py']and info['Config']['Cmd']==config['config']['Cmd']and info['Config']['WorkingDir']=='/app','ACTUAL_PULL_RUNTIME_CONFIGURATION')
    for key,value in image_labels('derived').items():check(info['Config']['Labels'].get(key)==value,'PULLED_SOURCE_LABEL:'+key)
    check(info['Config']['Env']==config['config']['Env']and info['Config'].get('Healthcheck')==config['config'].get('Healthcheck'),'PULLED_ENV_HEALTHCHECK')
    check(shutil.disk_usage(root).free>=30*1024**3,'POST_VERIFY_DISK_RESERVE_30G')
    save(root/'evidence/host/IMAGE-VERIFICATION-RECEIPT.json',{'status':'PASS','image':s['image'],'contract':'IMG1-v1','contractSHA256':CONFIG['packaging']['contractSHA256'],'recipeSHA256':CONFIG['packaging']['recipeSHA256'],'primaryBuildOrigin':origin(derived),'primaryGateOrigin':origin(gate),'primaryCompositeOrigin':origin(base),'originalB6Verification':'FAIL','originalCompositeRuntime':'FAIL','verificationRun':current_run,'proof':proof,'filesystemDelta':delta,'builds':0,'registryWrites':0,'actualPull':'PASS'})
    save(root/'evidence/host/IMAGES.json',{'gate':s['image'],'base':c['base']['image'],'originalGateBase':CONFIG['gateReuse']['image']})


def r1_with_postidentity(root):
    addressed(root,'r1')
    # Existing end-of-run source guards run as primary checks, never as collection retries.
    save(root/'evidence/host/SOURCE-POSTIDENTITY.json',source_identity(root/'source'))
    addressed(root,'postidentity')


def collect(root):
    errors=[];rows=[];phases={}
    for name in ('prepare','verify-base','build-brw1','layout','image-source','selfcheck','preflight','restart','r1'):
        path=root/('evidence/host/PHASE-'+name+'.json')
        try:phases[name]=json.loads(path.read_bytes())if path.is_file()else{'status':'NOT_RUN'}
        except Exception as e:errors.append('phase receipt '+name+': '+repr(e));phases[name]={'status':'UNREADABLE'}
    image=None
    if phases['build-brw1'].get('status')=='PASS':
        try:
            image=current_image(root)['image']
        except Exception as e:errors.append('verified image receipt: '+repr(e));image=None
    if image:
        for area in ('containers','addressed'):
            for folder in sorted((root/'evidence'/area).glob('*')):
                if not folder.is_dir():continue
                try:
                    ledger=folder/'host-commands.json'
                    if not ledger.is_file():continue
                    made=[x for x in json.loads(ledger.read_bytes())if x.get('args',[])[:2]==['docker','create']and x.get('exitCode')==0]
                    check(len(made)<=1,'ONE_OWNED_CREATE_FOR_COLLECTION')
                    if not made:continue
                    target=made[0]['stdout'].strip();stop_owned(root,folder,image)
                    before=json.loads(call(['docker','inspect',target],root,'collect-'+area+'-'+folder.name+'-before'))[0]
                    check(before['Id']==target and before['Config']['Image']==image and before['State']['Running']is False,'OWNED_STOPPED_CONTAINER_COLLECTION')
                    # Raw retrieval only: no semantic_proof, source verifier or driver assess.
                    proc=subprocess.run(['docker','logs','--timestamps',target],capture_output=True,text=True,timeout=60)
                    raw=proc.stdout+proc.stderr;log=folder/'collection-only.log';log.write_text(raw,encoding='utf-8')
                    check(proc.returncode==0,'COLLECTION_LOGS_FAILED')
                    after=json.loads(call(['docker','inspect',target],root,'collect-'+area+'-'+folder.name+'-after'))[0]
                    check(after['Id']==target and after['Config']['Image']==image and before['Name']==after['Name'] and before['Created']==after['Created'] and before['State']==after['State'],'COLLECTION_RUN_IDENTITY_STABLE')
                    row={'area':area,'folder':folder.name,'containerId':target,'image':image,'status':'PASS','log':log.name,'bytes':log.stat().st_size,'sha256':digest(log),'assertionsExecuted':0};save(folder/'COLLECTION-ONLY.json',row);rows.append(row)
                except BaseException as e:errors.append(area+'/'+folder.name+': '+repr(e))
    save(root/'evidence/host/EXTERNAL-COLLECTION.json',{'status':'FAIL'if errors else'PASS','primaryPhases':phases,'errors':errors,'availableRuntime':rows,'imageReady':image is not None,'runtimeCollection':'performed for owned created containers'if image else'NOT_RUN; image verification not PASS','assertionsExecuted':0,'primaryStatusesNeverRewritten':True,'overallAcceptance':'NOT decided by collector; mandatory phase receipts required'})
    check(not errors,'EXTERNAL_COLLECTION_INCOMPLETE')


def verify_base(root):
    global CONFIG
    active=CONFIG
    # B3/B5/B6 identities remain their original source contracts, not the new BRW1 tree.
    try:
        CONFIG=active['historicalConfig']
        _verify_base_b7(root)
    finally:CONFIG=active
    (root/'evidence/host/IMAGES.json').rename(root/'evidence/host/BASE-IMAGES.json')
    (root/'evidence/host/IMAGE-VERIFICATION-RECEIPT.json').rename(root/'evidence/host/BASE-IMAGE-VERIFICATION-RECEIPT.json')
    from brw1_contract import sealed,contract
    c=contract(HERE,CONFIG);spec=CONFIG['brw1']['b7Evidence'];b7=sealed(HERE/spec['file'],spec)
    check(b7['baseRuntime']['layers']==c['base']['requiredLayerPrefix']and b7['baseConfig']['rootfs']['diff_ids']==c['base']['requiredDiffIDPrefix'],'BRW1_B7_EXACT_BASE_PREFIX')
    save(root/'evidence/host/B7-ACCEPTED-EVIDENCE.json',b7)
    save(root/'evidence/host/SOURCE-AFTER-BASE-VERIFY.json',source_identity(root/'source'))

def brw1_context(root):
    from brw1_contract import contract
    c=contract(HERE,CONFIG);folder=root/'brw1-build-context';folder.mkdir(exist_ok=False)
    sources={'Dockerfile':HERE/CONFIG['brw1']['recipe'],'adapter.py':HERE/'composite/delta/validation/v330_lnx_preflight_v4.py','VALIDATION-MANIFEST.json':HERE/CONFIG['composite']['manifest']}
    for name,path in sources.items():
        check(not path.is_symlink()and digest(path)==c['context'][name],'BRW1_CONTEXT_EXACT_BYTES:'+name)
        shutil.copyfile(path,folder/name)
    check({p.name for p in folder.iterdir()}==set(c['context'])and all(p.is_file()and not p.is_symlink()for p in folder.iterdir()),'BRW1_CONTEXT_ONLY_THREE_REGULAR_FILES')
    save(root/'evidence/host/BRW1-BUILD-CONTEXT.json',{'status':'PASS','files':{n:digest(folder/n)for n in sources},'contractSHA256':CONFIG['brw1']['contractSHA256'],'inputOrDependencyBuild':False})
    return folder

def brw1_registry(root,reader,metadata,origin,record=True):
    d=metadata['containerimage.digest'];check(re.fullmatch('sha256:[0-9a-f]{64}',d),'BRW1_NEW_INDEX_DIGEST')
    raw=reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+d,2*1024**2)
    check('sha256:'+hashlib.sha256(raw).hexdigest()==d,'BRW1_INDEX_DISCOVERY_SHA')
    index=json.loads(raw);runtime=[r for r in index['manifests']if r.get('platform')=={'architecture':'amd64','os':'linux'}]
    attest=[r for r in index['manifests']if r.get('annotations',{}).get('vnd.docker.reference.type')=='attestation-manifest']
    check(len(runtime)==len(attest)==1 and len(index['manifests'])==2,'BRW1_EXACT_RUNTIME_AND_ATTESTATION')
    child=runtime[0];body=reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+child['digest'],2*1024**2)
    check(len(body)==child['size']and 'sha256:'+hashlib.sha256(body).hexdigest()==child['digest'],'BRW1_RUNTIME_DISCOVERY_SHA')
    spec={'image':CONFIG['registry']['gate']+'@'+d,'runtimeManifestDigest':child['digest'],'configDigest':json.loads(body)['config']['digest'],'attestationManifestDigest':attest[0]['digest']}
    check(spec['image']!=CONFIG['derivedReuse']['image'],'BRW1_NEW_DIGEST_NOT_BASE')
    return registry_identity(root,reader,'brw1',spec,metadata,origin,record=record)

def build_brw1(root):
    require_phases(root,['prepare','verify-base'])
    from brw1_contract import contract,filesystem
    c=contract(HERE,CONFIG);manifest_data()
    check(CONFIG['brw1']['maxDerivedBuilds']==1 and CONFIG['brw1']['fallbackAllowed']is False,'BRW1_ONE_BUILD_NO_FALLBACK')
    new={'runId':os.environ['GITHUB_RUN_ID'],'attempt':os.environ['GITHUB_RUN_ATTEMPT'],'ciSHA':sha40(os.environ['EXPECTED_CI_SHA'])}
    check(new['attempt']=='1'and re.fullmatch('[0-9]+',new['runId'])and new['runId']not in('50485894639','50526807611','50535203348','50577571579'),'BRW1_FRESH_BUILD_RUN_ATTEMPT1')
    token=os.environ.get('GHCR_TOKEN');check(bool(token),'BRW1_EPHEMERAL_TOKEN_REQUIRED')
    # Exclusive intent makes a second invocation fail before any build or login.
    with(root/'evidence/host/BRW1-BUILD-INTENT.json').open('x')as f:json.dump({'contract':'BRW1-v1','buildRun':new,'maximumBuilds':1,'fallback':False,'recipeSHA256':CONFIG['brw1']['recipeSHA256'],'contractSHA256':CONFIG['brw1']['contractSHA256'],'manifestSHA256':CONFIG['composite']['manifestSHA256'],'base':c['base']['image'],'repository':CONFIG['registry']['gate']},f)
    folder=brw1_context(root);auth=root/'brw1-docker-auth';auth.mkdir(mode=0o700)
    builder='pqm-v330-brw1-'+new['runId']+'-'+new['attempt']
    env=dict(os.environ,DOCKER_CONFIG=str(auth),BUILDX_CONFIG=str(auth/'buildx'),BUILDX_BUILDER=builder);env.pop('GHCR_TOKEN',None)
    created=False;reader=None
    try:
        names=call(['docker','buildx','ls','--format','{{.Name}}'],root,'brw1-builder-list',env=env,timeout=60)
        check(builder not in [n.strip().rstrip('*')for n in names.splitlines()],'BRW1_BUILDER_NAME_CONFLICT')
        call(['docker','buildx','create','--name',builder,'--driver','docker-container'],root,'brw1-builder-create',env=env,timeout=60);created=True
        builder_ready(call(['docker','buildx','inspect',builder,'--bootstrap','--timeout','120s'],root,'brw1-builder-bootstrap',env=env,timeout=150),builder)
        call(['docker','login','ghcr.io','--username',os.environ['GITHUB_ACTOR'],'--password-stdin'],root,'brw1-registry-login',env=env,stdin=token,timeout=60)
        reader=RegistryRead(root);tag=CONFIG['registry']['gate']+':brw1-v1-'+CONFIG['composite']['manifestSHA256'][:12]+'-'+new['runId']+'-'+new['attempt']
        try:reader.request('v2/dsolovei-profzakupivli/pqm-v330-gate-ci/manifests/'+tag.split(':')[-1],2*1024**2)
        except RuntimeError as error:check(str(error)=='REGISTRY_GET_PROOF_DENIED:404','BRW1_TAG_ABSENCE_NOT_PROVEN')
        else:raise ValueError('BRW1_TAG_ALREADY_EXISTS_NO_OVERWRITE')
        metadata=root/'evidence/host/build-brw1.json'
        argv=['docker','buildx','build','--builder',builder,'--platform','linux/amd64','--progress','plain','--provenance=mode=max','--push','--metadata-file',str(metadata),'-t',tag,'-f',str(folder/'Dockerfile'),str(folder)]
        call(argv,root,'build-brw1-logs',env=env,timeout=900)
        m=json.loads(metadata.read_bytes());check(m['image.name']==tag,'BRW1_METADATA_TAG')
        e=m['buildx.build.provenance']['invocation']['environment']
        for k,v in {'github_run_id':'runId','github_run_attempt':'attempt','github_workflow_sha':'ciSHA'}.items():check(isinstance(e,dict)and e.get(k)==new[v],'BRW1_METADATA_CURRENT_ORIGIN:'+k)
        proof,rt,config,slsa=brw1_registry(root,reader,m,new)
        b7=json.loads((root/'evidence/host/B7-ACCEPTED-EVIDENCE.json').read_bytes())
        rawlayers=[]
        for i,desc in enumerate(rt['layers'][38:]):
            raw=reader.blob(desc);rawlayers.append(raw);(root/('evidence/host/brw1-layer-'+str(i)+'.tar.gz')).write_bytes(raw)
        delta=filesystem(b7['baseRuntime'],b7['baseConfig'],rt,config,rawlayers,c,slsa)
        save(root/'evidence/host/BRW1-FILESYSTEM-DELTA.json',delta)
        image=proof['image'];call(['docker','pull','--platform','linux/amd64',image],root,'brw1-pull',env=env,timeout=600)
        info=json.loads(call(['docker','image','inspect',image],root,'brw1-image-inspect',env=env))[0]
        check(info['Id']==proof['configDigest']and image in info['RepoDigests']and info['Os']=='linux'and info['Architecture']=='amd64','BRW1_ACTUAL_PULL_IDENTITY')
        # Docker's projection may omit raw fields; full raw Config was checked above.
        for key in ('User','Env','Entrypoint','Cmd','WorkingDir','Labels','Healthcheck'):
            check(info['Config'].get(key)==config['config'].get(key),'BRW1_PULL_RUNTIME_CONFIG:'+key)
        check(info['RootFS']['Layers']==config['rootfs']['diff_ids'],'BRW1_PULL_DIFFID_IDENTITY')
        save(root/'evidence/host/SOURCE-AFTER-BUILD.json',source_identity(root/'source'))
        check(shutil.disk_usage(root).free>=30*1024**3,'BRW1_POST_BUILD_DISK_RESERVE')
        save(root/'evidence/host/IMAGES.json',{'gate':image,'base':c['base']['image'],'originalGateBase':CONFIG['gateReuse']['image']})
        from ci_current import image_bindings
        bindings=image_bindings(root,len(rt['layers'])-38)
        composite_image=json.loads((HERE/CONFIG['historicalConfig']['packaging']['contract']).read_bytes())['base']['image']
        save(root/'evidence/host/BRW1-BUILD-RECEIPT.json',{'status':'PASS','contract':'BRW1-v1','contractSHA256':CONFIG['brw1']['contractSHA256'],'recipeSHA256':CONFIG['brw1']['recipeSHA256'],'buildRun':new,'image':image,'proof':proof,'derivedBuilds':1,'inputBuilds':0,'compositeBuilds':0,'dependencyReinstalls':0,'actualPull':'PASS','b7PrimaryPreflight':'FAIL','b7Verification':'PASS','originChain':[CONFIG['gateReuse']['image'],composite_image,c['base']['image'],image],'newEffectiveTree':CONFIG['composite']['effectiveTree'],'filesystemDelta':delta,'tag':tag,'imageBytes':info.get('Size'),'evidenceBindings':bindings})
    finally:
        primary=sys.exc_info()[1]
        if reader is not None:reader.token=None
        try:
            if created:
                try:call(['docker','buildx','rm',builder],root,'brw1-builder-cleanup',env=env,timeout=60)
                except BaseException as cleanup:
                    save(root/'evidence/host/BRW1-CLEANUP-FAIL.json',{'error':redacted(repr(cleanup)),'primaryPreserved':primary is not None})
                    if primary is None:raise
        finally:
            check(auth.parent==root and auth.name=='brw1-docker-auth'and not auth.is_symlink(),'BRW1_OWNED_AUTH_CLEANUP')
            shutil.rmtree(auth)


def current_image(root):
    from ci_current import image
    return image(root,globals(),full=False)

def final_verify(root):
    from ci_current import final
    print(json.dumps(final(root,globals())))


def main():
    p = argparse.ArgumentParser(); p.add_argument('phase', choices=['prepare','verify-base','build-brw1','layout','image-source','selfcheck','preflight','restart','r1','collect','verify-current','export','final']); p.add_argument('--root', required=True)
    a = p.parse_args(); root = Path(a.root).resolve()
    check(root.is_dir() and (root / 'OWNER.json').is_file(), 'OWNED_CURRENT_RUN_ROOT_REQUIRED')
    from ci_current import context
    context(root,a.phase)
    if a.phase == 'verify-current': current(root); return
    if a.phase == 'export': export(root); return
    if a.phase == 'final': final_verify(root); return
    record = {'phase': a.phase, 'status': 'FAIL', 'startedAt': time.time()}
    try:
        {'prepare':prepare,'verify-base':verify_base,'build-brw1':build_brw1,'layout':lambda r:addressed(r,'layout'),'image-source':lambda r:addressed(r,'image-source'),'selfcheck':lambda r:probe(r,'selfcheck'),'preflight':lambda r:addressed(r,'preflight'),'restart':lambda r:addressed(r,'restart'),'r1':r1_with_postidentity,'collect':collect}[a.phase](root)
        record['status'] = 'PASS'
    except BaseException as e:
        record['error'] = redacted(type(e).__name__ + ': ' + str(e)); raise
    finally:
        record['finishedAt'] = time.time()
        save(root / 'evidence/host' / ('PHASE-' + a.phase + '.json'), record)


if __name__ == '__main__':
    main()
