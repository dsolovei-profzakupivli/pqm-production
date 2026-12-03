"""V31.4 test-only adapter; reuse the unmodified accepted HTTP workload server."""
import json,os,runpy,sys,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))

def install_fixture(con,output):
 from edr_cache_contract import MIGRATION,PLAN
 from edr_cache_migration import DOMAINS,own_objects,TABLE
 from validation import v3132_evidence as evidence
 if con.in_transaction:raise ValueError('Fixture reset must commit before guarded install')
 before=time.monotonic_ns();installed=MIGRATION.install(con);checked=MIGRATION.check(con)
 if installed!=checked or len(own_objects(con))!=47 or PLAN['trigger_count']!=46:raise ValueError('V31.4 fixture schema incomplete')
 if len(checked[2])!=32 or set(checked[2])-set('0123456789abcdef'):raise ValueError('Invalid fixture epoch')
 counters=dict(zip(DOMAINS,checked[3:7]))
 if any(type(n) is not int or n<0 for n in counters.values()):raise ValueError('Invalid fixture domains')
 proof={'version':'v314-resource-setup-v1','identity_id':evidence.CONTEXT['id'],'scenario':evidence.CONTEXT['scenario'],
        'pid':os.getpid(),'begin_ns':before,'end_ns':time.monotonic_ns(),'epoch':checked[2],
        'trigger_count':46,'table_count':1,'object_count':47,'domains':counters,
        'source_schema_sha256':PLAN['source_schema_sha256'],'object_manifest':PLAN['object_manifest'],
        'guarded_install':True,'native_check':True}
 (output/'v314-setup.json').write_text(json.dumps(proof,sort_keys=True),encoding='utf8')
 return con

def main():
 output=Path(os.environ['PQM_RESOURCE_OUTPUT']);output.mkdir(parents=True,exist_ok=True)
 temp=output/'synthetic-data' if '--smoke' in sys.argv else Path('/tmp/pqm-v3132-synthetic')
 temp.mkdir(parents=True,exist_ok=True);os.environ['PQM_V311_TEMP']=str(temp)
 from validation import test_v313_exports as base
 reset=base.reset
 def fixture():return install_fixture(reset(),output)
 with patch.object(base,'reset',new=fixture):runpy.run_module('validation.v3132_resource_server',run_name='__main__')
if __name__=='__main__':main()
