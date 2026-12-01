"""Routing acceptance: native filesystem/subprocess, no live config or data."""
import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

import bridge
from routing import CONTRACT, ENTRYPOINTS, MODULES, SUPERSEDED

SOURCE=Path(os.environ['PQM_V311_SOURCE_ROOT']).resolve()

class BridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=bridge.isolated_temporary(SOURCE,prefix='pqm-v311-route-tests-')
        cls.base=cls.temp.__enter__()
        cls.addClassCleanup(cls.temp.__exit__,None,None,None)
        child_temp=cls.base/'bridge-temp';child_temp.mkdir()
        # Nested bridge invocations need a distinct sibling temp root: the
        # bridge intentionally rejects a temp root that contains its source.
        os.environ['PQM_V311_TEMP_ROOT']=str(child_temp)
        cls.current=cls.base/'current';cls.current.mkdir()
        bridge.stage(SOURCE,cls.current)
        cls.historical=cls.base/'historical';cls.historical.mkdir()
        bridge.stage(SOURCE,cls.historical,baseline=True)

    @contextmanager
    def mutation(self,name):
        file=self.current/name;raw=file.read_bytes()
        try:
            file.write_bytes(raw+b'\n# negative mutation\n')
            yield file
        finally:file.write_bytes(raw)

    def cli(self,entry='local',cwd=None,extra=()):
        env=bridge.child_environment(self.current,self.base,self.base/'evidence')
        env['PATH']=str(self.base/'no-programs')
        return subprocess.run([sys.executable,'-B',str(self.current/'validation/v31_1/bridge.py'),
            '--entrypoint',entry,'--phase','check','--root',str(self.current),*extra],
            cwd=cwd or self.base,env=env,capture_output=True,text=True)

    def test_all_entrypoint_contracts_without_git(self):
        self.assertFalse((self.current/'.git').exists())
        for entry in ENTRYPOINTS:
            with self.subTest(entry=entry):
                result=self.cli(entry);self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_nested_document_history_route_hydrates_all_pinned_unchanged_inputs_at_execution(self):
        import importlib
        history = importlib.import_module('validation.document_release_history_v2')
        staged=self.base/'sparse-gitless-history-source';staged.mkdir()
        rels = (
            'artifacts/nazk_authority_request_samples/Запит_до_НАЗК_ФОП_Салій_зразок.docx',
            'artifacts/nazk_authority_request_samples/Запит_до_НАЗК_юридична_особа_синтетичний_зразок.docx',
            'artifacts/rendered/Запит_до_НАЗК_ФОП_Салій_зразок.pdf',
        )
        from validation.sandbox_integrity_routes import digest
        repair = json.loads((SOURCE/'validation/sandbox_functionality_repair_v1.json').read_text(encoding='utf-8'))
        expected = {name: repair['unchanged_files'][name] for name in rels}
        for name in rels:
            self.assertEqual(digest((SOURCE/name).read_bytes(), name), expected[name])
            self.assertFalse((staged/name).exists(), 'filtered staging must omit unchanged binary inputs')
        docx=rels[0]
        pinned=subprocess.run(['git','-C',str(SOURCE),'show',
            '525cfd4153cdf38c7ff3b3172b6b5cea62700870:'+docx],capture_output=True,check=False)
        self.assertEqual(pinned.returncode,0,pinned.stderr.decode('utf-8','replace'))
        self.assertEqual(hashlib.sha256(pinned.stdout).hexdigest(),
            '3933a251a7ad3384292fbd645845b7dd4f8fc48db316cf130f6deceffb9f7247')
        module_path='validation/local_release_20260911/test_sandbox_functionality_integrity.py'
        copied_module=staged/module_path;copied_module.parent.mkdir(parents=True,exist_ok=True)
        copied_module.write_bytes((SOURCE/module_path).read_bytes())
        module=SimpleNamespace(ROOT=SOURCE,__file__=str(copied_module))
        module_name='validation.local_release_20260911.test_sandbox_functionality_integrity'
        old_module=sys.modules.get(module_name)
        sys.modules[module_name]=module
        class PinnedInputs(unittest.TestCase):
            def runTest(inner):
                for name in rels:
                    target=sparse/name
                    inner.assertTrue(target.is_file(),name)
                    inner.assertEqual(digest(target.read_bytes(),name),expected[name],name)
        PinnedInputs.__module__=module_name
        suite=unittest.TestSuite([PinnedInputs()])
        try:
            with patch.dict(os.environ,{'PQM_V311_TRUSTED_SOURCE_ROOT':str(SOURCE)}):
                history.route_integrity_suite(suite,SOURCE,module_root=staged)
                sparse=Path(module.ROOT)
                result=unittest.TestResult();suite.run(result)
                self.assertTrue(result.wasSuccessful(),str(result.errors+result.failures))
                # Every unchanged file in the historical repair manifest is
                # required by the final view, not just the original DOCX case.
                for name,sha in repair['unchanged_files'].items():
                    self.assertEqual(digest((sparse/name).read_bytes(),name),sha,name)
        finally:
            if old_module is None:sys.modules.pop(module_name,None)
            else:sys.modules[module_name]=old_module

    def test_actual_stock_entrypoint_preflights(self):
        for script in ('validation/run_local_release.py','validation/docker_release_gate_csv_ui_v3.py','validation/docker_release_gate.py'):
            result=subprocess.run([sys.executable,'-B',str(self.current/script),'--v31-1-preflight'],
                cwd=self.base,env=bridge.child_environment(self.current,self.base,self.base/'evidence'),capture_output=True,text=True)
            self.assertEqual(result.returncode,0,script+'\n'+result.stdout+result.stderr)

    def test_file_database_cannot_receive_minimal_fixture_adapter(self):
        import sqlite3
        path=self.base/'unsupported.sqlite3'
        con=sqlite3.connect(path);con.execute('CREATE TABLE probe(value TEXT)');con.commit();con.close()
        before=bridge.sha(path.read_bytes())
        tree=ast.parse((self.current/'validation/v31_1/history_run.py').read_text(encoding='utf-8'))
        function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='adapted')
        original=unittest.mock.Mock(side_effect=AssertionError('Runtime fallback forbidden'))
        namespace={'original':original};exec(compile(ast.Module(body=[function],type_ignores=[]),'actual-fixture-adapter','exec'),namespace)
        con=sqlite3.connect(path)
        try:
            with self.assertRaisesRegex(RuntimeError,'restricted to explicit in-memory'):namespace['adapted'](con)
            self.assertFalse(con.execute('SELECT name FROM temp.sqlite_master').fetchall())
        finally:con.close()
        original.assert_not_called();self.assertEqual(bridge.sha(path.read_bytes()),before)

    def test_current_suite_executes_from_package_without_git_or_git_executable(self):
        env=bridge.child_environment(self.current,self.base,self.base/'nogit-evidence')
        env['PATH']=str(self.base/'no-programs')
        result=subprocess.run([sys.executable,'-B',str(self.current/'validation/v31_1/bridge.py'),
            '--entrypoint','local','--phase','unit','--root',str(self.current),'--evidence',str(self.base/'nogit-evidence')],
            cwd=self.base,env=env,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('Ran 45 tests',result.stdout+result.stderr)

    def test_uninitialized_and_initialized_cwd_without_git_executable(self):
        for initialized in (False,True):
            folder=self.base/('initialized' if initialized else 'empty');folder.mkdir()
            if initialized:
                git=folder/'.git';(git/'objects').mkdir(parents=True);(git/'refs/heads').mkdir(parents=True)
                (git/'HEAD').write_text('ref: refs/heads/synthetic\n')
                (git/'config').write_text('[core]\nrepositoryformatversion = 0\nbare = false\n')
            result=self.cli(cwd=folder);self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_unknown_contract_and_entrypoint_and_phase_fail(self):
        self.assertNotEqual(self.cli(extra=('--contract','unknown')).returncode,0)
        with self.assertRaisesRegex(RuntimeError,'Unknown Gate'):bridge.preflight(self.current,'unknown')
        with self.assertRaisesRegex(RuntimeError,'Unknown V31.1 phase'):bridge.phase(self.current,'unknown')

    def test_every_runtime_mutation_is_rejected(self):
        manifest=json.loads((self.current/'validation/v31_1/contract.json').read_text())
        for name in manifest['runtime_lf_sha256']:
            with self.subTest(file=name),self.mutation(name):
                with self.assertRaisesRegex(RuntimeError,'runtime SHA mismatch'):bridge.preflight(self.current)

    def test_each_new_runtime_module_is_required(self):
        for name in ('edr_monitoring_projection.py','edr_sync_comparison.py','edr_sync_identity.py'):
            file=self.current/name;hidden=file.with_suffix('.absent');file.rename(hidden)
            try:
                with self.assertRaisesRegex(RuntimeError,'Missing or unsafe'):bridge.preflight(self.current)
            finally:hidden.rename(file)

    def test_unknown_stock_local_selection_is_not_a_successful_empty_suite(self):
        result=subprocess.run([sys.executable,'-B',str(self.current/'validation/run_local_release.py'),'--unknown'],
            cwd=self.base,env=bridge.child_environment(self.current,self.base,self.base/'evidence'),capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('Unknown Release Gate test selection',result.stderr)

    def test_missing_bridge_cannot_select_legacy_local_gate(self):
        file=self.current/'validation/v31_1/bridge.py';hidden=file.with_suffix('.absent');file.rename(hidden)
        try:
            result=subprocess.run([sys.executable,'-B',str(self.current/'validation/run_local_release.py'),'--v31-1-preflight'],
                cwd=self.base,env=bridge.child_environment(self.current,self.base,self.base/'evidence'),capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
        finally:hidden.rename(file)

    def test_missing_snapshot_blocks(self):
        file=self.current/bridge.ARCHIVE;hidden=file.with_suffix('.absent');file.rename(hidden)
        try:
            with self.assertRaisesRegex(RuntimeError,'Missing or unsafe'):bridge.preflight(self.current)
        finally:hidden.rename(file)

    def test_corrupted_snapshot_blocks(self):
        with self.mutation(bridge.ARCHIVE):
            with self.assertRaisesRegex(RuntimeError,'snapshot archive SHA mismatch'):bridge.preflight(self.current)

    def test_external_historical_archive_mutation_and_absence_block(self):
        with zipfile.ZipFile(self.current/bridge.ARCHIVE) as z:index=json.loads(z.read('V31_SNAPSHOT_INDEX.json'))
        name=min(index['external'],key=lambda n:(self.current/n).stat().st_size)
        with self.mutation(name):
            with self.assertRaisesRegex(RuntimeError,'snapshot member SHA mismatch'):bridge.preflight(self.current)
        file=self.current/name;hidden=file.with_suffix('.absent');file.rename(hidden)
        try:
            with self.assertRaisesRegex(RuntimeError,'Missing or unsafe'):bridge.preflight(self.current)
        finally:hidden.rename(file)

    def test_wrong_snapshot_identity_blocks_even_with_test_trust_anchor(self):
        path=self.current/'wrong.zip'
        with zipfile.ZipFile(path,'w') as z:
            z.comment=b'wrong';z.writestr('V31_SNAPSHOT_INDEX.json',json.dumps({'commit':'wrong','tree':'wrong','files':{}}))
        with patch.object(bridge,'ARCHIVE','wrong.zip'),patch.object(bridge.pins,'ARCHIVE_SHA256',bridge.sha(path.read_bytes())):
            with self.assertRaisesRegex(RuntimeError,'Wrong V31 snapshot identity'):bridge.validate_snapshot(self.current)
        path.unlink()

    def test_archive_traversal_and_duplicate_members_block(self):
        for names in (('../outside',),('same','same')):
            path=self.current/'wrong.zip'
            with zipfile.ZipFile(path,'w') as z:
                for name in names:z.writestr(name,b'x')
            with patch.object(bridge,'ARCHIVE','wrong.zip'),patch.object(bridge.pins,'ARCHIVE_SHA256',bridge.sha(path.read_bytes())):
                with self.assertRaises(RuntimeError):bridge.validate_snapshot(self.current)
            path.unlink()

    def test_current_mutation_fails_while_historical_integrity_passes(self):
        with self.mutation('edr_sync_v2.py'):
            result=subprocess.run([sys.executable,'-B','-m','unittest',
                'test_google_writer_integrated_candidate_integrity_v31'],cwd=self.historical,
                env=bridge.child_environment(self.current,self.base,self.base/'evidence'),capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertNotEqual(self.cli().returncode,0)

    def test_inventory_and_test_mutations_fail(self):
        for name in (bridge.INVENTORY,'validation/v31_1/test_current.py','validation/v31_1/history_run.py'):
            with self.subTest(file=name),self.mutation(name):
                with self.assertRaisesRegex(RuntimeError,'SHA mismatch'):bridge.preflight(self.current)

    def test_background_thread_error_is_a_gate_failure(self):
        file=self.base/'thread_failure.py'
        file.write_text("import threading\ndef crash():raise RuntimeError('synthetic thread failure')\nt=threading.Thread(target=crash);t.start();t.join()\n",encoding='utf-8')
        result=subprocess.run(bridge.monitored_command(file),cwd=self.current,
            env=bridge.child_environment(self.current,self.base,self.base/'evidence'),capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('uncaught exception in background thread',result.stdout+result.stderr)

    def test_test_error_propagates(self):
        with patch.object(bridge.subprocess,'run',return_value=subprocess.CompletedProcess([],1)):
            with self.assertRaisesRegex(RuntimeError,'test phase failed'):bridge.run_script(self.current,'validation/v31_1/test_current.py')

    def test_recursive_targets_and_temporary_base_inside_source_rejected(self):
        for destination in (self.current,self.current/'tmp',self.current.parent):
            with self.assertRaises(ValueError):bridge.validate_paths(self.current,destination)
        nested=self.current/'tmp';nested.mkdir(exist_ok=True)
        with patch.dict(os.environ,{'PQM_V311_TEMP_ROOT':str(nested)}):
            with self.assertRaisesRegex(RuntimeError,'outside and disjoint'):bridge.preflight(self.current)

    def test_stage_never_copies_evidence_or_old_temp_trees(self):
        for name in ('evidence','tmp-old','pqm-old-temp'):
            folder=self.current/name;folder.mkdir(exist_ok=True);(folder/'must-not-copy').write_text('sentinel')
        target=self.base/'filtered';target.mkdir()
        bridge.stage(self.current,target)
        for name in ('evidence','tmp-old','pqm-old-temp','.git'):
            self.assertFalse((target/name).exists(),name)

    def test_mandatory_stage_omits_archives_but_keeps_candidate_integrity_fail_closed(self):
        target=self.base/'mandatory-stage';target.mkdir()
        bridge.stage(SOURCE,target,mandatory=True)
        self.assertFalse(list(target.rglob('*.zip')))
        self.assertTrue((target/'validation/local_release_20260911/test_edr_sync_v2.py').is_file())
        self.assertTrue((SOURCE/'validation/v31_1/baseline_v31.zip').is_file())
        candidate_test=target/'validation/local_release_20260911/test_edr_sync_v2.py'
        candidate_test.unlink()
        with self.assertRaises((FileNotFoundError,RuntimeError)):
            bridge.validate_addendum(target,allow_omitted_candidate_archives=True)

    def test_stock_package_staging_uses_explicit_files(self):
        import importlib.util
        sys.path.insert(0,str(self.current))
        try:
            spec=importlib.util.spec_from_file_location('v311_test_package',self.current/'validation/release_test_package.py')
            package=importlib.util.module_from_spec(spec);spec.loader.exec_module(package)
            manifest=package.load_package_manifest(self.current)
            target=self.base/'stock-staging';target.mkdir()
            package.stage_dynamic_package_files(self.current,target,self.current,manifest)
            self.assertTrue((target/'edr_sync_identity.py').is_file())
            self.assertTrue((target/'validation/v31_1/baseline_v31.zip').is_file())
            for name in ('evidence','tmp-old','pqm-old-temp','.git'):self.assertFalse((target/name).exists())
            with self.assertRaises(ValueError):package.stage_dynamic_package_files(self.current,self.current/'nested',self.current,manifest)
        finally:sys.path.pop(0)

    def test_routing_keeps_unrelated_tests_and_executes_checked_bridge_once(self):
        events=[]
        class A(unittest.TestCase):
            def runTest(self):raise AssertionError('Must run through current fixture bridge')
        A.__module__=MODULES[0]
        class B(unittest.TestCase):
            def runTest(self):events.append('unrelated')
        B.__module__='unrelated_current_suite'
        with patch.object(bridge,'phase') as call:
            suite=bridge.route_suite(unittest.TestSuite([A(),A(),B()]),self.current)
            self.assertEqual(suite.countTestCases(),2)
            result=unittest.TestResult();suite.run(result)
            self.assertTrue(result.wasSuccessful());self.assertEqual(events,['unrelated'])
            call.assert_called_once_with(self.current,'python','local')
        with self.assertRaisesRegex(RuntimeError,'Missing version-routed'):
            bridge.route_suite(unittest.TestSuite([B()]),self.current,required=True)
        with patch.object(bridge,'phase',side_effect=RuntimeError('negative routed failure')):
            result=unittest.TestResult();bridge.route_suite(unittest.TestSuite([A()]),self.current).run(result)
            self.assertFalse(result.wasSuccessful());self.assertEqual(len(result.errors),1)

    def test_external_temporary_tree_is_removed(self):
        with bridge.temporary(self.current) as folder:
            path=folder;self.assertNotIn(self.current,folder.parents);(folder/'own').write_text('synthetic')
        self.assertFalse(path.exists())

    def test_isolated_temporary_is_unique_in_parallel_and_cleans_on_exception(self):
        barrier=threading.Barrier(2)
        def allocate(_):
            with bridge.isolated_temporary(self.current,prefix='pqm-v311-parallel-') as folder:
                (folder/'marker').write_text('owned')
                barrier.wait(timeout=10)
                return folder
        with ThreadPoolExecutor(max_workers=2) as pool:
            paths=list(pool.map(allocate,range(2)))
        self.assertEqual(len(set(paths)),2)
        for path in paths:self.assertFalse(path.exists())

        removed=None
        with self.assertRaisesRegex(RuntimeError,'synthetic context failure'):
            with bridge.isolated_temporary(self.current,prefix='pqm-v311-exception-') as folder:
                removed=folder
                raise RuntimeError('synthetic context failure')
        self.assertIsNotNone(removed)
        self.assertFalse(removed.exists())

    def test_configured_protected_temporary_root_is_used_and_scoped(self):
        safe=self.base/'protected-temp';safe.mkdir(exist_ok=True)
        with patch.dict(os.environ,{'PQM_V311_TEMP_ROOT':str(safe)}):
            with bridge.temporary(self.current) as folder:
                self.assertEqual(folder.parent,safe.resolve())
                self.assertNotIn(self.current,folder.parents)

    def test_child_environment_preserves_windows_and_linux_temp_overrides(self):
        custom={'TEMP':str(self.base/'win-temp'),'TMP':str(self.base/'win-tmp'),
                'TMPDIR':str(self.base/'linux-tmp')}
        with patch.dict(os.environ,custom):
            env=bridge.child_environment(self.current,self.base,self.base/'temp-env-evidence')
        for name,value in custom.items():
            self.assertEqual(env[name],value)

    def test_child_environment_uses_utf8_for_pinned_historical_fixtures(self):
        env=bridge.child_environment(self.current,self.base,self.base/'utf8-evidence')
        self.assertEqual(env.get('PYTHONUTF8'),'1')

    def test_child_environment_preserves_playwright_executable_override(self):
        executable=str(self.base/'chromium'/'chrome')
        with patch.dict(os.environ,{'PQM_CHROMIUM_EXECUTABLE':executable}):
            env=bridge.child_environment(self.current,self.base,self.base/'browser-evidence')
        self.assertEqual(env.get('PQM_CHROMIUM_EXECUTABLE'),executable)

    def test_insufficient_disk_blocks(self):
        with patch.object(bridge.shutil,'disk_usage',return_value=type('Usage',(),{'free':1})()):
            with self.assertRaisesRegex(RuntimeError,'Insufficient'):bridge.preflight(self.current)

    def test_current_workflow_and_delegates_enforce_shared_bridge(self):
        workflow=(self.current/'.github/workflows/release-checks.yml').read_text(encoding='utf-8')
        commands=[line.strip() for line in workflow.splitlines() if 'validation/v31_1/bridge.py' in line and not line.lstrip().startswith('#')]
        self.assertEqual(len(commands),1)
        self.assertTrue(any('--entrypoint github --phase browser' in c for c in commands))
        self.assertGreater(workflow.index('--phase browser'),workflow.index('Install Playwright and Chromium'))
        self.assertIn('validation/run_local_release.py --mandatory',workflow)
        self.assertNotIn('run_integrated_writer_ui_v',workflow)
        self.assertNotIn('document_release_history_v2.py',workflow)
        self.assertNotIn('SNAPSHOT_ARCHIVE',workflow)
        mandatory_start=workflow.index('Core current-candidate browser regressions')
        mandatory_end=workflow.index('Build release image',mandatory_start)
        mandatory_browser=workflow[mandatory_start:mandatory_end]
        self.assertLess(
            mandatory_browser.index('cp "$PQM_DOCUMENT_EVIDENCE/sandbox-index.html" "$RUNNER_TEMP/pqm-mvs-status-evidence/sandbox-index.html"'),
            mandatory_browser.index('node validation/mvs_parameter_statuses_browser.cjs'),
        )
        predeploy=(self.current/'validation/docker_release_gate.py').read_text(encoding='utf-8')
        self.assertIn("run_predeploy_preflight(root, env)",predeploy)
        self.assertIn("'--v312-preflight'",predeploy)
        self.assertNotIn("v311.preflight(root,'predeploy')",predeploy)
        self.assertIn("--v312-predeploy-child",predeploy)
        container=(self.current/'validation/docker_release_gate_csv_ui_v3.py').read_text(encoding='utf-8')
        self.assertIn("v311.preflight(root,'container')",container)
        self.assertNotIn('SNAPSHOT_ARCHIVE',container)
        historical=(self.current/'.github/workflows/historical-audit.yml').read_text(encoding='utf-8')
        history_step=historical.split('      - name: Run Apps Script legacy reconciliation evidence regressions',1)[1].split('      - name:',1)[0]
        self.assertIn('PQM_V311_TRUSTED_SOURCE_ROOT: ${{ github.workspace }}',history_step)
        for candidate in (workflow,historical):
            record_step=candidate.split('      - name: Record tested',1)[1].split('      - name:',1)[0]
            build_step=candidate.split('      - name: Build release image',1)[1].split('      - name:',1)[0]
            self.assertIn('mkdir -p ci-evidence',record_step)
            self.assertLess(record_step.index('mkdir -p ci-evidence'),candidate.index('tee ci-evidence/build.log'))
            self.assertIn('docker build --tag pqm-ci:tested .',build_step)
        source=(self.current/'validation/run_local_release.py').read_text(encoding='utf-8')
        self.assertIn('v311.route_suite(suite,ROOT',source)
        self.assertIn("phase_name='mandatory' if mandatory_run else 'python'",source)
        self.assertIn("sys.argv[1:]==['--mandatory']",source)
        self.assertIn('refusing source-tree generation in V31.1',source)

    def test_legacy_delegate_isolated_and_unknown_token_fails(self):
        result=subprocess.run([sys.executable,'-B',str(self.current/'validation/document_release_history_v2.py'),
            '-v','validation.local_release_20260911.test_release_test_package'],cwd=self.base,
            env=bridge.child_environment(self.current,self.base,self.base/'legacy-evidence'),capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('Ran 7 tests',result.stdout+result.stderr)
        with patch.dict(os.environ,{'PQM_V311_INNER_LEGACY':'wrong'}):
            with self.assertRaisesRegex(RuntimeError,'Invalid legacy staging ownership'):
                bridge.legacy_entry(self.current,'validation/document_release_history_v2.py',['-v','test_missing'])
        with self.assertRaisesRegex(RuntimeError,'No legacy test selection'):
            bridge.legacy_entry(self.current,'validation/csv_ui_gate_history.py',[])

    def test_workflow_exports_v29_archive_to_the_host_delegate_and_next_steps(self):
        workflow=(self.current/'.github/workflows/historical-audit.yml').read_text(encoding='utf-8')
        archive_builder=workflow.index('validation/run_integrated_writer_ui_v29_history.py')
        archive_presence_check=workflow.index('test -s "$V29_SNAPSHOT_ARCHIVE"')
        archive_export=workflow.index('export PQM_INTEGRATED_V29_SNAPSHOT_ARCHIVE=')
        sha_export=workflow.index('export PQM_INTEGRATED_V29_SNAPSHOT_ARCHIVE_SHA256=')
        python_bridge=workflow.index('validation/v31_1/bridge.py --entrypoint github --phase python')
        history_delegate=workflow.index('validation/document_release_history_v2.py -v')
        self.assertLess(archive_builder,archive_presence_check)
        self.assertLess(archive_presence_check,archive_export)
        self.assertLess(archive_export,sha_export)
        self.assertLess(sha_export,python_bridge)
        self.assertLess(python_bridge,history_delegate)
        self.assertIn('echo "PQM_INTEGRATED_V29_SNAPSHOT_ARCHIVE_SHA256=$PQM_INTEGRATED_V29_SNAPSHOT_ARCHIVE_SHA256" >> "$GITHUB_ENV"',workflow)

    def test_v29_snapshot_archive_survives_the_gitless_legacy_delegate(self):
        archive_key='PQM_INTEGRATED_V29_SNAPSHOT_ARCHIVE'
        digest_key=archive_key+'_SHA256'
        archive_path=os.environ.get(archive_key)
        expected_sha=os.environ.get(digest_key)
        self.assertEqual(bool(archive_path),bool(expected_sha),'V29 archive path and SHA must be supplied together')

        if archive_path:
            archive=Path(archive_path).resolve()
            self.assertTrue(archive.is_file(),f'V29 snapshot archive is unavailable: {archive}')
            actual_sha=hashlib.sha256(archive.read_bytes()).hexdigest()
            self.assertEqual(actual_sha,expected_sha,'V29 archive environment SHA does not match its bytes')
        else:
            source_git=subprocess.run(['git','-C',str(SOURCE),'rev-parse','--show-toplevel'],
                check=False,capture_output=True,text=True)
            if source_git.returncode:
                self.skipTest('No archive was supplied and this source root is not a Git checkout')
            archive=self.base/'pqm-integrated-v29-history-test.zip'
            self.assertFalse(archive.exists(),'workflow archive must be absent before its builder runs')
            build_env=bridge.child_environment(SOURCE,self.base,self.base/'v29-archive-evidence')
            for key in (archive_key,digest_key,archive_key+'_OUT'):
                build_env.pop(key,None)
            build_env[archive_key+'_OUT']=str(archive)
            built=subprocess.run([sys.executable,'-B',str(SOURCE/'validation/run_integrated_writer_ui_v29_history.py')],
                cwd=SOURCE,env=build_env,capture_output=True,text=True,timeout=300)
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            self.assertTrue(archive.is_file(),built.stdout+built.stderr)
            expected_sha=hashlib.sha256(archive.read_bytes()).hexdigest()

        command=[sys.executable,'-B',str(self.current/'validation/document_release_history_v2.py'),
            '-v','test_google_writer_integrated_candidate_integrity_v29']
        base_env=bridge.child_environment(self.current,self.base,self.base/'v29-delegate-evidence')
        base_env[archive_key]=str(archive)
        base_env[digest_key]=expected_sha

        passed=subprocess.run(command,cwd=self.base,env=base_env,capture_output=True,text=True,timeout=300)
        self.assertEqual(passed.returncode,0,passed.stdout+passed.stderr)
        self.assertIn('test_original_v29_contract_runs_from_its_pinned_commit',passed.stdout+passed.stderr)
        self.assertIn('Ran 2 tests',passed.stdout+passed.stderr)

        missing_archive_env=dict(base_env)
        missing_archive_env.pop(archive_key,None)
        missing_archive_env.pop(digest_key,None)
        missing=subprocess.run(command,cwd=self.base,env=missing_archive_env,capture_output=True,text=True,timeout=300)
        self.assertNotEqual(missing.returncode,0,missing.stdout+missing.stderr)
        self.assertIn('Could not read immutable snapshot file',missing.stdout+missing.stderr)
        self.assertIn('not a git repository',missing.stdout+missing.stderr)

        missing_sha_env=dict(base_env)
        missing_sha_env.pop(digest_key,None)
        missing_sha=subprocess.run(command,cwd=self.base,env=missing_sha_env,capture_output=True,text=True,timeout=300)
        self.assertNotEqual(missing_sha.returncode,0,missing_sha.stdout+missing_sha.stderr)
        self.assertIn('Expected immutable snapshot archive SHA-256 is missing or malformed',missing_sha.stdout+missing_sha.stderr)

        wrong_sha_env=dict(base_env)
        wrong_sha_env[digest_key]='0'*64 if expected_sha!='0'*64 else '1'*64
        wrong_sha=subprocess.run(command,cwd=self.base,env=wrong_sha_env,capture_output=True,text=True,timeout=300)
        self.assertNotEqual(wrong_sha.returncode,0,wrong_sha.stdout+wrong_sha.stderr)
        self.assertIn('Immutable snapshot archive SHA-256 mismatch',wrong_sha.stdout+wrong_sha.stderr)

        checkout=subprocess.run(['git','-C',str(SOURCE),'rev-parse','--show-toplevel'],
            check=False,capture_output=True,text=True)
        if checkout.returncode:
            self.skipTest('True-checkout Git fallback is unavailable in this gitless image')
        fallback_env=bridge.child_environment(SOURCE,self.base,self.base/'v29-git-fallback-evidence')
        for key in (archive_key,digest_key,archive_key+'_OUT'):
            fallback_env.pop(key,None)
        fallback=subprocess.run([sys.executable,'-B',str(SOURCE/'validation/run_integrated_writer_ui_v29_history.py')],
            cwd=SOURCE,env=fallback_env,capture_output=True,text=True,timeout=300)
        self.assertEqual(fallback.returncode,0,fallback.stdout+fallback.stderr)
        self.assertIn('Ran 2 tests',fallback.stdout+fallback.stderr)

    def test_legacy_delegate_temp_is_unique_for_parallel_runs_and_cleaned(self):
        barrier=threading.Barrier(2)
        observations=[]
        def run(command,*,cwd,env,check):
            delegated=Path(env['PQM_V311_TEMP_ROOT'])
            observations.append((delegated,Path(cwd),delegated.is_dir()))
            barrier.wait(timeout=10)
            return SimpleNamespace(returncode=0)

        with patch.object(bridge,'preflight'), patch.object(bridge,'stage'), \
             patch.object(bridge,'child_environment',return_value={}), \
             patch.object(bridge,'subprocess',SimpleNamespace(run=run)):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:bridge.legacy_entry(
                    self.current,'validation/document_release_history_v2.py',['-v','test_synthetic']),range(2)))

        self.assertEqual(results,[0,0])
        self.assertEqual(len(observations),2)
        paths=[item[0] for item in observations]
        self.assertEqual(len(set(paths)),2)
        for delegated,cwd,existed_during_run in observations:
            self.assertTrue(existed_during_run)
            self.assertEqual(delegated.parent,cwd.parent)
            self.assertFalse(delegated.exists(),'delegate temp root must be cleaned after its run')

        failed_paths=[]
        def fail(command,*,cwd,env,check):
            delegated=Path(env['PQM_V311_TEMP_ROOT'])
            failed_paths.append((delegated,delegated.is_dir()))
            return SimpleNamespace(returncode=23)
        with patch.object(bridge,'preflight'), patch.object(bridge,'stage'), \
             patch.object(bridge,'child_environment',return_value={}), \
             patch.object(bridge,'subprocess',SimpleNamespace(run=fail)):
            with self.assertRaisesRegex(RuntimeError,'Historical delegate test failed'):
                bridge.legacy_entry(self.current,'validation/document_release_history_v2.py',['-v','test_synthetic'])
        self.assertEqual(len(failed_paths),1)
        self.assertTrue(failed_paths[0][1])
        self.assertFalse(failed_paths[0][0].exists(),'delegate temp root must be cleaned after failure')

    def test_only_three_exact_tests_are_version_owned(self):
        self.assertEqual(len(SUPERSEDED),3)
        self.assertEqual(len(MODULES),7)
        tree=ast.parse((self.current/'validation/v31_1/test_current.py').read_text(encoding='utf-8'))
        names={'CurrentTests.'+n.name for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)}
        for old,policy in SUPERSEDED.items():
            self.assertTrue(old.startswith('test_permanent_edr_sync_safety.PermanentSyncSafetyTests.'))
            self.assertTrue(policy['old'] and policy['new'])
            self.assertTrue(set(policy['regressions']).issubset(names))

    def test_supported_schema_check_remains_outside_fixture_adapter(self):
        source=(self.current/'validation/v31_1/test_current.py').read_text(encoding='utf-8')
        self.assertIn('test_supported_native_schema_requires_registry_summary_without_repair',source)
        self.assertIn('require_current_schema(path',source)
        adapter=(self.current/'validation/v31_1/history_run.py').read_text(encoding='utf-8')
        self.assertIn('restricted to explicit in-memory legacy fixtures',adapter)

if __name__=='__main__':
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(BridgeTests)
    if os.environ.get('PQM_V311_TEST_SCOPE')=='mandatory':
        historical_only={
            'test_nested_document_history_route_hydrates_all_pinned_unchanged_inputs_at_execution',
            'test_current_mutation_fails_while_historical_integrity_passes',
            'test_legacy_delegate_isolated_and_unknown_token_fails',
            'test_workflow_exports_v29_archive_to_the_host_delegate_and_next_steps',
            'test_v29_snapshot_archive_survives_the_gitless_legacy_delegate',
        }
        present={test._testMethodName for test in suite}
        if not historical_only<=present:
            raise RuntimeError('Mandatory/Historical Audit V31.1 test partition is incomplete')
        suite=unittest.TestSuite(test for test in suite if test._testMethodName not in historical_only)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(not result.wasSuccessful())
