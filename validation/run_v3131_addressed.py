"""Versioned transport adaptation; all accepted V31.3 assertions unchanged.

Only the client transport gains a fresh operation key for legacy test calls.
The V31.3.1 HTTP suite separately asserts missing keys fail closed and same-key
replays do not re-execute. No product guard is patched away.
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
    targets=['validation.test_v313_exports','validation.test_v313_followup',
             'validation.v31_2.test_v312.V312SyncTests',
             'validation.v31_2.test_v312.V312DuplicateReviewTests',
             'validation.v31_2.test_v312.V312ManagerApplyTests']
    targets += ['validation.v31_2.test_v312.V312GoogleParsingTests.'+name for name in (
        'test_date_reader_uses_effective_serial_not_display_format',
        'test_decided_applications_are_the_page_and_csv_source_for_all_eight_fields',
        'test_pending_internal_admit_cannot_override_verified_profile_or_page_csv_projection',
        'test_effective_date_serial_ignores_number_format')]
    with patch.object(urllib.request,'urlopen',transport):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromNames(targets))
    # NO transport adaptation for new fail-closed tests.
    new=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromName('validation.test_v3131_resources'))
    return 0 if result.wasSuccessful() and new.wasSuccessful() else 1


if __name__=='__main__':raise SystemExit(main())
