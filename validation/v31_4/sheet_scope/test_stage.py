"""Selection and stop-policy tests only; no fabricated resource acceptance."""
import copy,json,tempfile,unittest
from pathlib import Path
import launch,finalize

class StageTests(unittest.TestCase):
    def setUp(self):
        self.full=[(s,c) for s in ('A','conflicts','actual') for c in ('fop','legal')]+[(s,c) for s in ('A','conflicts','actual') for c in ('fop-legal','legal-fop')]+[(s,'global') for s in ('A','conflicts','actual')]
        self.selection={'stage':'first20','cases':[list(x) for x in launch.FIRST_STAGE],'cycles_per_case':5,'stop_on_resource_no_go':True}
        self.cases=[{'case':'full-'+s+'-'+c} for s,c in launch.FIRST_STAGE]
    def test_only_authorized_twenty_cycles(self):
        self.assertEqual(launch.selected_cases(self.full,'first20'),launch.FIRST_STAGE)
        self.assertEqual(len(launch.selected_cases(self.full,'first20'))*5,20)
    def test_original_full_matrix_preserved(self):
        self.assertIs(launch.selected_cases(self.full,'full'),self.full)
        self.assertEqual(len(self.full)*5,75)
    def test_wrong_or_unknown_selection_fails(self):
        for matrix,stage in [(self.full[::-1],'first20'),(self.full,'unknown')]:
            with self.assertRaises(RuntimeError):launch.selected_cases(matrix,stage)
    def test_resource_failure_stops_stage(self):
        for status in ('RESOURCE_NO_GO','INCOMPLETE','unknown'):
            with self.assertRaises(RuntimeError):launch.require_continue(status,'first20')
        launch.require_continue('COMPARATIVE_PASS_NOT_E6_GO','first20')
    def test_full_resource_no_go_policy_unchanged(self):
        launch.require_continue('RESOURCE_NO_GO','full')
        with self.assertRaises(RuntimeError):launch.require_continue('INCOMPLETE','full')
    def test_complete_stage_contract(self):
        self.assertTrue(finalize.validate_selection(self.cases,self.selection,'first20'))
    def test_stopped_stage_cannot_be_complete(self):
        for n in (1,2,3):self.assertFalse(finalize.validate_selection(self.cases[:n],self.selection,'first20'))
    def test_missing_duplicate_reordered_extra_cases_rejected(self):
        for rows in ([],self.cases[::-1],self.cases+[self.cases[0]],[self.cases[0]]*4):
            with self.assertRaises(RuntimeError):finalize.validate_selection(rows,self.selection,'first20')
    def test_changed_scale_or_stop_policy_rejected(self):
        for key,value in [('cycles_per_case',4),('stop_on_resource_no_go',False),('cases',self.selection['cases'][:3])]:
            selection=copy.deepcopy(self.selection);selection[key]=value
            with self.assertRaises(RuntimeError):finalize.validate_selection(self.cases,selection,'first20')
    def test_first_stage_is_not_full_matrix_pass(self):
        with self.assertRaises(RuntimeError):finalize.validate_selection(self.cases,{},'full')
    def test_callback_proof_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'plans.jsonl.gz'
            metadata=finalize.evidence.write_rows(path,[{'supplier_code':'000001','source_sheet':'ФОП'}])
            self.assertTrue(finalize.proof_matches(path,metadata))
            for key,value in [('rows',0),('sha256','0'*64),('file','other.jsonl.gz')]:
                changed=dict(metadata);changed[key]=value;self.assertFalse(finalize.proof_matches(path,changed))
    def test_substituted_proof_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'plans.jsonl.gz'
            metadata=finalize.evidence.write_rows(path,[{'supplier_code':'000001'}])
            finalize.evidence.write_rows(path,[{'supplier_code':'000002'}])
            self.assertFalse(finalize.proof_matches(path,metadata))

if __name__=='__main__':unittest.main(verbosity=2)
