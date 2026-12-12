"""V32.9: preserve the existing DOCX HTTP checks; PDF conversion is N/A."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sandbox_documents as documents
spec=importlib.util.spec_from_file_location('historical_document_smoke',Path(__file__).with_name('sandbox_documents_smoke.py'))
legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
HTTP=legacy.HTTP
class Policy(unittest.TestCase):
    def test_docx_policy_unchanged(self):
        with patch.dict(os.environ,{'PQM_SANDBOX':'1'}):
            for path in ['/api/protocol/readiness','/api/protocol/generate']:
                self.assertTrue(documents.route_allowed('POST',path))
            for kind in ['amcu-exclusion-protocol','termination-exclusion-protocol']:
                path='/api/operational-tasks/'+'a'*32+'/documents/'+kind
                self.assertTrue(documents.route_allowed('POST',path));self.assertFalse(documents.route_allowed('PATCH',path))
            for path in ['/api/sync','/api/operational-tasks/rebuild','/api/protocol/formed/123/cancel','/api/violation-reports/a/protocol/generate']:
                self.assertFalse(documents.route_allowed('POST',path))
    def test_converter_and_its_process_allowance_removed(self):
        self.assertFalse(hasattr(documents,'export_pdf'))
        self.assertFalse(hasattr(documents,'permitted_process'))
        root=Path(__file__).resolve().parents[1]
        self.assertFalse((root/'protocol_pdf.py').exists());self.assertFalse((root/'sandbox_pdf_worker.py').exists())
if __name__=='__main__':unittest.main(verbosity=2)
