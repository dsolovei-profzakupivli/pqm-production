"""Addressed V31.3 suite plus unchanged legacy transport on the exact V31.2 tree.

Not a replacement for Mandatory/Container/Release Gate. Historical pins and
assertions are untouched; their old card-upload contract is not run on V31.3.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--historical-root',required=True,type=Path)
    args=parser.parse_args()
    if not os.environ.get('PQM_V311_TEMP'):
        parser.error('PQM_V311_TEMP must point to an isolated synthetic test directory')
    historical=args.historical_root.resolve(strict=True)
    tree=subprocess.check_output(['git','rev-parse','HEAD^{tree}'],cwd=historical,text=True).strip()
    if tree!='97d1b1cb8447f955797e8ca33bdcc14238443347':
        parser.error('Historical checkout is not the accepted V31.2 tree')
    if subprocess.check_output(['git','status','--porcelain'],cwd=historical,text=True).strip():
        parser.error('Historical checkout must be clean; do not change assertions to pass')
    targets=['validation.test_v313_exports','validation.test_v313_followup',
             'validation.v31_2.test_v312.V312SyncTests',
             'validation.v31_2.test_v312.V312DuplicateReviewTests',
             'validation.v31_2.test_v312.V312ManagerApplyTests']
    targets += ['validation.v31_2.test_v312.V312GoogleParsingTests.'+name for name in (
        'test_date_reader_uses_effective_serial_not_display_format',
        'test_decided_applications_are_the_page_and_csv_source_for_all_eight_fields',
        'test_pending_internal_admit_cannot_override_verified_profile_or_page_csv_projection',
        'test_effective_date_serial_ignores_number_format')]
    suite=unittest.defaultTestLoader.loadTestsFromNames(targets)
    print('CURRENT V31.3 addressed tests:',suite.countTestCases(),flush=True)
    success=unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful()
    print('HISTORICAL V31.2 transport: exact accepted tree',tree,flush=True)
    legacy=subprocess.run([sys.executable,'-B','-m','unittest','-v',
        'validation.v31_2.test_v312.V312GoogleParsingTests.test_xlsx_http_uses_submitted_preview_cards_without_rebuilding_preview'],
        cwd=historical)
    return 0 if success and legacy.returncode==0 else 1


if __name__=='__main__':raise SystemExit(main())
