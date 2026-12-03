"""V31.3.2: unchanged applicable historical tests plus the current contract.

Historical assertions/files are never rewritten. Deliberately removed XLSX
modes and the bounded serializer use explicit current equivalents documented
in v3132-contract.json. Transport only supplies fresh legacy-test keys.
"""
import os
from pathlib import Path
import sys
import unittest
import urllib.request
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    if not os.environ.get('PQM_V311_TEMP'):
        raise SystemExit('Set PQM_V311_TEMP to an isolated synthetic directory')
    from validation import test_v313_exports as base
    import edr_resource_slot as slot
    original=urllib.request.urlopen
    def transport(request,*args,**kwargs):
        if isinstance(request,urllib.request.Request) and request.get_method()=='POST':
            from urllib.parse import urlparse
            path=urlparse(request.full_url).path
            if path in {'/api/supplier-edr-sync/preview','/api/supplier-edr-sync/conflicts.xlsx','/api/supplier-edr-sync'}:
                if not request.has_header('Idempotency-key'):
                    request.add_header('Idempotency-Key',slot.GATE.key())
            # Accepted entrypoint test replaces the ENTIRE worker with Mock.
            # Its fake background target must still model worker completion;
            # no production gate/guard or accepted assertion is bypassed.
            if path=='/api/supplier-edr-sync' and isinstance(base.server.supplier_edr_sync_worker,Mock):
                fake=base.server.supplier_edr_sync_worker
                def finished_fake(*a,resource_lease=None,**kw):
                    try:return fake(*a,**kw)
                    finally:
                        if resource_lease is not None:resource_lease.release()
                with patch.object(base.server,'supplier_edr_sync_worker',finished_fake):
                    return original(request,*args,**kwargs)
        return original(request,*args,**kwargs)
    targets=[
        'validation.test_v3132_memory.StreamTests.test_business_sql_monitoring_and_storage_limits_unchanged',
        'validation.test_v313_exports.SnapshotContracts.test_immutable_scoped_expiring_and_bounded',
        'validation.test_v313_exports.SnapshotContracts.test_six_available_seventy_one_blocked',
        'validation.test_v313_exports.NativeRegistryPreview',
        'validation.test_v313_exports.ExportHTTP.test_real_isolated_partial_apply_keeps_blocked_value_and_actual_report',
        'validation.test_v313_exports.ExportHTTP.test_authenticated_read_can_invalidate_cache_without_business_change',
        'validation.test_v313_exports.ExportHTTP.test_worker_publishes_only_committed_actual_snapshot',
        'validation.test_v313_exports.ExportHTTP.test_basic_identity_cannot_borrow_browser_session_export',
        'validation.test_v313_followup.ActualSemantics',
        'validation.test_v313_followup.AdminAccess.test_officer_direct_calls_tokens_and_ordinary_registry',
        'validation.test_v313_followup.AdminAccess.test_role_revocation_blocks_own_valid_snapshot_and_configurable_grants',
        'validation.v31_2.test_v312.V312SyncTests',
        'validation.v31_2.test_v312.V312DuplicateReviewTests',
        'validation.v31_2.test_v312.V312ManagerApplyTests']
    with patch.object(urllib.request,'urlopen',transport):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(targets))
    # NO transport adaptation for new fail-closed tests.
    new=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(['validation.test_v3132_memory','validation.test_v3131_resources.CoordinatorTests','validation.test_v3131_instrumentation']))
    return 0 if result.wasSuccessful() and new.wasSuccessful() else 1


if __name__=='__main__':raise SystemExit(main())
