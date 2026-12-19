"""Current Reader layout contract; full loopback browser is mandatory separately."""
from pathlib import Path
import unittest,json,hashlib
ROOT=Path(__file__).resolve().parents[1]
class Layout(unittest.TestCase):
    def test_independent_sheet_status_and_dialog(self):
        source=(ROOT/'google_reader_ui.js').read_text(encoding='utf-8')
        for token in ('googleReaderSummary','googleReaderApply','googleReaderSheet','details=0','cycle_id','preview_revision','PqmNazkRefreshNotice','afterAuthorization'):
            self.assertIn(token,source)
        self.assertIn('google_reader_ui.js',(ROOT/'index.html').read_text(encoding='utf-8'))
        assets=json.loads((ROOT/'pqm-public-assets.json').read_bytes())
        self.assertEqual(assets['google_reader_ui.js'],hashlib.sha256((ROOT/'google_reader_ui.js').read_bytes()).hexdigest())
