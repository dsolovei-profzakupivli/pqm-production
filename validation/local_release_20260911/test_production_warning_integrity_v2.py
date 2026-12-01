"""Current warning contract plus explicit, immutable v1 history routing."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from validation import production_warning_contract_v2 as history

ROOT = Path(os.environ.get('PQM_PRODUCTION_DOCUMENTS_SOURCE_ROOT') or Path(__file__).resolve().parents[2])
MANIFEST_PIN = 'f1b18d286e31131d362ce866e002b1f0fb5630dd06ed0c88e9dbd5b17166e216'
ADDITION = ('    if report.get("reason") == "signingRefusal" and review.get("internal_decision") == "warning":\n'
            '        return False\n')


def digest(raw):
    return hashlib.sha256(raw.replace(b'\r\n', b'\n')).hexdigest()


class WarningIntegrityV2(unittest.TestCase):
    def manifest(self):
        raw = (ROOT / 'validation/production_warning_release_v2.json').read_bytes()
        self.assertEqual(digest(raw), MANIFEST_PIN)
        return json.loads(raw)

    def test_current_files_are_pinned(self):
        manifest = self.manifest()
        self.assertEqual(manifest['parent'], history.BASE)
        for name, pin in manifest['files'].items():
            with self.subTest(file=name):
                raw = (ROOT / name).read_bytes()
                self.assertEqual(digest(raw), pin)
                self.assertNotEqual(digest(raw + b'X'), pin)

    def test_product_change_is_exactly_two_approved_lines(self):
        manifest = self.manifest()
        with zipfile.ZipFile(ROOT / history.ARCHIVE) as archive:
            index = json.loads(archive.read('INDEX.json'))
            before = archive.read('files/server.py').decode('utf-8')
        current = (ROOT / 'server.py').read_text(encoding='utf-8-sig')
        self.assertEqual(current.count(ADDITION), 1)
        self.assertEqual(current.replace(ADDITION, '', 1), before)
        allowed = set(manifest['changed_parent_files'])
        self.assertEqual(allowed, {'server.py', 'validation/run_local_release.py',
                                 'validation/run_production_documents.py',
                                 'validation/local_release_20260911/test_violation_reports.py'})
        for name, metadata in index['files'].items():
            if name in allowed:
                continue
            raw = (ROOT / name).read_bytes()
            if history.blob(raw) != metadata['oid']:
                raw = raw.replace(b'\r\n', b'\n')
            self.assertEqual(history.blob(raw), metadata['oid'], name)
        # Neither an altered condition nor a third product line is permitted.
        self.assertNotEqual(current.replace('== "signingRefusal"', '== "contractBreach"', 1)
                            .replace(ADDITION, '', 1), before)
        self.assertNotEqual((current + '\n# unrelated\n').replace(ADDITION, '', 1), before)

    def test_executed_runtime_matches_current_server(self):
        import server
        self.assertEqual(digest(Path(server.__file__).read_bytes()),
                         self.manifest()['files']['server.py'])

    def test_all_other_server_functions_and_module_ast_are_unchanged(self):
        parent = history.baseline_root(ROOT)
        before = ast.parse((parent / 'server.py').read_text(encoding='utf-8'))
        after = ast.parse((ROOT / 'server.py').read_text(encoding='utf-8-sig'))
        old = next(n for n in before.body if isinstance(n, ast.FunctionDef)
                   and n.name == 'violation_civil_code_required')
        new = next(n for n in after.body if isinstance(n, ast.FunctionDef)
                   and n.name == old.name)
        self.assertIsInstance(new.body[1], ast.If)
        del new.body[1]
        self.assertEqual(ast.dump(old), ast.dump(new))
        self.assertEqual(ast.dump(before), ast.dump(after))

    def test_v1_tests_and_pins_remain_original(self):
        parent = history.baseline_root(ROOT)
        for name in ('validation/production_documents_release_v1.json',
                     'validation/local_release_20260911/test_production_documents_integrity.py',
                     'validation/production_documents_history.py',
                     'validation/fixtures/production_documents_parent_98c7f8a.zip'):
            self.assertEqual(digest((ROOT / name).read_bytes()), digest((parent / name).read_bytes()))
        self.assertFalse((parent / '.git').exists())

    def test_historical_failure_is_propagated_and_every_case_is_routed(self):
        from validation.local_release_20260911 import test_production_documents_integrity as legacy
        suite = unittest.defaultTestLoader.loadTestsFromModule(legacy)
        count = suite.countTestCases()
        self.assertEqual(count, 10)
        history.route_suite(suite, ROOT)
        with patch.object(history, 'run_historical', side_effect=subprocess.CalledProcessError(7, ['synthetic'])) as run:
            result = unittest.TestResult()
            suite.run(result)
        self.assertEqual(result.testsRun, count)
        self.assertEqual(len(result.failures), count)
        self.assertEqual(run.call_count, count)

    def test_corrupt_parent_archive_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            target = source / history.ARCHIVE
            target.parent.mkdir(parents=True)
            target.write_bytes((ROOT / history.ARCHIVE).read_bytes() + b'X')
            with self.assertRaisesRegex(AssertionError, 'archive changed'):
                history.baseline_root(source)

    def test_older_history_is_reconstructed_through_unchanged_parent(self):
        from validation import production_documents_history as previous
        parent = history.baseline_root(ROOT)
        older = previous.baseline_root(parent)
        self.assertFalse((older / '.git').exists())
        with zipfile.ZipFile(parent / previous.ARCHIVE) as archive:
            index = json.loads(archive.read('INDEX.json'))
        self.assertEqual(index['sha'], previous.BASE)
        name = 'validation/local_release_20260911/test_violation_reports.py'
        self.assertEqual(previous.blob((older / name).read_bytes()), index['files'][name]['oid'])
