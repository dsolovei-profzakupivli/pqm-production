"""Only the approved Sandbox Native commands 40--46; never a release gate."""
from pathlib import Path
import argparse, hashlib, importlib.util, json, os, platform, sqlite3
import re, subprocess, sys, time, traceback

HERE = Path(__file__).resolve().parent

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def load_contract():
    return json.loads((HERE / 'contract.json').read_bytes())

def identity(root, contract, effective=False):
    raw = (HERE.parent / 'pqm-excel-batch/manifests/sandbox.json').read_bytes()
    if sha(raw) != contract['baseManifestSHA256']:
        raise ValueError('Base manifest identity differs')
    files = json.loads(raw)['files']
    if len(files) != 1354:
        raise ValueError('Base manifest cardinality differs')
    for name, value in files.items():
        expected = contract['tests'].get(name, value) if effective else value
        path = root / name
        data = path.read_bytes()
        blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
        if path.is_symlink() or sha(data) != expected['sha256'] or blob != expected['gitBlob']:
            raise ValueError('Source identity differs: ' + name)
        if os.name != 'nt' and bool(path.stat().st_mode & 0o111) != (expected['mode'] == '100755'):
            raise ValueError('Source mode differs: ' + name)
    return {'files': len(files), 'nonTestFilesUnchanged': 1352,
            'baseTree': contract['baseTree'],
            'effectiveTestTree': contract['testTree'] if effective else contract['baseTree']}

def previous_receipt(root, contract):
    raw = (root / 'MANIFEST.json').read_bytes()
    if sha(raw) != contract['previous']['seal'] or (root / 'SEAL.sha256').read_text().split()[0] != sha(raw):
        raise ValueError('Previous artifact seal differs')
    m = json.loads(raw)
    if len(m['files']) != 36:
        raise ValueError('Previous artifact membership differs')
    if (str(m['runID']), str(m['runAttempt']), m['testedSHA'], m['CIOnlyHead'], m['environment'], m['acceptanceStatus']) != (
            '49656820372', '1', contract['baseSHA'], contract['previous']['serviceSHA'], 'sandbox', 'FAIL'):
        raise ValueError('Previous artifact provenance differs')
    for name, value in m['files'].items():
        p = (root / name).resolve()
        p.relative_to(root.resolve())
        b = p.read_bytes()
        if sha(b) != value['sha256'] or len(b) != value['bytes']:
            raise ValueError('Previous artifact member differs: ' + name)
    return {'runID': m['runID'], 'attempt': m['runAttempt'], 'seal': sha(raw),
            'membersVerified': len(m['files']), 'rawStatus': 'FAIL',
            'reuse': contract['reuse'], 'releaseGO': False}

def execute(argv, log, cwd=None, env=None, timeout=None):
    with log.open('wb') as stream:
        try:
            return subprocess.run(argv, cwd=cwd, env=env, stdout=stream,
                                  stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            stream.write(b'\nHARNESS: original 180-second command deadline exceeded\n')
            return 124

def container(root, out, contract):
    rows = [{'number': c['number'], 'argv': c['command'], 'status': 'NOT_RUN', 'exitCode': None}
            for c in contract['commands']]
    failures = []
    dump(out / 'commands.json', rows)
    try:
        dump(out / 'container-identity-before.json', identity(root, contract, True))
        runtime = {'platform': sys.platform, 'python': platform.python_version(),
                   'sqlite': sqlite3.sqlite_version,
                   'node': subprocess.check_output(['node', '--version'], text=True).strip(),
                   'EDSLockSHA256': sha((root / 'tools/prozorro_eds_adapter/pnpm-lock.yaml').read_bytes()),
                   'pip': subprocess.check_output([sys.executable, '-m', 'pip', 'freeze'], text=True).splitlines(),
                   'imageID': os.environ['PQM_TAIL_IMAGE_ID'],
                   'CIOnlyHead': os.environ['PQM_TAIL_SERVICE_SHA'], 'cwd': str(root),
                   'uid': os.getuid()}
        with sqlite3.connect(':memory:') as con:
            runtime['sqliteSourceID'] = con.execute('select sqlite_source_id()').fetchone()[0]
        dump(out / 'runtime.json', runtime)
        for key, value in contract['runtime'].items():
            if runtime[key] != value:
                raise ValueError('Pinned runtime differs: ' + key)
        spec = importlib.util.spec_from_file_location('stock_gate_environment', root / 'validation/docker_release_gate_v329.py')
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        env = gate.isolated_test_environment()
        for row in rows:
            argv = [sys.executable if x == '{python}' else x for x in row['argv']]
            local_env = dict(env)
            if row['number'] == 46:
                local_env.update(contract['extraEnvironmentFor46'])
                local_env['PQM_V329_EVIDENCE'] = str(out)
            row.update(actualArgv=argv, cwd=str(root), environment=local_env,
                       startedAt=time.time(), marker='START', timeoutSeconds=180)
            dump(out / 'commands.json', rows)
            print('NATIVE TAIL START', row['number'], json.dumps(argv), flush=True)
            code = execute(argv, out / ('native-%s.log' % row['number']), root, local_env, 180)
            if row['number'] == 40 and code == 0:
                text = (out / 'native-40.log').read_text(encoding='utf-8', errors='replace')
                if not re.search(r'Ran 76 tests in ', text) or not re.search(r'^OK\s*$', text, re.M):
                    code = 1
            row.update(exitCode=code, status='PASS' if code == 0 else 'FAIL',
                       finishedAt=time.time(), marker='END')
            dump(out / 'commands.json', rows)
            print('NATIVE TAIL END', row['number'], code, flush=True)
            if code:
                failures.append('native-%s' % row['number'])
                break
    except BaseException:
        failures.append('container-precondition-or-execution')
        (out / 'container-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        traceback.print_exc()
    finally:
        try:
            dump(out / 'container-identity-after.json', identity(root, contract, True))
        except BaseException:
            failures.append('container-postidentity')
            (out / 'container-postidentity-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        dump(out / 'tail-summary.json', {'status': 'FAIL' if failures else 'SCOPED_PASS',
             'failures': failures, 'commands': rows, 'releaseGO': False, 'Production': 'DEFERRED'})
    return 1 if failures else 0

def host(root, out, previous, contract):
    failures = []
    provenance = {'baseSHA': contract['baseSHA'], 'baseTree': contract['baseTree'],
                  'effectiveTestTree': contract['testTree'], 'releaseGO': False,
                  'runID': os.environ.get('GITHUB_RUN_ID'), 'attempt': os.environ.get('GITHUB_RUN_ATTEMPT')}
    dump(out / 'commands.json', [{'number': c['number'], 'argv': c['command'],
         'status': 'NOT_RUN', 'exitCode': None} for c in contract['commands']])
    def git(where, *args):
        return subprocess.check_output(['git', '-C', str(where), *args], text=True).strip()
    try:
        service = HERE.parents[1]
        provenance['CIOnlyHead'] = git(service, 'rev-parse', 'HEAD')
        if provenance['CIOnlyHead'] != os.environ['GITHUB_SHA']:
            raise ValueError('Service head differs')
        if git(root, 'rev-parse', 'HEAD') != contract['baseSHA'] or git(root, 'rev-parse', 'HEAD^{tree}') != contract['baseTree']:
            raise ValueError('Product checkout differs')
        if os.environ['REQUESTED_SANDBOX_SHA'] != contract['baseSHA']:
            raise ValueError('Requested product differs')
        for name in contract['deliveryPaths']:
            raw = (service / name).read_bytes()
            if subprocess.check_output(['git', '-C', str(service), 'show', 'HEAD:' + name]) != raw:
                raise ValueError('Service delivery raw bytes differ: ' + name)
        dump(out / 'inherited-evidence.json', previous_receipt(previous, contract))
        dump(out / 'identity-before.json', identity(root, contract))
        argv = ['docker', 'build', '--tag', 'pqm-ci:tested', str(root)]
        provenance['buildArgv'] = argv
        if execute(argv, out / 'build.log'):
            raise ValueError('Stock Docker build failed')
        image = subprocess.check_output(['docker', 'image', 'inspect', 'pqm-ci:tested', '--format', '{{.Id}}'], text=True).strip()
        provenance['imageID'] = image
        (out / 'image-inspect.json').write_bytes(subprocess.check_output(['docker', 'image', 'inspect', image]))
        argv = ['docker', 'run', '--rm', '--network', 'none',
                '--mount', 'type=bind,src=%s,dst=/control,readonly' % (service / '.ci'),
                '--mount', 'type=bind,src=%s,dst=/evidence' % out]
        for name in contract['tests']:
            argv += ['--mount', 'type=bind,src=%s,dst=/app/%s,readonly' % (service / name, name)]
        argv += ['--env', 'PQM_TAIL_IMAGE_ID=' + image,
                 '--env', 'PQM_TAIL_SERVICE_SHA=' + provenance['CIOnlyHead'],
                 '--entrypoint', 'python', image, '-B', '/control/pqm-sandbox-tail/native_tail.py',
                 'container', '--root', '/app', '--out', '/evidence']
        provenance['containerArgv'] = argv
        dump(out / 'provenance.json', provenance)
        code = execute(argv, out / 'native-tail.log')
        provenance['containerExitCode'] = code
        if code:
            failures.append('native-tail')
    except BaseException:
        failures.append('host-precondition-or-execution')
        (out / 'host-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        traceback.print_exc()
    finally:
        try:
            dump(out / 'identity-after.json', identity(root, contract))
        except BaseException:
            failures.append('host-postidentity')
            (out / 'postidentity-error.log').write_text(traceback.format_exc(), encoding='utf-8')
        dump(out / 'provenance.json', provenance)
        dump(out / 'summary.json', {'status': 'FAIL' if failures else 'SCOPED_PASS', 'errors': failures,
             'releaseGO': False, 'deploymentAllowed': False, 'Production': 'DEFERRED',
             'excluded': ['Native1-39', 'SQL', 'Browser41', 'Production', 'resources', 'historical1222']})
        members = {p.relative_to(out).as_posix(): {'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size}
                   for p in sorted(out.rglob('*')) if p.is_file() and p.name not in ('MANIFEST.json', 'SEAL.sha256')}
        dump(out / 'MANIFEST.json', {'scope': 'Sandbox Native40-46 only', 'provenance': provenance, 'files': members})
        (out / 'SEAL.sha256').write_text(sha((out / 'MANIFEST.json').read_bytes()) + '  MANIFEST.json\n', encoding='ascii')
    return 1 if failures else 0

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['host', 'container'])
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--previous', type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    if (args.out / 'summary.json').exists() or (args.out / 'tail-summary.json').exists():
        raise ValueError('Do not overwrite a completed attempt')
    c = load_contract()
    if args.phase == 'container':
        return container(args.root.resolve(), args.out.resolve(), c)
    if args.previous is None:
        parser.error('--previous is required for host')
    return host(args.root.resolve(), args.out.resolve(), args.previous.resolve(), c)

if __name__ == '__main__':
    raise SystemExit(main())
