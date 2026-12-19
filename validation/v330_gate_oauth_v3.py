"""Retain independent OAuth security assertions alongside the current Reader UI."""
from pathlib import Path
import re,tempfile,unittest
from validation import v330_gate_layout as prior_layout
ROOT=Path(__file__).resolve().parents[1]
def security(root):
    client=(root/'app.js').read_text(encoding='utf-8');server=(root/'server.py').read_text(encoding='utf-8')
    assert 'event.origin!==location.origin'in client,'CALLBACK_ORIGIN_NOT_RESTRICTED'
    assert "postMessage('pqm-google-oauth','*')"not in server,'WILDCARD_OAUTH_POSTMESSAGE'
    assert not re.search(r'postMessage\(\s*[\'\"]pqm-google-oauth[\'\"]\s*,\s*[\'\"]\*[\'\"]',server),'WILDCARD_OAUTH_POSTMESSAGE'
    assert 'postMessage({callback_message},{target_origin})'in server and 'target_origin = json.dumps(expected_origin)'in server,'WILDCARD_OAUTH_TARGET_UNBOUND'
class OAuthReader(unittest.TestCase):
    def test_current_reader_and_independent_oauth_security(self):
        prior_layout.Layout.test_independent_sheet_status_and_dialog(self)
        security(ROOT)
    def test_origin_negative_fixture_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='pqm-oauth-negative-')as temp:
            root=Path(temp)
            (root/'app.js').write_text((ROOT/'app.js').read_text(encoding='utf-8').replace('event.origin!==location.origin','false'),encoding='utf-8')
            (root/'server.py').write_bytes((ROOT/'server.py').read_bytes())
            with self.assertRaisesRegex(AssertionError,'CALLBACK_ORIGIN'):security(root)
    def test_wildcard_negative_fixture_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix='pqm-oauth-negative-')as temp:
            root=Path(temp);(root/'app.js').write_bytes((ROOT/'app.js').read_bytes())
            source=(ROOT/'server.py').read_text(encoding='utf-8');anchor='postMessage({callback_message},{target_origin})'
            self.assertEqual(source.count(anchor),1)
            (root/'server.py').write_text(source.replace(anchor,"postMessage({callback_message},'*')"),encoding='utf-8')
            with self.assertRaisesRegex(AssertionError,'WILDCARD_OAUTH'):security(root)
