"""Negative acceptance-harness tests, not mirrored product implementation tests."""
import contextlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from validation.v330_gate_core import inventory,run

class Accounting(unittest.TestCase):
    def sample(self):
        class Sample(unittest.TestCase):
            def test_actual(self):self.assertEqual(2+2,4)
        case=Sample('test_actual');return case,[case.id()]
    def test_empty_collection_fails(self):
        with self.assertRaisesRegex(AssertionError,'ZERO_TESTS'):inventory(unittest.TestSuite(),['required.case'])
    def test_empty_expected_inventory_fails(self):
        case,_=self.sample()
        with self.assertRaisesRegex(AssertionError,'ZERO_TESTS'):inventory(unittest.TestSuite([case]),[])
    def test_missing_id_fails(self):
        case,ids=self.sample()
        with self.assertRaisesRegex(AssertionError,'CASE_INVENTORY'):inventory(unittest.TestSuite([case]),ids+['required.other'])
    def test_extra_id_fails(self):
        case,ids=self.sample()
        with self.assertRaisesRegex(AssertionError,'CASE_INVENTORY'):inventory(unittest.TestSuite([case,case]),ids)
    def test_duplicate_multiplicity_is_not_lost(self):
        case,ids=self.sample();self.assertEqual(inventory(unittest.TestSuite([case,case]),ids*2),ids*2)
    def test_unexecuted_cases_fail_after_collection(self):
        case,ids=self.sample();case.run=lambda result:result
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stderr(io.StringIO()):
            out=Path(tmp)/'result.json'
            with self.assertRaisesRegex(AssertionError,'EXECUTION_LOSS'):run(unittest.TestSuite([case]),ids,out,verbosity=0)
            d=json.loads(out.read_bytes());self.assertEqual(d['status'],'FAIL');self.assertEqual(d['testsRun'],0)
    def test_actual_success_has_matching_outcome_and_id(self):
        case,ids=self.sample()
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stderr(io.StringIO()):
            out=Path(tmp)/'result.json';result=run(unittest.TestSuite([case]),ids,out,verbosity=0)
            d=json.loads(out.read_bytes());self.assertTrue(result.wasSuccessful());self.assertEqual(d['outcomes'][0]['id'],ids[0]);self.assertTrue(d['complete'])
    def test_failure_exit_is_not_success_even_with_complete_inventory(self):
        case,ids=self.sample();case.test_actual=lambda:self.fail('deliberate negative control')
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stderr(io.StringIO()):
            out=Path(tmp)/'result.json';result=run(unittest.TestSuite([case]),ids,out,verbosity=0)
            self.assertFalse(result.wasSuccessful());self.assertEqual(json.loads(out.read_bytes())['status'],'FAIL')
    def test_changed_runtime_id_is_detected(self):
        case,ids=self.sample();native=case.run
        def changed(result):
            case.id=lambda:'wrong.execution.id';return native(result)
        case.run=changed
        with tempfile.TemporaryDirectory() as tmp,contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(AssertionError,'EXECUTION_LOSS'):run(unittest.TestSuite([case]),ids,Path(tmp)/'result.json',verbosity=0)
