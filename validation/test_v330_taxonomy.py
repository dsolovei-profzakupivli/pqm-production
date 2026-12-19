"""Versioned replacement of the exhaustive pre-nonexistent taxonomy assertion.
All other tests of that immutable module are inherited and executed unchanged.
"""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_supplier_manual_classification as historical
import supplier_manual_classification as manual

class V330Taxonomy(historical.ManualClassificationTests):
    def test_all_subject_types_route_only_to_supported_internal_groups(self):
        for subject in manual.SUBJECT_TYPES:
            for residency in manual.RESIDENCIES:
                expected=('nonexistent' if subject=='nonexistent' else 'nonresident' if residency=='nonresident'
                    else 'unresolved' if residency!='UA' or subject=='unknown'
                    else 'fop' if subject=='individual_entrepreneur' else 'legal_other')
                with self.subTest(subject=subject,residency=residency):
                    self.assertEqual(manual.derive_group(subject,residency),expected)
        for residency in manual.RESIDENCIES:
            self.assertEqual(manual.derive_group('nonexistent',residency),'nonexistent')

    def test_nonexistent_history_and_restore_remain_guarded(self):
        self.save('00001234','nonexistent','UA')
        item=self.effective('00001234')
        self.assertEqual(item['google_sheet_group'],'nonexistent')
        self.assertIsNone(item['target_sheet']);self.assertFalse(item['append_allowed'])
        with self.assertRaises(ValueError):self.save('00001234','legal_entity','UA',revision=0)

if __name__=='__main__':unittest.main(verbosity=2)
