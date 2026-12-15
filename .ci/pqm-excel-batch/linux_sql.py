"""Actual synthetic export/card scenario, with failure-safe service observation."""
from pathlib import Path
import argparse,ast,copy,importlib,io,json,os,sqlite3,sys,traceback,types,zipfile
from contextlib import closing
from unittest.mock import patch
import portable,evidence
from sql_observer import Observer,card_criterion

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--environment',choices=['sandbox','production'],required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--default-diagnostic',action='store_true');p.add_argument('--continue-warm-proof',action='store_true');a=p.parse_args()
 if a.default_diagnostic and a.continue_warm_proof:p.error('Continuation cannot mask diagnostic-only FAIL')
 if a.default_diagnostic and a.environment!='production':p.error('default diagnostic is Production only')
 root=a.root.resolve(strict=True);out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
 record={'status':'FAIL','criteria':[],'onlySyntheticData':True,'defaultDiagnosticOnly':a.default_diagnostic,'warmProofContinuation':a.continue_warm_proof};started=False;observer=None;observations=[]
 expected=evidence.policies(a.environment)[1]['SQLCriteriaIDs']
 def persist():
  record['NOT_RUN']=[n for n in expected if n not in {v['id']for v in record['criteria']}]
  portable.dump(out/'exports-and-sql.json',observations)
  portable.dump(out/'diagnostics.json',observer.payload()if observer else {'schema':1,'events':[],'error':'scenario not initialized','provenance':record.get('provenance')})
  portable.dump(out/'results.json',record)
 def check(value,name,**details):
  record['criteria'].append({'id':name,'status':'PASS'if value else'FAIL',**details});persist()
  if not value:
   if a.continue_warm_proof and name in {'warm-proof-no-global-validation-'+m for m in evidence.execution_contract()['SQLModes']}:return
   raise AssertionError(name)
 try:
  product=portable.verify_product(root,a.environment);record['provenance']=evidence.provenance(a.environment,product,'container',root,command='sql');sys.dont_write_bytecode=True;sys.path.insert(0,str(root));os.environ.update(PQM_CLASSIFICATION_TEST_ENVIRONMENT=a.environment,PQM_TEST_SERVER_PYTHON=sys.executable)
  from test_supplier_classification_http import SupplierClassificationHttpTests as Fixture
  Fixture.setUpClass();started=True;os.environ.update(Fixture.env)
  import server,supplier_classification as sc,admission_resolver as ar,supplier_selection as selection,supplier_xlsx
  check(Path(server.DB_PATH).resolve()==Fixture.dbpath.resolve(),'owned-synthetic-db')
  raw=(portable.HERE/'inputs'/f'{a.environment}-previous-admission.py').read_bytes();oracle=types.ModuleType('pinned_admission_oracle');exec(compile(raw,'<pinned canonical admission>','exec'),oracle.__dict__)
  observer=Observer(sc,record['provenance']);current=ar.current_admissions;export_rows=selection.export_rows;last=[];rendered=[];workbook=supplier_xlsx.workbook
  def observe_rows(*args,**kwargs):
   value=export_rows(*args,**kwargs);last.append(value);return value
  def xml(data):
   with zipfile.ZipFile(io.BytesIO(data))as z:return{n:z.read(n)for n in sorted(z.namelist())if n.endswith(('.xml','.rels'))}
  policy=evidence.execution_contract();modes=policy['SQLModes']
  def observe_workbook(*args,**kwargs):
   previous=sys.getprofile()
   def observe(frame,event,value):
    if frame.f_code is workbook.__code__ and event=='return'and value is not None:
     local=frame.f_locals;rendered.append({'rows':copy.deepcopy(local['ordered']),'serialization':{k:(list(local[k])if isinstance(local[k],tuple)else local[k])for k in evidence.exporter_options(a.environment,mode)}})
    if previous:previous(frame,event,value)
   sys.setprofile(observe)
   try:return workbook(*args,**kwargs)
   finally:sys.setprofile(previous)
  with observer.installed(),patch.object(selection,'export_rows',observe_rows),patch.object(supplier_xlsx,'workbook',observe_workbook):
   observer.phase='primer';con=sqlite3.connect(Fixture.dbpath);con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON')
   record.update(python=sys.version,sqlite=sqlite3.sqlite_version,sqliteSourceID=con.execute('SELECT sqlite_source_id()').fetchone()[0],indexes={t:[list(r)for r in con.execute('PRAGMA index_list('+t+')')]for t in ['submissions','qualifications']})
   codes=[r[0]for r in con.execute('SELECT DISTINCT supplier_code FROM submissions ORDER BY supplier_code')];check('00135390'in codes and'0012345678'in codes and'DE-0009'in codes,'literal-identifiers-leading-zeroes',codes=codes)
   before=oracle.admission_events(con,codes);after=ar.admission_events(con,codes);canonical=lambda rows:sorted(json.dumps(v,ensure_ascii=False,sort_keys=True)for v in rows)
   check(canonical(before)==canonical(after),'complete-admission-evidence-provenance');portable.dump(out/'admission-evidence.json',{'oracle':before,'candidate':after})
   observer.checkpoint('before-primer');sc.build_index(con);observer.checkpoint('after-primer-before-close');con.close();observer.checkpoint('primer-closed');persist()
   for mode,params in modes.items():
    outcomes={}
    for label,function in [('oracle',oracle.current_admissions),('candidate',current)]:
     observer.phase=mode+'-'+label;observer.checkpoint('before-export');last.clear();rendered.clear()
     with patch.object(ar,'current_admissions',function):data=server.supplier_registry_excel(params)
     observer.checkpoint('after-export');(out/f'{mode}-{label}.xlsx').write_bytes(data);parts=xml(data)
     phase=observer.phase;events=observer.phase_events(phase);outcomes[label]={'parts':parts,'rows':rendered[0]['rows']if rendered else [],'serialization':rendered[0]['serialization']if rendered else {},**observer.counts(phase),'queries':[v['sql']for v in events if v['kind']=='sql']}
     check(bool(last)and bool(last[-1])and len(rendered)==1 and rendered[0]['serialization']==evidence.exporter_options(a.environment,mode),'actual-export-rows-'+mode+'-'+label)
    candidate=outcomes['candidate'];observation={'mode':mode,'parameters':params,'executionID':record['provenance']['executionID'],'serialization':candidate['serialization'],'rows':candidate['rows'],'oracleRows':outcomes['oracle']['rows'],'XMLParts':{n:portable.sha(v)for n,v in candidate['parts'].items()},'oracleXMLParts':{n:portable.sha(v)for n,v in outcomes['oracle']['parts'].items()},'globalPrimary':candidate['globalPrimary'],'SQL':candidate['queries'],'plans':[],'planBindings':[]};observations.append(observation);persist()
    check(outcomes['oracle']['parts']==candidate['parts'],'all-xml-parts-rels-'+mode);check(outcomes['oracle']['rows']==candidate['rows'],'ordered-excel-rows-'+mode)
    check(candidate['globalPrimary']==0,'warm-proof-no-global-validation-'+mode,observedGlobalPrimary=candidate['globalPrimary'],pureClassify=candidate['pureClassify'])
    plans=[];bindings=[]
    for index,q in enumerate(candidate['queries']):
     if 'FROM submissions s CROSS JOIN qualifications q'in q:
      explain='EXPLAIN QUERY PLAN '+q
      with closing(observer._real_connect(Fixture.dbpath))as c:plan=[list(r)for r in c.execute(explain)]
      plans.append(plan);bindings.append({'mode':mode,'parameters':params,'executionID':record['provenance']['executionID'],'traceIndex':index,'sql':q,'sqlSHA256':portable.sha(q.encode()),'explainSQL':explain,'plan':plan})
    observation.update(plans=plans,planBindings=bindings)
    check(bool(plans)and all('SEARCH s USING INDEX ix_submissions_supplier'in plan[0][3]and any('SEARCH q USING INDEX sqlite_autoindex_qualifications_1 (id=?)'in r[3]for r in plan[1:])for plan in plans),'supplier-first-qualification-pk-'+mode,plans=plans,bindings=bindings)
    if a.default_diagnostic:break
   if not a.default_diagnostic:
    observer.phase='service-write'
    with closing(observer._real_connect(Fixture.dbpath))as writer:
     writer.execute("UPDATE auth_users SET last_seen_at='synthetic-linux-service-write'WHERE username='fixture.admin'");writer.commit()
    last.clear();rendered.clear();server.supplier_registry_excel(modes['filtered']);check(observer.counts(observer.phase)['globalPrimary']==1,'service-write-required-single-validation',observedGlobalPrimary=observer.counts(observer.phase)['globalPrimary'])
    sc._CACHE['records'].clear();sc._CACHE.pop('batch',None);observer.phase='cold-card';profile=server.supplier_profile('00135390')
    check(profile['code']=='00135390'and'supplier_classification'in profile,'actual-card-classification')
    analysis=card_criterion(observer.phase_events('cold-card'));check(analysis['allowed'],'cold-card-no-global-classification-ranking',analysis=analysis)
   check(any(c['id'].startswith('supplier-first-qualification-pk-')for c in record['criteria']),'actual-linux-plan-observed')
   source=ast.parse((root/'server.py').read_bytes());fn=next(n for n in source.body if isinstance(n,ast.FunctionDef)and n.name=='supplier_registry_excel')
   check(any(isinstance(n,ast.BinOp)and isinstance(n.op,ast.Add)and isinstance(n.right,ast.Constant)and n.right.value==120 for n in ast.walk(fn))and any(isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='set_progress_handler'and isinstance(n.args[-1],ast.Constant)and n.args[-1].value==10000 for n in ast.walk(fn)),'deadline-120-interval-10000',seconds=120,interval=10000)
   if a.default_diagnostic:record['status']='DIAGNOSTIC_ONLY'
   else:
    rows=record['criteria'];ids=[r['id']for r in rows]
    if len(ids)!=len(set(ids))or set(ids)!=set(expected):raise AssertionError('incomplete/duplicate SQL criteria')
    record['status']='FAIL'if any(r['status']!='PASS'for r in rows)else'PASS'
 except BaseException:record['error']=traceback.format_exc();traceback.print_exc()
 finally:
  # Persist all actual observations BEFORE fixture teardown (including early FAIL).
  try:
   if observer and started:observer.close_remaining();observer.plans(Fixture.dbpath,connection_factory=getattr(server,'db',None))
  except BaseException:record['diagnosticError']=traceback.format_exc();record['status']='FAIL'
  finally:persist()
  if started:
   try:Fixture.tearDownClass()
   except BaseException:record['cleanupError']=traceback.format_exc();record['status']='FAIL';persist()
  print('SQL_PREFLIGHT_RESULT='+json.dumps(record,sort_keys=True),flush=True)
 return 0 if record['status']in {'PASS','DIAGNOSTIC_ONLY'}else 1
if __name__=='__main__':raise SystemExit(main())
