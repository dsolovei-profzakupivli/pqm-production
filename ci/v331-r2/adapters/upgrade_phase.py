"""Own representative historical rows, no hand-created V33 schema."""
from pathlib import Path
import hashlib,json,logging,os,socket,sqlite3,sys
source,db_path,mode,out,phase=sys.argv[1:6]
R=Path(os.environ['PQM_V330_R2_RUN_HOME']).resolve();SOURCE=Path(source).resolve();DB=Path(db_path).resolve();OUT=Path(out).resolve()
owned=any(Path(json.loads(p.read_bytes())['database']).resolve()==DB for p in (R/'evidence').glob('upgrade-owner-*.json'))
assert owned and OUT.is_relative_to(R/'evidence')
for key in list(os.environ):
 if key.startswith(('PQM_','RENDER','GOOGLE_'))or key=='NODE_OPTIONS':os.environ.pop(key,None)
sys.path.insert(0,str(SOURCE));sys.dont_write_bytecode=True
if mode=='sandbox':
 import sandbox_runtime
 os.environ.update(sandbox_runtime.POLICY)
 os.environ['PQM_SANDBOX_LOCAL_FIXTURE']='1'
else:os.environ.update(PQM_ENV='web',PQM_SANDBOX='0',PQM_SAFE_MODE='1',PQM_AUTH_ENABLED='1')
os.environ.update(PQM_DATA_DIR=str(DB.parent),PQM_DB_PATH=str(DB),PQM_LOG_DIR=str(DB.parent/'logs'),PQM_RELEASE_SCHEMA_ONLY='1',PQM_DISABLE_BACKGROUND_JOBS='1',PQM_ENABLE_SCHEDULER='0',PQM_ENABLE_GOOGLE='0',PQM_ENABLE_BROWSER='0',PQM_ENABLE_BIDS_UPDATE='0',PQM_BIDS_MODE='disabled')
def deny(*args,**kwargs):raise RuntimeError('OWN_UPGRADE_EXTERNAL_NETWORK_DENIED')
socket.socket.connect=deny
import server as S
TABLES=['frameworks','submissions','qualifications','registry_contracts','application_fields','supplier_managers','supplier_nazk_checks','supplier_nazk_check_documents','supplier_nazk_check_evidence','supplier_nazk_check_events','operational_tasks','operational_task_events','reference_sync_state','authorized_officers','supplier_manual_classifications','supplier_manual_classification_events','nazk_v33_proofs','nazk_v33_facts','google_writer_runs','supplier_edr_verification_events']
def snapshot():
 with S.db()as con:
  schema={r['name']:r['sql']for r in con.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY name")}
  tables={r[0]for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  return {'schema':schema,'columns':{t:[tuple(r)for r in con.execute('PRAGMA table_info("'+t+'")')]for t in tables},
   'rows':{t:[dict(r)for r in con.execute('SELECT * FROM "'+t+'" ORDER BY rowid')]for t in TABLES if t in tables},
   'integrity':[tuple(r)for r in con.execute('PRAGMA integrity_check')],'foreignKeys':[tuple(r)for r in con.execute('PRAGMA foreign_key_check')]}
if phase=='rollback-probe':
 # Read/initialize old code against the upgraded additive schema, in this own DB only.
 # This probe is compatibility evidence, never authorization to roll back.
 try:
  before=snapshot();S.init_db();S.init_reference_tables(S.DB_PATH);after=snapshot()
  compatible=all(all(all(new.get(k)==val for k,val in row.items())for row,new in zip(rows,after['rows'].get(t,[])))and len(rows)==len(after['rows'].get(t,[]))for t,rows in before['rows'].items())
  report={'status':'PASS'if compatible else'ROLLBACK_DATA_DIFFERENCE','rowsPreserved':compatible,'integrity':after['integrity'],'foreignKeys':after['foreignKeys']}
 except Exception as exc:report={'status':'ROLLBACK_INCOMPATIBLE','type':type(exc).__name__,'error':str(exc)}
 OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(json.dumps(report));raise SystemExit(0)
before=snapshot()if phase!='historical'else None
S.init_db();S.init_reference_tables(S.DB_PATH)
if phase=='historical':
 with S.db()as con:
  def insert(table,**values):
   cols={r[1]for r in con.execute('PRAGMA table_info("'+table+'")')}
   values={k:v for k,v in values.items()if k in cols}
   con.execute('INSERT INTO "'+table+'"('+','.join(values)+')VALUES('+','.join('?'for _ in values)+')',list(values.values()))
  stamp='2026-12-01T10:00:00+02:00';code='88000001'
  insert('authorized_officers',id=880,full_name='OWN old UO',role='УО',active=1,created_at=stamp,updated_at=stamp)
  insert('frameworks',id='r2-historical',pretty_id='OWN-HISTORICAL',status='active',raw_json='{}',synced_at=stamp)
  insert('submissions',id='r2-old-submission',framework_id='r2-historical',qualification_id='r2-old-q',supplier_code=code,supplier_name='OWN historical supplier',raw_json=json.dumps({'tenderers':[{'identifier':{'id':code},'legalForm':'legal_entity','address':{'countryCode':'UA'}}]}),documents_json='[]',synced_at=stamp,date_published=stamp)
  insert('qualifications',id='r2-old-q',framework_id='r2-historical',submission_id='r2-old-submission',status='active',raw_json='{}',synced_at=stamp)
  insert('registry_contracts',id='r2-old-rc',framework_id='r2-historical',qualification_id='r2-old-q',supplier_code=code,status='active',raw_json='{}',synced_at=stamp)
  insert('application_fields',submission_id='r2-old-submission',manager_name='Історичний Іван Іванович',updated_at=stamp)
  for mid,current in [(880,0),(881,1)]:
   insert('supplier_managers',id=mid,supplier_code=code,manager_name='Історичний Іван Іванович',normalized_name='історичний іван іванович',manager_tax_id='1234567890',manager_tax_id_verified_at=stamp,manager_tax_id_verified_by='own.old.officer',is_current=current,valid_from=stamp,valid_to=stamp if not current else None,created_at=stamp,updated_at=stamp,source='OWN historical')
   cid=mid
   insert('supplier_nazk_checks',id=cid,supplier_code=code,manager_id=mid,manager_name='Історичний Іван Іванович',person_tax_id='1234567890',workflow_status='waiting_response'if current else'completed',result=None if current else'refuted',started_at=stamp,created_at=stamp,created_by='own.old.officer',updated_at=stamp,updated_by='own.old.officer',completed_at=None if current else stamp,result_at=None if current else stamp,result_by=''if current else'own.old.officer')
   insert('supplier_nazk_check_documents',check_id=cid,document_type='qualification_certificate',document_date='2026-11-20',title='OWN original document',url='https://example.invalid/historical',source='qualification',created_at=stamp,created_by='own.old.officer')
   insert('supplier_nazk_check_evidence',check_id=cid,source='supplier',evidence_date='2026-11-20',document_number='OWN-17',short_summary='KEEP',evidence_url='https://example.invalid/historical',information_result='neutral',recorded_at=stamp,recorded_by='own.old.officer',post_close=0)
   insert('operational_tasks',id='r2-old-task-'+str(mid),task_key='r2-old-key-'+str(mid),task_type='nazk_check',supplier_code=code,status='in_progress'if current else'completed',priority='high',created_at=stamp,updated_at=stamp,source_context=json.dumps({'nazk_check_id':cid}),document_context='{}')
  insert('reference_sync_state',source='r2-owned-witness',status='idle',message='KEEP EXACTLY',row_count=17)
  insert('reference_sync_state',source='r2-sync-history',status='success',message='OWN prior successful sync',row_count=19,updated_at=stamp,last_success_at=stamp)
  tables={r[0]for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'supplier_manual_classifications'in tables:
   insert('supplier_manual_classifications',supplier_code=code,subject_type='legal_entity',residency='UA',google_group='legal_other',revision=1,is_active=1,changed_by='own.old.officer',changed_officer_id=880,changed_officer_name='OWN old UO',changed_at=stamp,prior_value_json='{}')
   insert('supplier_manual_classification_events',supplier_code=code,revision=1,action='set',old_value_json='{}',new_value_json=json.dumps({'subject_type':'legal_entity','residency':'UA','google_group':'legal_other'}),changed_by='own.old.officer',changed_officer_id=880,changed_officer_name='OWN old UO',changed_at=stamp)
  if 'google_writer_runs'in tables:
   for i,status in enumerate(('pending','partial','outcome_unknown')):
    insert('google_writer_runs',request_id='OWN-HISTORICAL-'+str(i),environment='SANDBOX',trigger='manual',actor='own.old.officer',revision=1,started_at=stamp,status=status,result_json=json.dumps({'KEEP':status}))
  if 'nazk_v33_proofs'in tables:
   insert('nazk_v33_facts',check_id=880,source_id='old-fact',payload_json='{"source_id":"old-fact","sentence_date":"2025-01-01"}',fingerprint='KEEP-OLD-FACT')
   insert('nazk_v33_proofs',check_id=880,supplier_code=code,manager_id=880,person_name='історичний іван іванович',tax_id='1234567890',kind='certificate',certificate_date='2026-11-20',source_id='',fingerprint='',document_url='https://example.invalid/historical',actor='own.old.officer',created_at=stamp,comment='KEEP original proof')
after=snapshot()
assert after['integrity']==[('ok',)]and not after['foreignKeys'],after['foreignKeys']
if before:
 for t,rows in before['rows'].items():
  assert len(after['rows'].get(t,[]))==len(rows),(t,'row count changed')
  for old,new in zip(rows,after['rows'][t]):
   assert all(new.get(k)==val for k,val in old.items()),(t,old,new)
if phase=='idempotence':assert before==after
if phase!='historical':
 import nazk_v33 as v
 with S.db()as con:v.require_ready(con)
report={'status':'PASS','mode':mode,'phase':phase,'source':str(SOURCE),'manualV33SchemaCalls':False,'before':before,'after':after,
 'addedObjects':sorted(set(after['schema'])-set(before['schema']))if before else[],
 'serverSHA256':hashlib.sha256((SOURCE/'server.py').read_bytes()).hexdigest()}
OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8');print(mode,phase,'PASS');logging.shutdown()
