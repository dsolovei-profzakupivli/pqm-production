"""Versioned replacement of exactly one owner-retired integration assertion."""
from pathlib import Path
import collections,copy,hashlib,json,os,subprocess,sys,unittest
from validation.v330_gate_core import flatten,inventory
ROOT=Path(__file__).resolve().parents[1]
OLD='test_supplier_classification_http.SupplierClassificationHttpTests.test_13_preserves_existing_integration_semantics_after_manual_override'
NEW='test_v330_classification_integration_v2.ManualPriorityIntegrationV330.test_manual_priority_full_registry_csv_google_and_audit_both_modes'
GUARDS=('test_actual_complete_result_passes','test_changed_independent_route_fails',
 'test_missing_actual_outcome_fails','test_missing_current_id_fails','test_missing_mapping_fails',
 'test_missing_or_duplicate_replacement_slot_fails','test_skip_with_exit_zero_is_not_pass',
 'test_valid_current_routing_and_all_previous_routes','test_wrong_actual_id_or_child_exit_fails',
 'test_zero_executed_tests_fail')

def inputs():
    return tuple(json.loads((ROOT/'validation'/name).read_bytes()) for name in
        ('v330_gate_mapping_v2.json','v330_gate_current_ids_v2.json','v330_gate_prior_ids.json'))

def validate(mapping=None,current=None,prior=None):
    defaults=inputs()
    mapping,current,prior=[defaults[i]if value is None else value for i,value in enumerate((mapping,current,prior))]
    base=json.loads((ROOT/'validation/v330_gate_mapping.json').read_bytes())
    raw=(ROOT/'validation/v330_gate_prior_ids.json').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==mapping['priorIdsSha256'],'PRIOR_PIN'
    assert collections.Counter(prior['ids'])[OLD]==1 and len(prior['ids'])==2565,'PRIOR_COUNT'
    assert set(mapping['slots'])==set(base['slots'])|{OLD},'ROUTING_LOSS'
    for key,entry in base['slots'].items():assert mapping['slots'][key]==entry,('UNRELATED_ROUTE_CHANGED',key)
    assert mapping['slots'][OLD]['target']==NEW and mapping['slots'][OLD]['expectedCount']==1,'REPLACEMENT_LOST'
    assert mapping['slots'][OLD]['kind']=='current:owner-approved-manual-priority','WRONG_CONTRACT_KIND'
    assert mapping['unchangedUnresolved']==[x for x in base['unchangedUnresolved']if x!=OLD],'UNRELATED_FAIL_SUPPRESSED'
    assert mapping['fixtureRepairs']==base['fixtureRepairs'],'FIXTURE_ROUTE_CHANGED'
    current_ids=[]
    for spec in current.values():
        assert spec['expectedCount']==len(spec['ids']) and spec['ids'],'CURRENT_COUNT'
        current_ids.extend(spec['ids'])
    assert collections.Counter(current_ids)[NEW]==1,'MANDATORY_CURRENT_REPLACEMENT_MISSING'
    baseline=json.loads((ROOT/'validation/v330_gate_current_ids.json').read_bytes())
    for module,spec in baseline.items():assert current.get(module)==spec,('PRIOR_CURRENT_LOST',module)
    assert set(current)==set(baseline)|{'test_v330_classification_integration_v2','v330_gate_classification_checks_v2'},'CURRENT_MODULE_LOSS'
    guards=current['v330_gate_classification_checks_v2']
    required=['v330_gate_classification_checks_v2.ClassificationRouting.'+method for method in GUARDS]
    assert guards['ids']==required and guards['expectedCount']==10,'MANDATORY_GUARD_LOSS'
    assert len(current_ids)==119,'CURRENT_TOTAL_MISMATCH'
    # Previous slots (e.g. layout) are mandatory child targets in the full
    # 2565-instance regression, not necessarily duplicated in the 108-case
    # standalone current catalog. Their exact mappings remain pinned above.
    return mapping,current,prior

def checked_result(data,expected,exit_code):
    assert exit_code==0 and data.get('status')=='PASS','CHILD_FAILED'
    assert expected and data.get('testsRun')==len(expected) and data.get('complete') is True,'EXECUTION_LOSS'
    for key in ('expectedIds','collectedIds'):assert collections.Counter(data.get(key,[]))==collections.Counter(expected),'CASE_INVENTORY_MISMATCH'
    rows=data.get('outcomes',[])
    assert collections.Counter(x['id']for x in rows)==collections.Counter(expected),'OUTCOME_LOSS'
    assert all(x['status']=='PASS'for x in rows),'NONPASS_OUTCOME'

def replace_slot(suite,work):
    cases=[case for case in flatten(suite)if case.id()==OLD]
    assert len(cases)==1,'REPLACEMENT_SLOT_MISSING_OR_DUPLICATE'
    case=cases[0]
    def execute():
        out=work/'manual-priority-current-v2.json'
        # Prevent a previous success receipt from surviving a failed child launch.
        out.unlink(missing_ok=True)
        env=os.environ.copy();env['PQM_V330_CLASSIFICATION_TRACE']=str(work/'manual-priority-trace-v2.json')
        proc=subprocess.run([sys.executable,'-X','utf8','-B',str(ROOT/'validation/v330_gate_case.py'),NEW,str(out)],
                            cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=240)
        (work/'manual-priority-child-v2.log').write_text(proc.stdout+proc.stderr,encoding='utf-8')
        case.assertTrue(out.is_file(),proc.stderr[-3000:])
        checked_result(json.loads(out.read_bytes()),[NEW],proc.returncode)
    setattr(case,case._testMethodName,execute)
    return suite

def route(suite):
    mapping,current,prior=validate();inventory(suite,prior['ids'])
    from validation.v330_gate_routes import route as previous
    suite=previous(suite)
    work=Path(os.environ['PQM_V330_GATE_OUTPUT']).resolve()
    suite=replace_slot(suite,work);inventory(suite,prior['ids'])
    receipt={'schema':2,'expectedPriorCount':2565,'actualCount':len(list(flatten(suite))),
      'mapped':mapping['slots'],'unresolvedUnchanged':mapping['unchangedUnresolved'],
      'fixtureRepairs':mapping['fixtureRepairs'],'approvedReplacement':{'from':OLD,'to':NEW},
      'mandatoryCurrentCases':sum(len(x['ids'])for x in current.values()),'historicalAssertionsChanged':False}
    (work/'routing-v2.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    return suite
