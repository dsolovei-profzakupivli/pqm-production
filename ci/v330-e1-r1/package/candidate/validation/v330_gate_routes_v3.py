"""Keep all v2 routes; restore independent OAuth assertions on exactly two UI slots."""
from pathlib import Path
import hashlib,json,os,subprocess,sys
from validation.v330_gate_core import flatten,inventory
from validation.v330_gate_accounting_v3 import actual,receipt_path
ROOT=Path(__file__).resolve().parents[1]
TARGET='v330_gate_oauth_v3.OAuthReader.test_current_reader_and_independent_oauth_security'
OAUTH=('test_google_oauth_hotfix.GoogleOAuthHotfixTests.test_ui_starts_in_loading_state_and_validates_callback_origin',
       'test_google_runtime.GoogleRuntimeTests.test_ui_starts_in_loading_state_and_validates_callback_origin')
def validate(current=None):
    from validation.v330_gate_routes_v2 import validate as old
    old();v2=json.loads((ROOT/'validation/v330_gate_mapping_v2.json').read_bytes())
    v3=json.loads((ROOT/'validation/v330_gate_mapping_v3.json').read_bytes())
    assert set(v2['slots'])==set(v3['slots'])and len(v3['slots'])==16,'ROUTING_LOSS'
    for key,value in v2['slots'].items():
        if key not in OAUTH:assert v3['slots'][key]==value,'INDEPENDENT_ROUTE_CHANGED'
        else:assert v3['slots'][key]['target']==TARGET and v3['slots'][key]['expectedCount']==1,'OAUTH_SECURITY_ROUTE_LOST'
    assert v3['priorIdsSha256']==v2['priorIdsSha256']and v3['fixtureRepairs']==v2['fixtureRepairs']and v3['unchangedUnresolved']==v2['unchangedUnresolved']
    current=json.loads((ROOT/'validation/v330_gate_current_ids_v3.json').read_bytes())if current is None else current
    baseline=json.loads((ROOT/'validation/v330_gate_current_ids_v2.json').read_bytes())
    for key,value in baseline.items():assert current.get(key)==value,'PRIOR_CURRENT_CONTRACT_LOST'
    assert set(current)==set(baseline)|{'v330_gate_oauth_v3','v330_gate_outer_checks_v3','v330_gate_artifact_checks_v3'},'MANDATORY_V3_MODULE_LOST'
    assert TARGET in current['v330_gate_oauth_v3']['ids'],'MANDATORY_OAUTH_TARGET_LOST'
    for spec in current.values():assert spec['expectedCount']==len(spec['ids'])and spec['ids'],'MANDATORY_CURRENT_COUNT_LOST'
    contract=json.loads((ROOT/'validation/v330_gate_contract_v3.json').read_bytes())
    assert sum(len(x['ids'])for x in current.values())==contract['currentCases'],'MANDATORY_CURRENT_TOTAL_LOST'
    return v3
def route(suite):
    spec=validate()
    from validation.v330_gate_routes_v2 import route as old
    suite=old(suite);work=Path(os.environ['PQM_V330_GATE_OUTPUT']).resolve()
    counts={name:0 for name in OAUTH}
    for case in flatten(suite):
        if case.id()not in counts:continue
        oldid=case.id();counts[oldid]+=1
        def execute(case=case,oldid=oldid):
            out=receipt_path(work,oldid);out.unlink(missing_ok=True)
            env=os.environ.copy();env['PQM_V330_JOB_HOME']=str(work/('oauth-state-'+hashlib.sha256(oldid.encode()).hexdigest()[:12]))
            cmd=[sys.executable,'-B',str(ROOT/'validation/v330_gate_child_v3.py'),'validation/v330_gate_case.py',TARGET,str(out)]
            proc=subprocess.run(cmd,cwd=ROOT,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=240)
            (work/('oauth-'+hashlib.sha256(oldid.encode()).hexdigest()[:12]+'.log')).write_text(proc.stdout+proc.stderr,encoding='utf-8')
            actual(json.loads(out.read_bytes()),[TARGET],proc.returncode)
        setattr(case,case._testMethodName,execute)
    assert all(n==1 for n in counts.values()),'OAUTH_SLOT_INVENTORY_LOSS'
    required=json.loads((ROOT/'validation/v330_gate_prior_ids.json').read_bytes())['ids'];inventory(suite,required)
    (work/'routing-v3.json').write_text(json.dumps({'schema':3,'mapped':spec['slots'],'actualCount':len(required),
      'expectedPriorCount':len(required),'unresolvedUnchanged':spec['unchangedUnresolved'],'oauthAssertionsRestored':True},ensure_ascii=False,indent=2),encoding='utf-8')
    return suite
