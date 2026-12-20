"""Unchanged host source/layout guards; exact versioned counts20/1472 only."""
def layout_semantic(d):
    check(d['status'] == 'PASS' and d['actualLinux'] is True and (d['uid'] == d['euid'] == d['gid'] == d['egid'] == 10001), 'ACTUAL_LAYOUT_UID_GID')
    check(d['sourceGuardExecuted'] is False and d['sourceMountsReadonly'] is True and (d['statSavedBeforeSourceGuard'] is True), 'LAYOUT_BEFORE_SOURCE_GUARD')
    parents = {r['path']: r for r in d['ancestors']}
    check({'/', '/app', '/app/docs', '/app/validation', '/gate-provenance'} <= set(parents), 'ALL_ANCESTOR_STATS')
    for row in parents.values():
        check(row['directory'] and (not row['symlink']) and row['searchable'] and (not row['writable']), 'ANCESTOR_SEARCH_READONLY')
    for name in ('/app', '/app/docs', '/app/validation'):
        row = parents[name]
        check(row['mode'] == '0o755' and row['uid'] == row['gid'] == 0, 'ACTUAL_SOURCE_DIRECTORY_METADATA')
    gate = parents['/gate-provenance']
    check(gate['mode'] == '0o555' and gate['uid'] == gate['gid'] == 0, 'ACTUAL_DIRECTORY0555_ROOT')
    manifest = d['manifest']
    before = manifest['before']
    check(before == manifest['after'] and before['regular'] and (before['nlink'] == 1) and (before['mode'] == '0o444') and (before['uid'] == before['gid'] == 0) and (not before['writable']) and (manifest['sha256'] == CONFIG['composite']['manifestSHA256']), 'ACTUAL_CANONICAL_MANIFEST')
    data = json.loads((HERE / CONFIG['composite']['manifest']).read_bytes())
    wanted = {r['path']: r for r in data['validation']['files']}
    check(len(d['files']) == d['validationFilesRead'] == 20 and {r['path'] for r in d['files']} == set(wanted), 'ACTUAL_EXACT19_READS')
    for row in d['files']:
        s = row['before']
        check(s == row['after'] and s['regular'] and (not s['symlink']) and (s['nlink'] == 1) and (s['mode'] == '0o444') and (s['uid'] == s['gid'] == 0) and s['readable'] and (not s['writable']), 'ACTUAL_VALIDATION_FILE_READONLY')
        check(row['sha256'] == wanted[row['path']]['sha256'] and row['bytes'] == wanted[row['path']]['bytes'], 'ACTUAL_VALIDATION_BYTES')
    return {'status': 'PASS', 'contract': 'IMG1-v1', 'actualLinux': True, 'uid': 10001, 'gid': 10001, 'ancestors': len(parents), 'validationFiles': 20, 'manifestSHA256': manifest['sha256'], 'sourceGuardExecuted': False}

def semantic_proof(folder, phase):
    import importlib.util

    def load(p):
        return json.loads((folder / p).read_bytes())
    if phase == 'layout':
        return layout_semantic(load('layout-precheck.json'))
    if phase in ('image-source', 'postidentity'):
        data = load('source-proof.json')
        proof = data['sourceIdentity']
        check(data['status'] == 'PASS' and data['uid'] == 10001, 'SOURCE_PROOF_UID')
        check(proof['productAS'] == '2a81abdde120149860c1809b115428922a703fe9' and proof['productTree'] == CONFIG['productTree'] and (proof['productFiles'] == 1452), 'ACTUAL_PRODUCT_SOURCE')
        check(proof['validationTree'] == CONFIG['composite']['validationTree'] and proof['validationFiles'] == 20 and (proof['effectiveTree'] == CONFIG['composite']['effectiveTree']) and (proof['effectiveFiles'] == 1472) and (proof['manifestSha256'] == CONFIG['composite']['manifestSHA256']) and (proof['sourceInventoryComplete'] is True), 'ACTUAL_COMPOSITE_SOURCE')
        check(len(data['validationModes']) == 20, 'ACTUAL_19_FILE_MODES')
        return data
    accounting = HERE / 'package/candidate/validation/v330_gate_accounting_v3.py'
    spec = importlib.util.spec_from_file_location('accepted_exact_accounting', accounting)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if phase == 'r1':
        _, contract = manifest_data()
        data = load('lnx3-r1/results.json')
        proof = module.actual(data, contract['separateR1Tests']['ids'], 0)
        check(all((x['status'] == 'PASS' for x in data['outcomes'])) and data['testsRun'] == 10, 'R1_TEN_PASS_NO_SKIP')
        probes = load('lnx3-r1/destination-probes.json')
        check(probes['actualOS'].startswith('linux') and probes['actualLinuxConfirmation'] is True and probes['probes'], 'R1_ACTUAL_LINUX_PROBES')
        for p in probes['probes']:
            check(p['status'] == 'PASS', 'R1_PROBE_STATUS')
            if 'sourceBefore' in p:
                check(p['sourceBefore'] == p['sourceAfter'] and p['controlBefore'] == p['controlAfter'], 'R1_SOURCE_SENTINEL_METADATA')
        return {'status': 'PASS', 'actualMethods': 10, 'proof': proof, 'destinationProbes': len(probes['probes']), 'foreignOwnerNegative': 'MODEL; actual POSIX ownership checks/stat remain in phase B'}
    if phase == 'restart':
        d = load('restart.json')
        check(d['status'] == 'PASS' and d['actualProcesses'] == 2 and (d['sameOwnedDatabase'] is True) and (d['tasksUnchanged'] is True) and (d['noticeBefore'] == d['noticeAfter']) and d['noticeBefore']['required'], 'ACTUAL_NESTED_RESTART')
        return d
    d = load('preflight/PREFLIGHT.json')
    check(d['status'] == 'PASS' and d['actualLinux'] is True and (d['linuxConfirmation'] == 'PASS') and (d['standardGateJobsExecuted'] == 0), 'ACTUAL_LNX_PREFLIGHT')
    cases = ['private-copy-stat', 'runtime', 'messages', 'taxonomy', 'taxonomy-http', 'primary-error-and-cleanup', 'browser-startup']
    check([x['name'] for x in d['cases']] == cases and all((x['status'] == 'PASS' for x in d['cases'])), 'FULL_PREFLIGHT_CASE_SET')
    source = d['sourceIdentity']
    check(source['effectiveTree'] == CONFIG['composite']['effectiveTree'] and source['manifestSha256'] == CONFIG['composite']['manifestSHA256'] and (source['effectiveFiles'] == 1472), 'PREFLIGHT_SOURCE_IDENTITY')
    statproof = load('preflight/copy-stat.json')
    check(statproof['actualLinux'] is True and statproof['sourceBefore'] == statproof['sourceAfter'] and (statproof['sourceUntouched'] is True) and (statproof['privateOverlay'] == 'PASS'), 'ACTUAL_COPY_STAT')
    check(statproof['sourceBefore']['mode'] == '0o444' and statproof['destinationFirst']['uid'] == statproof['destinationDuplicate']['uid'] == 10001 and int(statproof['destinationDuplicate']['mode'], 8) & 128, 'PRIVATE_COPY_UID_MODE')
    runtime = load('preflight/runtime/runtime.json')
    check(runtime['status'] == 'PASS' and runtime['actualLinux'] and (len(runtime['originalGuardNegatives']) == 5) and (runtime['serverStartup'] == 'actual loopback HTTP200'), 'STARTUP_PATH_GUARDS')
    check(runtime['PROTOCOLS'] == runtime['DATA'] + '/protocols' and runtime['CACHE'] == runtime['DATA'] + '/cache' and (runtime['DB'] == runtime['DATA'] + '/pqm_sandbox.sqlite3'), 'ACTUAL_RUNTIME_PATH_BINDING')
    catalog = json.loads((HERE / 'package/candidate/validation/v330_gate_history_ids.json').read_bytes())['run_v329_messages_history_v2.py']
    history = load('preflight/messages/result.json')
    module.actual(load('preflight/messages/child-results.json'), catalog['ids'])
    check(history['status'] == 'PASS' and history['ids'] == catalog['ids'] and (history['testsRun'] == 21) and (history['actualChildReport'] == '/evidence/preflight/messages/child-results.json'), 'MESSAGES21_CHILD_BINDING')
    hydrate = load('preflight/messages/hydrate-113.json')
    fixture_path = 'validation/fixtures/v329_messages_execution_closure_v2.json'
    fixture = folder.parents[2] / 'source' / fixture_path
    expected = next((r for r in json.loads((HERE / 'package/CANDIDATE-TREE.json').read_bytes())['entries'] if r['path'] == fixture_path))
    fixture_bytes = fixture.read_bytes()
    check(not fixture.is_symlink() and blob(fixture_bytes) == expected['oid'], 'MESSAGES_FIXTURE_EXACT_SOURCE_BLOB')
    original = json.loads(fixture_bytes)['entries']
    check(hydrate['status'] == 'PASS' and hydrate['sourceCount'] == 113 and (hydrate['entries'] == {n: e['oid'] for n, e in original.items()}), 'MESSAGES113_HYDRATION')
    ids = json.loads((HERE / 'package/candidate/validation/v330_gate_current_ids_v3.json').read_bytes())['test_v330_taxonomy']['ids']
    module.actual(load('preflight/taxonomy.json'), ids)
    module.actual(load('preflight/taxonomy-http.json'), ['test_supplier_manual_classification.ManualClassificationHttpTests.test_admin_post_saves_manual_classification_through_real_http_route'])
    sites = load('preflight/taxonomy.json.temp-sites.json') + load('preflight/taxonomy-http.json.temp-sites.json')
    check(len({s['line'] for s in sites}) == 2, 'BOTH_TAXONOMY_TEMP_SITES')
    processes = load('preflight/cleanup/process-probes.json')
    check(processes['status'] == 'PASS' and processes['realOwnedProcesses'] is True and (len(processes['probes']) == 4), 'BROWSER_ERROR_CLEANUP')
    check([x['result'] for x in processes['probes']] == ['PASS', 'ERROR', 'ERROR', 'ERROR'], 'PRIMARY_ERRORS_NOT_PASS')
    browser = load('preflight/browser-startup/browser-startup.json')
    check(browser.get('status') == 'PASS' and browser.get('actualBrowserStartup') is True and (browser.get('actualLinux') is True) and ((folder / 'preflight/browser-startup/startup.png').stat().st_size > 0), 'ACTUAL_CHROMIUM_STARTUP')
    from ci_current import browser_proof
    browser_proof(folder)
    from ci_current import home_proof
    home_proof(folder, globals())
    return {'status': 'PASS', 'cases': cases, 'messages': 21, 'hydrate': 113, 'taxonomy': 12, 'http': 1, 'originalGuardNegatives': 5, 'actualBrowserStartup': True}
