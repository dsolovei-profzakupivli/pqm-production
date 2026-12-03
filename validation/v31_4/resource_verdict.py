"""Additive V31.4 setup proof plus every unchanged V31.3.2 resource assertion."""
import argparse,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from validation.v3132_evidence import strict_json,require
from validation.v3132_resource_verdict import evaluate

def verify_setup(folder,context):
 from edr_cache_contract import PLAN
 from edr_cache_migration import DOMAINS
 p=strict_json((folder/'v314-setup.json').read_text(encoding='utf8'))
 require(p['version']=='v314-resource-setup-v1' and p['identity_id']==context['id'] and p['scenario']==context['scenario'],'V31.4 setup identity mismatch')
 require(p['pid']==context['namespace_pid'],'V31.4 setup server process mismatch')
 require(p['trigger_count']==46 and p['table_count']==1 and p['object_count']==47,'V31.4 setup objects incomplete')
 require(p['object_manifest']==PLAN['object_manifest'] and p['source_schema_sha256']==PLAN['source_schema_sha256'],'V31.4 setup schema mismatch')
 require(p['guarded_install'] is True and p['native_check'] is True,'V31.4 native migration missing')
 require(set(p['domains'])==set(DOMAINS) and all(type(v) is int and v>=0 for v in p['domains'].values()),'V31.4 domains incomplete')
 require(isinstance(p['epoch'],str) and len(p['epoch'])==32 and not set(p['epoch'])-set('0123456789abcdef'),'V31.4 epoch invalid')
 events=strict_json((folder/'scenarios.json').read_text(encoding='utf8'))
 require(0<p['begin_ns']<=p['end_ns']<min(e['started_ns'] for e in events),'V31.4 setup not before workload')
 return p

def main():
 p=argparse.ArgumentParser();p.add_argument('--output',required=True,type=Path)
 for key in ['group','expected-sha','expected-tree','run-id','run-attempt']:p.add_argument('--'+key,required=True)
 a=p.parse_args()
 try:
  from validation.v31_4.gate_workspace import validate_evidence,contract_digest
  native_gate=validate_evidence(a.output/'native-gate',contract_digest(ROOT),require_browser=True)
  ctx=strict_json(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT']);setup=verify_setup(a.output,ctx)
  result=evaluate(a.output,a.group,a.expected_sha,a.expected_tree,a.run_id,a.run_attempt,ctx)
  result['v314_setup']=setup
  result['native_gate']=native_gate
 except Exception as e:result={'verdict':'NO-GO','reason':str(e),'error_type':type(e).__name__}
 (a.output/'final-resource-verdict.json').write_text(json.dumps(result,indent=2),encoding='utf8');print(json.dumps(result))
 return 0 if result['verdict']=='GO' else 1
if __name__=='__main__':raise SystemExit(main())
