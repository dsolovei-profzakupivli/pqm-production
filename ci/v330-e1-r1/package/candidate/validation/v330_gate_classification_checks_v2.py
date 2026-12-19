"""Negative controls for the new exact routing and actual-result acceptance."""
import copy,json,tempfile,unittest
from pathlib import Path
from validation import v330_gate_routes_v2 as gate

class ClassificationRouting(unittest.TestCase):
    def good(self):
        return {'status':'PASS','testsRun':1,'complete':True,'expectedIds':[gate.NEW],
                'collectedIds':[gate.NEW],'outcomes':[{'id':gate.NEW,'status':'PASS'}]}
    def test_valid_current_routing_and_all_previous_routes(self):gate.validate()
    def test_missing_mapping_fails(self):
        mapping,current,prior=gate.inputs();mapping['slots'].pop(gate.OLD)
        with self.assertRaisesRegex(AssertionError,'ROUTING_LOSS'):gate.validate(mapping,current,prior)
    def test_missing_current_id_fails(self):
        mapping,current,prior=gate.inputs();current.pop('test_v330_classification_integration_v2')
        with self.assertRaisesRegex(AssertionError,'MANDATORY_CURRENT'):gate.validate(mapping,current,prior)
        for module in ('test_v330_reader_current','v330_gate_classification_checks_v2'):
            mapping,current,prior=gate.inputs();current.pop(module)
            with self.assertRaises(AssertionError):gate.validate(mapping,current,prior)
        mapping,current,prior=gate.inputs();spec=current['v330_gate_classification_checks_v2']
        spec['ids'].pop();spec['expectedCount']-=1
        with self.assertRaisesRegex(AssertionError,'MANDATORY_GUARD_LOSS'):gate.validate(mapping,current,prior)
    def test_changed_independent_route_fails(self):
        mapping,current,prior=gate.inputs();key=next(k for k in mapping['slots']if k!=gate.OLD)
        mapping['slots'][key]['target']='missing.independent.contract'
        with self.assertRaisesRegex(AssertionError,'UNRELATED_ROUTE_CHANGED'):gate.validate(mapping,current,prior)
    def test_zero_executed_tests_fail(self):
        value=self.good();value['testsRun']=0
        with self.assertRaisesRegex(AssertionError,'EXECUTION_LOSS'):gate.checked_result(value,[gate.NEW],0)
    def test_missing_actual_outcome_fails(self):
        value=self.good();value['outcomes']=[]
        with self.assertRaisesRegex(AssertionError,'OUTCOME_LOSS'):gate.checked_result(value,[gate.NEW],0)
    def test_skip_with_exit_zero_is_not_pass(self):
        value=self.good();value['outcomes'][0]['status']='SKIP'
        with self.assertRaisesRegex(AssertionError,'NONPASS_OUTCOME'):gate.checked_result(value,[gate.NEW],0)
    def test_missing_or_duplicate_replacement_slot_fails(self):
        class Sample(unittest.TestCase):
            def runTest(self):pass
            def id(self):return gate.OLD
        with tempfile.TemporaryDirectory() as tmp:
            for cases in ([],[Sample(),Sample()]):
                with self.assertRaisesRegex(AssertionError,'REPLACEMENT_SLOT'):gate.replace_slot(unittest.TestSuite(cases),Path(tmp))
    def test_wrong_actual_id_or_child_exit_fails(self):
        for value,code in ((self.good(),1),({**self.good(),'collectedIds':['wrong.case']},0),
                           ({**self.good(),'outcomes':[{'id':'wrong.case','status':'PASS'}]},0)):
            with self.assertRaises(AssertionError):gate.checked_result(value,[gate.NEW],code)
    def test_actual_complete_result_passes(self):gate.checked_result(self.good(),[gate.NEW],0)
