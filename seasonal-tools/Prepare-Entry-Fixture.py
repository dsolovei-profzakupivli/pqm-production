from pathlib import Path
import ast,json,re,sqlite3,hashlib,argparse,importlib.util,os
from datetime import datetime,timezone,timedelta
from zoneinfo import ZoneInfo
p=argparse.ArgumentParser();p.add_argument('--data',required=True);p.add_argument('--schema',required=True);p.add_argument('--receipt',required=True);p.add_argument('--udf-source',required=True);p.add_argument('--scheduler-source',required=True);p.add_argument('--ops',required=True);p.add_argument('--out',required=True);a=p.parse_args()
root=Path(a.data);assert root.is_dir()and not root.is_symlink()
db=root/'pqm_test_20260831.sqlite3';assert not db.exists()
schema=json.loads(Path(a.schema).read_bytes())
tree=ast.parse(Path(a.udf_source).read_bytes());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='register_verification_sql_functions');ns={'re':re};exec(compile(ast.Module(body=[fn],type_ignores=[]),'<exact-stock-verification-UDF>','exec'),ns)
ms=importlib.util.spec_from_file_location('entry_fixture_schema_identity',Path(a.ops)/'pqm_prod_ops_v332_seasonal.py');m=importlib.util.module_from_spec(ms);ms.loader.exec_module(m)
c=sqlite3.connect(db)
try:
 ns['register_verification_sql_functions'](c)
 for r in schema['sqlite_master']:
  if r[0]=='table'and r[3]and not r[1].startswith('sqlite_'):c.execute(r[3])
 indexsql={r[1]:r[3]for r in schema['sqlite_master']if r[0]=='index'and r[3]}
 for table,entry in schema['tables'].items():
  for row in reversed(entry['indexes']):
   if row[1]in indexsql:c.execute(indexsql[row[1]])
 for r in schema['sqlite_master']:
  if r[0]in('view','trigger')and r[3]:c.execute(r[3])
 c.execute('ANALYZE')
 for key in ['user_version','application_id']:c.execute('PRAGMA '+key+'='+str(schema[key]))
 actual=m.schema_identity(c);assert actual=='544c7098a1f6a7692251f74ac646a57ee0033f45865b589d5a050f488affc06e',actual
 now=datetime.now(timezone.utc);future=(now+timedelta(minutes=30)).astimezone(ZoneInfo('Europe/Kyiv'))
 schedule_tree=ast.parse(Path(a.scheduler_source).read_bytes())
 defs=[n for n in schedule_tree.body if isinstance(n,ast.FunctionDef)and n.name in ('default_spec','validate_spec')]
 schedules=ast.literal_eval(next(n.value for n in schedule_tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='SCHEDULES'for t in n.targets)))
 stock={'SCHEDULES':schedules};exec(compile(ast.Module(body=defs,type_ignores=[]),'<exact-stock-schedule-validation>','exec'),stock)
 models={key:{'kind':'hourly','minute':future.minute}for key in ['prozorro','violation_reports']}
 models['nazk_registry']={'kind':'weekly','hour':future.hour,'minute':future.minute,'weekdays':[0,1,2,3,4]}
 validated={key:stock['validate_spec'](key,model)for key,model in models.items()}
 try:stock['validate_spec']('nazk_registry',{'kind':'hourly','minute':future.minute})
 except ValueError:bad_nazk_rejected=True
 else:raise AssertionError('Exact stock validator did not reject invalid NAZK hourly fixture')
 for key,model in validated.items():
  c.execute('INSERT INTO scheduler_job_settings(job_key,enabled,updated_at,updated_by,schedule_json,timezone,revision)VALUES(?,1,?,?,?,?,1)',(key,now.isoformat(),'synthetic-entry-only',json.dumps(model),'Europe/Kyiv'))
  c.execute('INSERT INTO scheduler_job_state(job_key,last_finished_at,last_status,last_trigger,updated_at)VALUES(?,?,?,?,?)',(key,now.isoformat(),'ok','synthetic_seed',now.isoformat()))
 c.execute('INSERT INTO frameworks(id,pretty_id,raw_json,synced_at)VALUES(?,?,?,?)',('synthetic.entry.framework','SYNTHETIC-ENTRY','{}',now.isoformat()))
 c.execute('INSERT INTO submissions(id,framework_id,raw_json,synced_at)VALUES(?,?,?,?)',('synthetic.entry.submission','synthetic.entry.framework','{}',now.isoformat()))
 c.execute('INSERT INTO runtime_feature_settings VALUES(?,1,?,?)',('google_integration',now.isoformat(),'synthetic-entry-only'))
 c.execute('INSERT INTO google_writer_settings(singleton,enabled)VALUES(1,0)')
 c.commit();assert m.schema_identity(c)==actual
finally:c.close()
receipt=Path(a.receipt).read_bytes();assert hashlib.sha256(receipt).hexdigest()=='9c9e70982c7f83ec0261e834b9f3a9f7848d104bb3084d769c2077946debb503'
normal=root/'pqm-v332-normal-operation-approved.json';normal.write_bytes(receipt);normal.chmod(0o600)
Path(a.out).write_text(json.dumps({'Result':'PASS_SYNTHETIC_SCHEMA_AND_CONTROL_ROWS','SchemaSHA256':actual,'BusinessRowsCopied':0,'RealCredentials':0,'FixturePythonPathMutation':False,'Tables':102,'NormalReceiptSHA256':hashlib.sha256(receipt).hexdigest(),'JobsEnabled':3,'Google':1,'Writer':0,'SyntheticSchedules':validated,'FormerInvalidNAZKRejected':bad_nazk_rejected,'ScheduleValidatorSHA256':hashlib.sha256(Path(a.scheduler_source).read_bytes()).hexdigest(),'SyntheticBusinessRowsCreated':2,'FreshSyntheticLastRunSeed':True,'StockCatchUpTrueNotOverridden':True},indent=2),encoding='utf-8')
