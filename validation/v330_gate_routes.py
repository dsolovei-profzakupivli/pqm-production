"""Explicit V33 routing; no blanket FAIL suppression, pins never rewritten."""
import hashlib,json,os,subprocess,sys,unittest
from pathlib import Path
from unittest.mock import patch
from validation.v330_gate_core import flatten,inventory
ROOT=Path(__file__).resolve().parents[1]

def route(suite):
    spec=json.loads((ROOT/'validation/v330_gate_mapping.json').read_bytes())
    raw=(ROOT/'validation/v330_gate_prior_ids.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==spec['priorIdsSha256']
    required=json.loads(raw)['ids'];inventory(suite,required)
    work=Path(os.environ['PQM_V330_GATE_OUTPUT']).resolve();work.mkdir(parents=True,exist_ok=True)
    sources=list(flatten(suite));seen=[]
    import validation.v330_gate_fixtures as fixtures
    classes=set()
    for case in sources:
        old=case.id();module=sys.modules[case.__class__.__module__]
        if case.__class__.__module__.rsplit('.',1)[-1]=='test_manual_operation_interlock' and case.__class__ not in classes:
            classes.add(case.__class__);case.__class__.setUp=fixtures.manual_schema_setup(case.__class__.setUp)
        if old in spec['slots']:
            entry=spec['slots'][old];seen.append(old)
            def execute(self=case,old=old,entry=entry):
                out=work/('slot-'+hashlib.sha256(old.encode()).hexdigest()[:16]+'.json')
                if entry['kind'].startswith('historical:'):
                    cmd=[sys.executable,'-X','utf8','-B',str(ROOT/'validation/v330_gate_history_case.py'),entry['kind'].split(':')[1],entry['target'],str(out)]
                else:cmd=[sys.executable,'-X','utf8','-B',str(ROOT/'validation/v330_gate_case.py'),entry['target'],str(out)]
                proc=subprocess.run(cmd,cwd=ROOT,env=os.environ.copy(),capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=240)
                self.assertTrue(out.is_file(),proc.stderr[-2000:]);result=json.loads(out.read_bytes())
                self.assertEqual(result.get('testsRun'),entry['expectedCount'],result)
                self.assertEqual(result.get('expectedIds'),[entry['target']],result)
                self.assertTrue(result.get('complete'),result)
                self.assertEqual(proc.returncode,0,proc.stderr[-4000:]);self.assertEqual(result['status'],'PASS',result)
                self.assertEqual([x['status'] for x in result['outcomes']],['PASS'])
            setattr(case,case._testMethodName,execute)
        elif old=='validation.v329_completed_test_release_gate_infrastructure.ReleaseGateInfrastructureTests.test_c246_snapshot_materialization_fails_closed_on_missing_commit_and_bad_pins':
            original=case.run;native=module.subprocess.run
            from validation.v330_gate_git_fixture import wrapper
            scoped=wrapper(native)
            def git_result(result=None,original=original,module=module,scoped=scoped):
                with patch.object(module.subprocess,'run',side_effect=scoped):
                    return original(result)
            case.run=git_result
        elif old in ('test_history_ui_alignment.HistoryAlignmentJsTests.test_history_interactions_and_shared_drag','validation.v329_completed_test_supplier_filter_excel.SupplierFilterExcelTests.test_framework_search_discards_stale_success_and_error_without_sync'):
            original=case.run;native=module.subprocess.run
            def vm_result(result=None,original=original,module=module,native=native):
                with patch.object(module.subprocess,'run',side_effect=lambda args,*a,**kw:fixtures.vm_run(native,args,*a,**kw)):
                    return original(result)
            case.run=vm_result
    assert set(seen)==set(spec['slots']),set(spec['slots'])-set(seen)
    inventory(suite,required)
    (work/'routing.json').write_text(json.dumps({'expectedPriorCount':len(required),'actualCount':len(sources),'mapped':spec['slots'],'unresolvedUnchanged':spec['unchangedUnresolved'],'fixtureRepairs':spec['fixtureRepairs']},ensure_ascii=False,indent=2),encoding='utf-8')
    return suite
