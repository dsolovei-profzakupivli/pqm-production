"""Hydrate historical references only from bytes matching their Git blob pins."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import zipfile


ARCHIVE = Path('validation/fixtures/v32_historical_blobs.zip')
PIN = 'a93c1abd68648cdf86e0e04432c6db71b29fef646de9279f3b57c7300bb5b898'
V328_ORIGINALS = Path('validation/fixtures/v328_original_git_blobs.zip')
V328_ORIGINALS_SHA256 = '1bdd1e2d2aa8bcbafa6bdfe8283f5bee7ddfee6033066ade8ff480d8ffd3ffae'
EXACT_ARCHIVE = Path('validation/fixtures/v32_exact_historical_files.zip')
EXACT_PIN = 'e7d8e29714941bd7e2cbdad9c08975c746f783e9a0619c61f9b7503c31f109f5'
DELIVERED_EXACT_ARCHIVE = Path('validation/fixtures/v32_delivered_historical_files.zip')
DELIVERED_EXACT_PIN = 'a29d0bcb752fa94b783b90a836cbb57a0a2727b52d4f787d1e4884827c1d486c'
DELIVERED_EXACT_FILES = {
    ('validation/external_kpi_filters.cjs', 'dcd5037c962e05da3946308d21de8ce1d29f77fe'),
    ('validation/local_release_20260911/test_registry_profile_loading.py', '1b12e3c2b2437299f87282dcfe738d00d1f8a43e'),
    ('validation/run_local_release.py', '810e5200daf0a65b7e723f21dee3fac953cef374'),
}
V327_EXACT_ARCHIVE = Path('validation/fixtures/v327_historical_files.zip')
V327_EXACT_PIN = '731b98b44f016df70a9cc0d65c9d4896fbfdbe053011fb751a7233c0f890f832'
V327_EXACT_FILES = {
    ('deployment/SANDBOX.md', '91321cb5be4a4acea03b0865c5cf30c5b8f683d2'),
    ('deployment/sandbox.env.example', '564e80466aad065f59886bc04ea8241a83c6402b'),
    ('filter_panels.css', 'fbd5eaa79de92acceb061a1abe9fcb3b4834be4a'),
    ('ui_improvements_boot.js', 'cfa9b324a48baee7ced9946afdb6b77316d737d2'),
}
# These references formerly borrowed their bytes from the current checkout.
EXACT_FILES = {
    ('application_officers.py', '2152e7d6f72cbd02c58bbe85a19b42f547b753de'),
    ('app.js', 'ad5ca1767b1bfa909f1302f42fe27a2f1e124e8a'),
    ('uo_work_queue.py', 'db42cd3b745da638390db06139771f15377bc77e'),
    ('validation/local_release_20260911/test_uo_work_queue.py', 'a19e2ce4e9b75008dca295b0ed9df9413deda4c8'),
    ('validation/v27_live_regressions_browser.cjs', 'd79a204638d9961bc0b85c59ec0e5e9ca742dcb4'),
}
CSV_REFERENCE_COMMIT = 'c0c1df0d8136f90b42c2770f72e955c3f739855d'
CSV_REFERENCE_TREE = '44178ecf232d063239b71a1f11758c07dd7fd20b'
CSV_LEGACY_COMMIT = '6a5cd4536ef7d2ef9e724ed3cb85140ea270e7c2'
CSV_LEGACY_TREE = '9d02a8d21a72d15f727b40d0ca5bf5da86e3541d'
WRITER_V31_COMMIT = '7b6dccd102b2250b750e0b7e52b3cfe3c3dfda04'
WRITER_V31_TREE = 'f07d2b0e86d709b70d750ae763034a6aefe3613c'
DOCUMENT_V1_COMMIT = '6e0a9ef928e5ed09876c2218560bd27c3385ca09'
DOCUMENT_V1_TREE = 'ad66a3c5830293fdc41dfe0c5b3400a8c7ffc6c9'


def blob_oid(raw):
    return hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest()


def git_bytes(raw, oid):
    """A Windows checkout can contain CRLF even for a pinned LF Git blob."""
    if blob_oid(raw) == oid:
        return raw
    normalized = raw.replace(b'\r\n', b'\n')
    if blob_oid(normalized) == oid:
        return normalized
    return None


class HistoricalBlobs:
    def __init__(self):
        root = Path(__file__).resolve().parents[1]
        raw = (root / ARCHIVE).read_bytes()
        if hashlib.sha256(raw).hexdigest() != PIN:
            raise AssertionError('Historical blob addendum SHA-256 mismatch')
        self.archive = zipfile.ZipFile(io.BytesIO(raw))
        index = json.loads(self.archive.read('INDEX.json'))
        self.references = index['references']
        self.blobs = set(index['blobs'])
        names = self.archive.namelist()
        if ({commit: ref['tree'] for commit, ref in self.references.items()} != {
                CSV_REFERENCE_COMMIT: CSV_REFERENCE_TREE, CSV_LEGACY_COMMIT: CSV_LEGACY_TREE,
                WRITER_V31_COMMIT: WRITER_V31_TREE, DOCUMENT_V1_COMMIT: DOCUMENT_V1_TREE}
                or len(names) != 1 + len(self.blobs)
                or set(names) != {'INDEX.json', *('blobs/' + oid for oid in self.blobs)}):
            raise AssertionError('Wrong historical blob addendum reference or members')
        self.exact = self._load_exact(root / EXACT_ARCHIVE, EXACT_PIN, EXACT_FILES)
        self.exact.update(self._load_exact(
            root / DELIVERED_EXACT_ARCHIVE, DELIVERED_EXACT_PIN, DELIVERED_EXACT_FILES))
        self.exact.update(self._load_exact(
            root / V327_EXACT_ARCHIVE, V327_EXACT_PIN, V327_EXACT_FILES))

        self.root = root
        self.pinned = {(name, entry['oid']) for ref in self.references.values()
                       for name, entry in ref['files'].items()}
        original_bytes = (root / V328_ORIGINALS).read_bytes()
        if hashlib.sha256(original_bytes).hexdigest() != V328_ORIGINALS_SHA256:
            raise AssertionError('V32.8 original Git blob archive SHA-256 mismatch')
        self.originals = {}
        indexed = {oid for _, oid in self.pinned}
        with zipfile.ZipFile(io.BytesIO(original_bytes)) as archive:
            for member in archive.namelist():
                oid = member.removeprefix('blobs/')
                raw = archive.read(member)
                if member != 'blobs/' + oid or oid not in indexed or oid in self.originals or blob_oid(raw) != oid:
                    raise AssertionError(f'Invalid original Git blob archive member: {member}')
                self.originals[oid] = raw

    @staticmethod
    def _load_exact(exact_path, pin, files):
        if not exact_path.is_file():
            raise AssertionError(f'Missing exact historical files: {exact_path}')
        exact_bytes = exact_path.read_bytes()
        if hashlib.sha256(exact_bytes).hexdigest() != pin:
            raise AssertionError(f'Exact historical files SHA-256 mismatch: {exact_path}')
        with zipfile.ZipFile(io.BytesIO(exact_bytes)) as exact:
            expected = {'blobs/' + oid for _, oid in files}
            if len(exact.namelist()) != len(expected) or set(exact.namelist()) != expected:
                raise AssertionError('Wrong exact historical files archive members')
            result = {}
            for name, oid in files:
                content = exact.read('blobs/' + oid)
                if blob_oid(content) != oid:
                    raise AssertionError(f'Exact historical file Git blob mismatch: {name}')
                result[name, oid] = content
        return result

    def read(self, source, name, oid):
        path = (source / name).resolve()
        path.relative_to(source)
        if (name, oid) in self.exact:
            return self.exact[name, oid]
        if path.is_file():
            raw = git_bytes(path.read_bytes(), oid)
            if raw is not None:
                return raw
        if oid in self.blobs:
            raw = self.archive.read('blobs/' + oid)
            if blob_oid(raw) == oid:
                return raw
        if (name, oid) in self.pinned:
            if oid in self.originals:
                return self.originals[oid]
            try:
                result = subprocess.run(['git', 'cat-file', 'blob', oid], cwd=self.root,
                                        capture_output=True, check=False, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                result = None
            if result is not None and result.returncode == 0 and blob_oid(result.stdout) == oid:
                return result.stdout
        raise AssertionError(f'Missing historical source with Git blob {oid}: {name}')


def route_historical_unittest(node, root, module):
    original = node.run
    name = module + '.' + node.__class__.__name__ + '.' + node._testMethodName

    def historical_test():
        env = {**os.environ, 'PYTHONPATH': str(root / 'validation/test_runtime'), 'PYTHONUTF8': '1'}
        completed = subprocess.run([sys.executable, '-B', '-m', 'unittest', '-v', name], cwd=root,
                                   env=env, capture_output=True, text=True, encoding='utf-8',
                                   errors='replace', timeout=120)
        node.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

    def run(result=None):
        with patch.object(node, node._testMethodName, historical_test):
            return original(result)

    node.run = run
