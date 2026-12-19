"""Real catalog receipts are synthetic here: no 2565 test execution is claimed."""
from pathlib import Path
import copy,json,tempfile,unittest
from validation import v330_gate_accounting_v3 as a
ROOT=Path(__file__).resolve().parents[1]
def sample(ids):
    return {'status':'PASS','testsRun':len(ids),'expectedCount':len(ids),'complete':True,
      'expectedIds':list(ids),'collectedIds':list(ids),'outcomes':[{'id':name,'status':'PASS'}for name in ids]}
def fixture(folder):
    mapping=a.load(ROOT/'validation/v330_gate_mapping_v3.json')['slots']
    ids=a.load(ROOT/'validation/v330_gate_prior_ids.json')['ids'];data=sample(ids)
    (folder/'routing-v3.json').write_text(json.dumps({'mapped':mapping,'actualCount':len(ids),'expectedPriorCount':len(ids),'unresolvedUnchanged':[]}),encoding='utf-8')
    for old,spec in mapping.items():a.receipt_path(folder,old).write_text(json.dumps(sample([spec['target']])),encoding='utf-8')
    return data
class OuterAccounting(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='pqm-outer-negative-');self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name);self.data=fixture(self.folder)
    def bad(self,data=None):
        with self.assertRaises((AssertionError,FileNotFoundError)):a.regression(self.data if data is None else data,self.folder)
    def test_full_catalog_receipt_with_correct_multiplicity(self):
        result=a.regression(self.data,self.folder);self.assertEqual(result['actualCases'],2565);self.assertEqual(result['uniqueIds'],2536);self.assertEqual(result['routedReceipts'],16)
    def test_independent_missing_outcomes_negative(self):self.data['outcomes']=[];self.bad()
    def test_independent_wrong_duplicate_ids_negative(self):self.data['outcomes']=[{'id':'never.executed.wrong.id','status':'PASS'}]*2565;self.bad()
    def test_missing_extra_wrong_and_duplicate_ids(self):
        for kind in ('missing','extra','wrong','duplicate'):
            for field in ('expectedIds','collectedIds','outcomes'):
                value=copy.deepcopy(self.data);rows=value[field]
                if kind=='missing':rows.pop()
                elif kind=='extra':rows.append(copy.deepcopy(rows[0]))
                elif kind=='wrong':rows[0]={'id':'wrong.id','status':'PASS'}if field=='outcomes'else 'wrong.id'
                else:rows[0]=copy.deepcopy(rows[1])
                with self.subTest(kind=kind,field=field):self.bad(value)
    def test_unexecuted_and_incomplete_counts(self):
        for key,value in (('testsRun',0),('testsRun',2564),('testsRun',True),('complete',False),('expectedCount',0)):
            self.bad({**self.data,key:value})
    def test_exit_and_status_contradictions(self):
        for status,code in (('FAIL',0),('PASS',1),('ERROR',0)):
            with self.assertRaises(AssertionError):a.regression({**self.data,'status':status},self.folder,code)
    def test_nonpass_and_contradictory_outcomes(self):
        for status in ('FAIL','ERROR','SKIP','EXPECTED_FAILURE','UNEXPECTED_SUCCESS',None):
            data=copy.deepcopy(self.data);data['outcomes'][0]['status']=status;self.bad(data)
        self.bad({**self.data,'counts':{'PASS':0}})
    def test_only_exact_retired_skips_are_allowed(self):
        for row in self.data['outcomes']:
            if row['id']in a.RETIRED:row.update(status='SKIP',detail=a.RETIRED[row['id']])
        self.assertEqual(a.regression(self.data,self.folder)['allowedHistoricalSkips'],2)
        next(row for row in self.data['outcomes']if row['id']in a.RETIRED)['detail']='unrelated skip';self.bad()
    def test_missing_and_wrong_child_receipts(self):
        mapping=a.load(ROOT/'validation/v330_gate_mapping_v3.json')['slots'];old=next(iter(mapping));path=a.receipt_path(self.folder,old)
        path.write_text(json.dumps(sample(['wrong.child'])),encoding='utf-8');self.bad()
        path.unlink();self.bad()
    def test_child_outcomes_cannot_be_inferred_from_count(self):
        mapping=a.load(ROOT/'validation/v330_gate_mapping_v3.json')['slots'];old=next(iter(mapping));path=a.receipt_path(self.folder,old)
        value=a.load(path);value['outcomes']=[];path.write_text(json.dumps(value),encoding='utf-8');self.bad()
    def test_missing_and_mismatched_routing_receipt(self):
        path=self.folder/'routing-v3.json';data=a.load(path);data['mapped'].pop(next(iter(data['mapped'])))
        path.write_text(json.dumps(data),encoding='utf-8');self.bad();path.unlink();self.bad()
    def test_document_and_history_actual_accounting(self):
        ids=a.document_ids();data=sample(ids);job={'kind':'document','result':str(self.folder/'doc.json')}
        a.check(job,data,0)
        data['outcomes']=[]
        with self.assertRaises(AssertionError):a.check(job,data,0)
        ids=['required.history'];child=self.folder/'child-results.json';child.write_text(json.dumps(sample(ids)),encoding='utf-8')
        job={'kind':'history','result':str(self.folder/'result.json'),'expected':ids}
        report={'status':'PASS','ids':ids,'testsRun':1,'actualChildReport':str(child)};a.check(job,report,0)
        child.unlink()
        with self.assertRaisesRegex(AssertionError,'MISSING_HISTORY_CHILD'):a.check(job,report,0)
