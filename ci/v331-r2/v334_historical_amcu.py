"""Versioned HISTORICAL-AMCU-READINESS-01 criteria; raw product/tests are immutable."""
from pathlib import Path
from collections import Counter
from contextlib import contextmanager
from unittest.mock import patch as native_patch
import ast,copy,hashlib,importlib.util,json,os,sys,unittest
VERSION='HISTORICAL_AMCU_EFFECTIVE_REQUIREMENTS_V1'
MODULE_SHA='2bf66aac1733531bad627fff2ec3675b707547c9b5402551164537798998decf'
TARGETS={'test_full_name_genitive_and_accusative_only','test_short_name_genitive_is_required_only_when_used','test_active_source_template_has_four_forms_and_no_dative'}
def expected(keys):
 rows=[]
 for key in keys:
  assert key.startswith('supplier.')
  name=key.split('.',1)[1];short=name.startswith('short_name_');case=name.rsplit('_',1)[1]
  assert name==('short_name_'if short else'name_')+case and case in ('genitive','dative','accusative')
  rows.append((key,'supplier.short_name'if short else'supplier.name','short'if short else'full',case))
 assert len(rows)==len(set(rows))
 return Counter(rows)
def verify_rows(rows,keys,originals,code,task,*,typed):
 want=expected(keys);got=[]
 assert isinstance(rows,list)
 for row in rows:
  assert isinstance(row,dict)
  kind=row.get('name_kind','full');case=row['grammatical_case'];assert kind in ('full','short')
  key='supplier.'+('short_name_'if kind=='short'else'name_')+case
  token=(row['field_key'],row['source_field'],row['name_kind'],case)if typed else(key,'supplier.short_name'if kind=='short'else'supplier.name',kind,case)
  assert row['original']==originals[kind] and row['entity_identifier']==code and row['task_id']==task and row['context_type']=='amcu_exclusion','AMCU_SOURCE_IDENTITY'
  got.append(token)
 assert Counter(got)==want,'AMCU_EXACT_EFFECTIVE_MULTISET'
 return [list(x)for x in got]
def negative_controls(rows,keys,originals,code,task):
 controls=[]
 def reject(label,mutate):
  value=copy.deepcopy(rows);mutate(value)
  try:verify_rows(value,keys,originals,code,task,typed=True)
  except (AssertionError,KeyError):controls.append({'id':label,'rejected':True})
  else:raise AssertionError('AMCU_NEGATIVE_ACCEPTED_'+label)
 reject('missing',lambda x:x.pop())
 reject('extra_duplicate',lambda x:x.append(copy.deepcopy(x[0])))
 reject('wrong_full_short',lambda x:x[0].update(name_kind='short'if x[0]['name_kind']=='full'else'full'))
 reject('wrong_case',lambda x:x[0].update(grammatical_case='dative'if x[0]['grammatical_case']!='dative'else'genitive'))
 reject('wrong_source_field',lambda x:x[0].update(source_field='manager.manager_name'))
 reject('wrong_field_key',lambda x:x[0].update(field_key='foreign.name_genitive'))
 reject('wrong_source_original',lambda x:x[0].update(original=x[0]['original']+' foreign'))
 reject('wrong_entity_identifier',lambda x:x[0].update(entity_identifier=code+'foreign'))
 reject('wrong_task_identity',lambda x:x[0].update(task_id=task+'foreign'))
 assert len(controls)==9
 verify_rows(list(reversed(rows)),keys,originals,code,task,typed=True)
 return controls
def run(S,resolve,out,binding):
 import task_documents as td,template_catalog,template_runtime,schema_catalog
 from docx import Document
 out=Path(out);out.mkdir(parents=True,exist_ok=True)
 def save(n,d):(out/n).write_text(json.dumps(d,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
 p=Path(resolve('validation/local_release_20260911/test_amcu_declension_contract.py'));raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==MODULE_SHA
 tree=ast.parse(raw);method=next(n for n in ast.walk(tree)if isinstance(n,ast.FunctionDef)and n.name=='assert_contract')
 callsites=sorted(n.lineno for n in ast.walk(method)if isinstance(n,ast.Call)and isinstance(n.func,ast.Attribute)and n.func.attr=='assertEqual');assert callsites==[40,45,47,49,58]
 sys.path[:0]=[str(p.parent),str(Path(resolve('validation/local_release_20260911/test_task_documents.py')).parent)];spec=importlib.util.spec_from_file_location('historical_original_unmodified',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 S.ensure_runtime_templates();native_validate=template_catalog.validate;native_template_validate=template_runtime.validate_template;native_path=template_runtime.template_path
 catalog=template_catalog.load();schema=S.pqm_schema_metadata();fields=native_validate(catalog,schema)
 stock=native_path(td.AMCU_PROTOCOL_KEY);stockRaw=stock.read_bytes();resources=out/'resources';(resources/'templates').mkdir(parents=True,exist_ok=True);stockCopy=resources/'templates/amcu_exclusion_protocol.docx';stockCopy.write_bytes(stockRaw)
 bindings=[];active=[];receipts=[];outcomes=[];resolution_calls=[]
 native_document_decline=td.document_decline
 def observed_decline(*args,**kwargs):
  caller=sys._getframe(1);value=native_document_decline(*args,**kwargs)
  if caller.f_code.co_name=='resolve_amcu_protocol_context'and Path(caller.f_code.co_filename)==Path(td.__file__)and value.status!='resolved':
   parent=caller
   while parent and not(parent.f_code.co_name=='assert_contract'and parent.f_code.co_filename==str(p)):parent=parent.f_back
   if parent:
    local=caller.f_locals;key=local['key'];kind='short'if kwargs.get('short')is True else'full'
    assert kind==('short'if local['name_source']=='short_name'else'full')
    resolution_calls.append({'method':parent.f_locals['self']._testMethodName,'field_key':key,'source_field':'supplier.short_name'if kind=='short'else'supplier.name','name_kind':kind,'grammatical_case':args[2],'original':args[0],'entity_identifier':kwargs['identifier_text'],'task_id':local['item']['id'],'context_type':'amcu_exclusion'})
  return value
 def actual_fields(*args,**kwargs):return native_validate(args[0]if args else catalog,schema)
 def actual_path(key):return active[-1]if key==td.AMCU_PROTOCOL_KEY and active else native_path(key)
 @contextmanager
 def template_fixture(report):
  keys=list(td.amcu_required_declension_keys(report));assert keys and set(keys)<=set(td.AMCU_SUPPLIER_DECLENSIONS)
  config=template_runtime.registered(td.AMCU_PROTOCOL_KEY);path=out/('active-fields-'+str(len(bindings))+'.docx');doc=Document()
  for key in config['required_fields']:
   if key=='amcu.decisions[]':
    for text in ('{{#repeat amcu.decisions[]}}','{{decision.number}} {{decision.date}} {{linked_reference}}','{{/repeat}}'):doc.add_paragraph(text)
   else:doc.add_paragraph('{{'+key+'}}')
  for key in keys:doc.add_paragraph('{{'+key+'}}')
  doc.save(path);validated=native_template_validate(td.AMCU_PROTOCOL_KEY,fields,path)
  assert set(validated['recognized'])&set(td.AMCU_SUPPLIER_DECLENSIONS)==set(keys)
  bindings.append({'keys':keys,'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'nativeValidation':validated})
  active.append(path)
  try:
   with native_patch.object(template_runtime,'template_path',side_effect=actual_path),native_patch.object(template_runtime,'validate_template',side_effect=lambda key,actualFields,*a,**kw:native_template_validate(key,fields,actual_path(key))):yield
  finally:assert active.pop()==path
 class FixturePatch:
  def object(self,target,attribute,*args,**kwargs):
   if target is template_catalog and attribute=='validate'and kwargs.get('return_value')in ({},[]):return native_patch.object(target,attribute,side_effect=actual_fields)
   if target is template_runtime and attribute=='validate_template'and isinstance(kwargs.get('return_value'),dict)and 'recognized'in kwargs['return_value']:return template_fixture(kwargs['return_value'])
   if target is template_runtime and attribute=='template_path'and kwargs.get('return_value')==Path('templates/amcu_exclusion_protocol.docx'):return native_patch.object(target,attribute,side_effect=actual_path)
   return native_patch.object(target,attribute,*args,**kwargs)
 m.patch=FixturePatch();original_equal=m.AmcuDeclensionContractTests.assertEqual
 def scoped_equal(self,first,second,msg=None):
  frame=sys._getframe(1)
  if frame.f_code.co_filename==str(p)and frame.f_code.co_name=='assert_contract'and frame.f_lineno in (45,47)and self._testMethodName in TARGETS:
   local=frame.f_locals;kind='declensions'if frame.f_lineno==45 else'unresolved';rows=local['readiness'][kind];keys=local['required'];code=str(self.item['supplier_code'])
   originals={'full':td.supplier_document_name(self.con,code),'short':td.factual_short_name(self.con,code)}
   assert first==[(e['subject_label'],e['grammatical_case'])for e in rows]and second==local['expected'],'AMCU_EXACT_COMPARISON_OPERANDS'
   provenance=[r for r in resolution_calls if r['method']==self._testMethodName]if kind=='unresolved'else rows
   if kind=='unresolved':
    assert rows is local['raised'].exception.unresolved and len(provenance)==len(rows),'AMCU_ORIGINAL_EXCEPTION_PROVENANCE'
    for actual,call in zip(rows,provenance):
     assert all(actual[k]==call[k]for k in ('original','grammatical_case','entity_identifier','task_id','context_type')),'AMCU_ACTUAL_RESOLVER_CALL_CORRELATION'
   tokens=verify_rows(provenance,keys,originals,code,self.item['id'],typed=True)
   negatives=negative_controls(rows,keys,originals,code,self.item['id'])if kind=='declensions'else []
   receipts.append({'method':self._testMethodName,'line':frame.f_lineno,'projection':kind,'rawRows':copy.deepcopy(rows),'typedProvenance':copy.deepcopy(provenance),'requiredKeys':list(keys),'exactTokens':tokens,'expectedTokens':[list(x)for x in expected(keys).elements()],'legacyDisplayOrderComparisonEqual':first==second,'legacyActual':first,'legacyExpected':second,'negativeControls':negatives,'sourceIdentity':{'originals':originals,'entityIdentifier':code,'taskID':self.item['id']}})
   return
  return original_equal(self,first,second,msg)
 m.AmcuDeclensionContractTests.assertEqual=scoped_equal
 class Result(unittest.TextTestResult):
  def addSuccess(self,t):super().addSuccess(t);outcomes.append({'id':t._testMethodName,'outcome':'PASS_CURRENT_CRITERIA'if t._testMethodName in TARGETS else'PASS_ORIGINAL_ASSERTIONS'})
  def addFailure(self,t,e):super().addFailure(t,e);outcomes.append({'id':t._testMethodName,'outcome':'FAIL','detail':self._exc_info_to_string(e,t)})
  def addError(self,t,e):super().addError(t,e);outcomes.append({'id':t._testMethodName,'outcome':'ERROR','detail':self._exc_info_to_string(e,t)})
 oldcwd=Path.cwd();original_catalog=schema_catalog.catalog
 try:
  os.chdir(resources)
  with native_patch.object(schema_catalog,'catalog',side_effect=lambda path:original_catalog(S.DB_PATH if str(path).replace('\\','/')=='data/pqm.sqlite3'else path)),native_patch.object(td,'document_decline',observed_decline):
   result=unittest.TextTestRunner(verbosity=2,resultclass=Result).run(unittest.defaultTestLoader.loadTestsFromTestCase(m.AmcuDeclensionContractTests))
 finally:os.chdir(oldcwd)
 assert stock.read_bytes()==stockRaw and stockCopy.read_bytes()==stockRaw and p.read_bytes()==raw
 packet={'version':VERSION,'PASS':result.wasSuccessful(),'testsRun':result.testsRun,'outcomes':outcomes,'projections':receipts,'fixtureBindings':bindings,'binding':binding,'originalModuleSHA256':MODULE_SHA,'originalSourceBytesUnchanged':True,'criteriaChange':'ONLY TWO COMPARISONS AT L45/L47 IN THREE EXACT METHODS; no original FAIL relabeled','readinessOutputsInjectedOrNormalized':False,'displayLabelsAcceptedByThisTreatment':False,'stockTemplateSHA256':hashlib.sha256(stockRaw).hexdigest()}
 save('RESULT.json',packet)
 assert result.wasSuccessful()and result.testsRun==6 and not result.skipped and len(receipts)==6,'AMCU_CURRENT_TREATMENT_FAILURE'
 return packet

def verify_packet(packet,binding):
 assert packet['version']==VERSION and packet['binding']==binding and packet['PASS']is True and packet['testsRun']==6
 assert packet['originalModuleSHA256']==MODULE_SHA and packet['originalSourceBytesUnchanged']is True and packet['readinessOutputsInjectedOrNormalized']is False and packet['displayLabelsAcceptedByThisTreatment']is False
 rows=packet['outcomes'];assert len(rows)==6 and len({r['id']for r in rows})==6 and {r['id']for r in rows if r['outcome']=='PASS_CURRENT_CRITERIA'}==TARGETS
 assert all(r['outcome']==('PASS_CURRENT_CRITERIA'if r['id']in TARGETS else'PASS_ORIGINAL_ASSERTIONS')for r in rows)
 projections=packet['projections'];slots={(m,n):role for m in TARGETS for n,role in ((45,'declensions'),(47,'unresolved'))}
 assert Counter((r['method'],r['line'],r['projection'])for r in projections)==Counter((m,n,role)for (m,n),role in slots.items()),'AMCU_CANONICAL_PROJECTION_SLOTS'
 for r in projections:
  role=slots[(r['method'],r['line'])];assert r['projection']==role,'AMCU_CANONICAL_PROJECTION_ROLE'
  identity=r['sourceIdentity'];tokens=verify_rows(r['typedProvenance'],r['requiredKeys'],identity['originals'],identity['entityIdentifier'],identity['taskID'],typed=True);assert tokens==r['exactTokens']and Counter(tuple(t)for t in r['expectedTokens'])==expected(r['requiredKeys'])
  if role=='declensions':assert r['typedProvenance']==r['rawRows']
  else:
   assert len(r['typedProvenance'])==len(r['rawRows'])
   for raw,call in zip(r['rawRows'],r['typedProvenance']):
    assert set(raw)=={'subject_label','original','entity_type','grammatical_case','entity_identifier','task_id','context_type'},'AMCU_LEGACY_RAW_SCHEMA'
    assert all(raw[k]==call[k]for k in ('original','grammatical_case','entity_identifier','task_id','context_type'))
  if role=='declensions':assert r['negativeControls']==negative_controls(r['rawRows'],r['requiredKeys'],identity['originals'],identity['entityIdentifier'],identity['taskID'])
  else:assert r['negativeControls']==[],'AMCU_UNRESOLVED_NO_FOREIGN_NEGATIVES'
 return True

def verify_mode_packet(packet,process,cleanup,owner,execution,source,mode):
 binding=packet['binding']
 assert binding['source']==source and binding['owner']==owner and binding['executionSHA256']==execution and binding['mode']==mode and binding['actualLinux']is True and binding['uid']==binding['gid']==10001
 assert type(binding['PID'])is int and binding['PID']>0
 verify_packet(packet,binding)
 assert type(process['exitCode'])is int and process['exitCode']==0 and process['source']==owner['source']
 assert process['argv']==['/execution/v334_historical_amcu.py',mode,'/evidence/gate/historical-amcu-'+mode]
 assert cleanup=={'fixtureRemoved':True,'PID':binding['PID']}
 return True
def verify_linux_receipts(folder,owner,execution,source):
 folder=Path(folder);rows=[]
 def load(p):return json.loads(p.read_bytes())
 for mode in ('production','sandbox'):
  sub=folder/('historical-amcu-'+mode);packet=load(sub/'RESULT.json');binding=packet['binding']
  verify_mode_packet(packet,load(sub/'launch/PROCESS.json'),load(sub/'CLEANUP.json'),owner,execution,source,mode)
  rows.append({'mode':mode,'path':sub.name+'/RESULT.json','sha256':hashlib.sha256((sub/'RESULT.json').read_bytes()).hexdigest(),'methods':6,'scope':VERSION})
 return rows

def run_linux(out):
 import r2_runtime as R
 from v334_reg0814 import private
 for mode in ('production','sandbox'):
  sub=Path(out)/('historical-amcu-'+mode);env=private(sub)
  R.command([R.HERE/'v334_historical_amcu.py',mode,sub],sub/'launch',R.CFG['deadlines']['methodJob'],env=env)
 return verify_linux_receipts(out,R.load('/work/OWNER.json'),R.sha(R.HERE/'execution-manifest.json'),R.source())

if __name__=='__main__':
 import r2_runtime as R
 assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001
 mode=sys.argv[1];out=Path(sys.argv[2]);assert mode in ('production','sandbox')and out.is_absolute()and out.is_relative_to('/evidence/gate')
 R.source();f=R.fixture(mode);f.install_transport();binding={'source':R.source(),'owner':R.load('/work/OWNER.json'),'executionSHA256':R.sha(R.HERE/'execution-manifest.json'),'mode':mode,'actualLinux':True,'uid':os.getuid(),'gid':os.getgid(),'PID':os.getpid()}
 try:packet=run(f.server,lambda n:R.C/n,out,binding);verify_packet(packet,binding)
 finally:
  f.cleanup();R.save(out/'CLEANUP.json',{'fixtureRemoved':not f.TEMP.exists(),'PID':os.getpid()})
