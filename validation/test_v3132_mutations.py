"""Negative calibration of current assertions, in-memory mutations only."""
import unittest
import zlib
from unittest.mock import patch
from validation import test_v3132_memory as current

class MutationTests(unittest.TestCase):
    def rejected(self,name,context):
        result=unittest.TestResult()
        with context:
            current.StreamTests(name).run(result)
        self.assertFalse(result.wasSuccessful(), 'mutant escaped: '+name)
    def test_broken_digest_detected(self):
        self.rejected('test_native_digest_matches_previous_function',patch.object(current.stream,'digest',return_value='0'*64))
    def test_unfiltered_actual_detected(self):
        self.rejected('test_actual_requires_changed_supplier_field_not_status_or_technical',patch.object(current.review,'export_includes',return_value=True))
    def test_whole_snapshot_decode_detected(self):
        def whole(store,token,owner,mode):return store.get(token,owner,'actual' if mode=='actual' else 'preview')
        self.rejected('test_snapshot_bytes_selection_isolation_and_quota',patch.object(current.review.Snapshots,'for_export',whole))
    def test_unbounded_replay_decode_detected(self):
        self.rejected('test_receipt_bounded_decompression_and_overflow_fails_closed',patch.object(current.stream,'decompress',lambda raw:iter([zlib.decompress(raw)])))
    def test_snapshot_owner_bypass_detected(self):
        def unscoped(store,token,owner,kind):return store._items[token][3]
        self.rejected('test_snapshot_bytes_selection_isolation_and_quota',patch.object(current.review.Snapshots,'_raw',unscoped))
if __name__=='__main__':unittest.main()
