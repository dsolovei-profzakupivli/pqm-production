"""Exact original V33.3 suites on the stock owned Linux fixture."""
from pathlib import Path
from collections import Counter
import hashlib,importlib.util,json,os,sys,unittest
import r2_runtime as R
mode,lane=sys.argv[1:3];out=Path(os.environ['PQM_V330_JOB_HOME'])
assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
f=R.fixture(mode);f.install_transport()
import test_v331r2_current as t
T=t.Current(methodName='runTest');T.setUpClass();S=t.S
mapping={r['path']:str(R.C/r['path'])for r in R.load(R.HERE/'source-identity.json')['productEntries']+R.load(R.HERE/'source-identity.json')['validationEntries']}
with S.db()as c:
 startup_t0=c.execute("SELECT COUNT(*)FROM runtime_feature_settings WHERE feature_key='edr_admission_time_v1'").fetchone()[0]
 assert startup_t0==0,'NO_AUTOMATIC_T0_ON_STARTUP'
 before=[tuple(r)for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m
 if name=='test_production_restoration_v333':
  # Exact versioned execution fixture treatment; frozen source bytes stay unchanged.
  import ast
  assert lane=='reg04to06' and mode in ('production','sandbox'),'DOCX_FIXTURE_EXACT_LANE'
  assert path==R.C/'validation/test_production_restoration_v333.py' and path.is_file() and not path.is_symlink(),'DOCX_FIXTURE_EXACT_PATH'
  raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()=='5ae323f1fca306db0b984c987f166ce7a38ca57e08a78064b1550a16a904a545','DOCX_FIXTURE_FROZEN_BYTES'
  tree=ast.parse(raw);assert hashlib.sha256(ast.dump(tree,include_attributes=False).encode()).hexdigest()=='ef55a0b34f7e9ca56ed755e80f7b2b827bd9c0a5217fed7bb250598ae735012b','DOCX_FIXTURE_ORIGINAL_AST'
  classes=[n for n in tree.body if isinstance(n,ast.ClassDef)and n.name=='CivilCode'];assert len(classes)==1,'DOCX_FIXTURE_EXACT_CLASS'
  methods=[n for n in classes[0].body if isinstance(n,ast.FunctionDef)and n.name=='actual_docx'];assert len(methods)==1,'DOCX_FIXTURE_EXACT_METHOD'
  callbacks=[n for n in ast.walk(methods[0])if isinstance(n,ast.Lambda)];assert len(callbacks)==1,'DOCX_FIXTURE_EXACT_CALLBACK'
  callback=callbacks[0];expected=ast.parse("lambda value,entity,case:DeclensionResult(value,'resolved','automatic',value,entity)",mode='eval').body
  assert ast.dump(callback,include_attributes=False)==ast.dump(expected,include_attributes=False),'DOCX_FIXTURE_CALLBACK_UNCHANGED'
  callback.args.kwonlyargs.append(ast.arg(arg='identifier_text'));callback.args.kw_defaults.append(ast.Constant(value=None));ast.fix_missing_locations(tree)
  adapted=hashlib.sha256(ast.dump(tree,include_attributes=False).encode()).hexdigest();assert adapted=='c6709cb18e531ef7ac189d62f24242c5b6b587d8e1a86bab8a9f9ae11c3aff4a','DOCX_FIXTURE_EXACT_ADAPTED_AST'
  exec(compile(tree,str(path),'exec'),m.__dict__)
  original_item=m.CivilCode.item;fixture_context=[]
  def item_with_current_sqlite_context(self,shifted):
   item=original_item(self,shifted)
   assert item['id']=='own-warning'and item['author_code']=='99000001'and item['defendant_code']=='99000002','DOCX_EXACT_SYNTHETIC_INPUTS'
   assert Path(S.DB_PATH).resolve().is_relative_to(Path(f.TEMP).resolve()),'DOCX_OWN_FIXTURE_DATABASE'
   item['supplier_verified']={'full_name':item['defendant_name'],'short_name':item['defendant_name']}
   records=[];store=S.DECLENSION_STORE
   entries=[('customer',item['author_name'],None,item['author_code'],{'full.genitive':'Замовника','full.accusative':'Замовника'}),('supplier',item['defendant_name'],item['defendant_name'],item['defendant_code'],{'full.genitive':'Постачальника','full.dative':'Постачальнику','full.accusative':'Постачальника','short.nominative':item['defendant_name']})]
   for role,full,short,code,fields in entries:
    entity=S.infer_entity_type(full,code)if role=='customer'else S.supplier_declension_entity(code)
    current=store.context({'entity_type':entity,'full_original':full,'short_original':short,'identifier_text':code,'identity_namespace':'UA-counterparty'})
    record=current['record']
    if record is None:record=store.create_name_version(current['descriptor'],expected_identity_revision=current['identity_revision'],expected_reuse_digest=current['reuse_digest'],actor='v330.admin',request_id='docx-fixture-name-'+role+'-'+str(shifted))
    proof=store.review(record['name_version_id'],fields)
    store.save_record(record['name_version_id'],{'expected_revision':record['edit_revision'],'request_id':'docx-fixture-forms-'+role+'-'+str(shifted),'fields':fields,'field_receipts':proof['field_receipts'],'statement_version':S.declension_store.STATEMENT},actor='v330.admin')
    saved=store.record(record['name_version_id'])
    assert all(saved['fields'][key]['value_text']==value and saved['fields'][key]['verification_state']=='confirmed'for key,value in fields.items()),'DOCX_ACTUAL_CONFIRMED_FORMS'
    records.append({'role':role,'code':code,'nameVersionID':saved['name_version_id'],'fields':{key:saved['fields'][key]for key in fields}})
   fixture_context.append({'shifted':shifted,'records':records})
   R.save(out/'DOCX-FIXTURE-CONTEXT.json',{'version':'V334_DOCX_CURRENT_SQLITE_FIXTURE_1','scope':'OWN_SYNTHETIC_SETUP_NOT_A_BUSINESS_OUTCOME','owner':R.load('/work/OWNER.json'),'source':R.source(),'mode':mode,'PID':os.getpid(),'database':str(S.DB_PATH),'invocations':fixture_context})
   return item
  m.CivilCode.item=item_with_current_sqlite_context
  R.save(out/'DOCX-FIXTURE-ADAPTATION.json',{'version':'V334_DOCX_IDENTIFIER_TEXT_1','status':'APPLIED_EXECUTION_FIXTURE_NOT_TEST_OUTCOME','path':str(path),'frozenSHA256':'5ae323f1fca306db0b984c987f166ce7a38ca57e08a78064b1550a16a904a545','originalASTSHA256':'ef55a0b34f7e9ca56ed755e80f7b2b827bd9c0a5217fed7bb250598ae735012b','adaptedASTSHA256':adapted,'target':'CivilCode.actual_docx.shared_callback','keyword':'identifier_text','default':None,'mode':mode,'lane':lane,'PID':os.getpid(),'owner':R.load('/work/OWNER.json'),'source':R.source(),'executionSHA256':R.sha(R.HERE/'execution-manifest.json')})
 else:spec.loader.exec_module(m)
 return m
base=module('test_admission_time_v333_reg07',R.C/'validation/test_admission_time_v333_reg07.py');base.configure(S,T,f,out,mapping)
if lane=='reg07':
 tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(base.AdmissionTime));want=R.load(R.C/'validation/v333_reg07_current_v1.json')['mandatoryNativePerMode']
elif lane=='read':
 m=module('test_reg07_t0_read_01_v333',R.C/'validation/test_reg07_t0_read_01_v333.py');m.configure(S,T,f,out,mapping,base)
 tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(m.T0Read));want=R.load(R.C/'validation/v333_reg07_t0_read_01_current_v1.json')['mandatoryNativePerMode']
elif lane=='original6':
 m=module('own_controls',R.HERE/'adapters/v333_original_controls.py');tests=[x for x in m.make(base)if x._testMethodName=='test_U01_missing_or_bad_marker_keeps_exact_current_projection'];assert len(tests)==1;want=[tests[0].id()]
elif lane=='reg04to06':
 m=module('test_production_restoration_v333',R.C/'validation/test_production_restoration_v333.py');m.configure(S,out)
 tests=[x for cls in (m.CivilCode,m.Experience,m.Scenario)for x in unittest.defaultTestLoader.loadTestsFromTestCase(cls)];assert len(tests)==17;want=[x.id()for x in tests]
elif lane=='compatibility':
 m=module('test_admission_resolver',R.C/'test_admission_resolver.py');tests=list(unittest.defaultTestLoader.loadTestsFromTestCase(m.AdmissionResolverTests));assert len(tests)==6;want=[x.id()for x in tests]
else:raise AssertionError('EXACT_V333_LANE')
assert Counter(x.id()for x in tests)==Counter(want)and len(want)==len(set(want))
binding={'owner':R.load('/work/OWNER.json'),'source':R.source(),'mode':mode,'lane':lane,'PID':os.getpid(),'startupT0Rows':startup_t0,'database':str(S.DB_PATH),'fixture':str(f.TEMP),'executionSHA256':R.sha(R.HERE/'execution-manifest.json'),'argv':sys.argv,'UID':os.getuid()}
R.save(out/'NATIVE-BINDING.json',binding);rows=[];subs=[]
class Result(unittest.TestResult):
 def persist(self):R.save(out/'NATIVE-OUTCOMES.json',{'expected':want,'outcomes':rows,'subtests':subs,'testsRun':self.testsRun})
 def record(self,test,status,detail=''):
  rows.append({'id':test.id(),'outcome':status,'detail':detail});self.persist();print(test.id(),status,detail[-1500:],flush=True)
 def addSuccess(self,test):super().addSuccess(test);self.record(test,'PASS')
 def addFailure(self,test,error):super().addFailure(test,error);self.record(test,'FAIL',self._exc_info_to_string(error,test))
 def addError(self,test,error):super().addError(test,error);self.record(test,'ERROR',self._exc_info_to_string(error,test))
 def addSkip(self,test,reason):super().addSkip(test,reason);self.record(test,'SKIP',reason)
 def addSubTest(self,test,subtest,error):
  super().addSubTest(test,subtest,error);subs.append({'id':test.id(),'params':dict(subtest.params),'outcome':'FAIL'if error else'PASS','detail':self._exc_info_to_string(error,test)if error else''});self.persist()
result=Result()
try:
 for test in tests:
  if lane in('reg04to06','compatibility'):T.setUp()
  unittest.TestSuite([test]).run(result)
finally:
 with S.db()as c:after=[tuple(r)for r in c.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
 R.save(out/'SCHEMA-READBACK.json',{'before':before,'after':after,'delta0':before==after})
 modules=[];identity=R.load(R.HERE/'source-identity.json');source_entries={r['path']:r for r in identity['productEntries']+identity['validationEntries']}
 for name,m in sorted(sys.modules.items()):
  raw=getattr(m,'__file__',None)
  if raw and Path(raw).is_relative_to(R.C):
   p=Path(raw);n=p.relative_to(R.C).as_posix();assert n in mapping and R.sha(p)==source_entries[n]['sha256']
   modules.append({'module':name,'path':str(p),'sha256':R.sha(p)})
 R.save(out/'MODULE-ORIGINS.json',modules)
 T.tearDownClass();R.save(out/'NATIVE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists(),'PID':os.getpid(),'owner':binding['owner']})
for n in want:
 if n not in {r['id']for r in rows}:rows.append({'id':n,'outcome':'FAIL','detail':'Parent method failed through subtest; original detail retained'})
result.persist()
if lane=='original6':assert Counter(s['params'].get('variant')for s in subs)==Counter(['missing','malformed','foreign'])and all(s['outcome']=='PASS'for s in subs)
ok=result.wasSuccessful()and before==after and Counter(r['id']for r in rows)==Counter(want)and all(r['outcome']=='PASS'for r in rows)
R.save(out/'NATIVE-RESULT.json',{'status':'PASS'if ok else'FAIL','mode':mode,'lane':lane,'testsRun':result.testsRun,'expected':want,'actualLinux':True,'owner':binding['owner'],'source':binding['source']})
raise SystemExit(0 if ok else 1)
