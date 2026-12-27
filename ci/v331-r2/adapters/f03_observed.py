"""Run exact current F03 identity selection; all other frozen assertions remain unchanged."""
from pathlib import Path
import ast,copy,hashlib,json,os,sys,threading
H=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(H))
from f03_identity import F03,verify_identity
def save(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2,default=list)+'\n',encoding='utf8')
def current_method(raw,policy):
 tree=ast.parse(raw);cls=next(n for n in tree.body if isinstance(n,ast.ClassDef)and n.name=='Current');method=next(n for n in cls.body if isinstance(n,ast.FunctionDef)and n.name==F03.rsplit('.',1)[1]);before=ast.dump(method,include_attributes=False)
 assert hashlib.sha256(raw).hexdigest()==policy['F1']['originalTestFileSHA256']and hashlib.sha256(before.encode()).hexdigest()==policy['F1']['originalMethodASTSHA256'],'F1V2_EXACT_ORIGINAL_METHOD'
 old=ast.parse("data['responses'][0]['proofs'][0]",mode='eval').body;new=ast.parse('_f1_current_proof(data,sid)',mode='eval').body
 matches=[n for n in ast.walk(method)if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id=='proof'and ast.dump(n.value,include_attributes=False)==ast.dump(old,include_attributes=False)];assert len(matches)==1,'F1V2_ONE_EXACT_SELECTION'
 matches[0].value=ast.copy_location(new,matches[0].value);after=ast.dump(method,include_attributes=False);check=copy.deepcopy(method);reverse=[n for n in ast.walk(check)if isinstance(n,ast.Assign)and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)and n.targets[0].id=='proof'and ast.dump(n.value,include_attributes=False)==ast.dump(new,include_attributes=False)];assert len(reverse)==1;reverse[0].value=old;assert ast.dump(check,include_attributes=False)==before,'F1V2_OTHER_ASSERTIONS_CHANGED'
 treatment={'version':'F03_CURRENT_REQUIREMENT_V2','originalFileSHA256':hashlib.sha256(raw).hexdigest(),'originalMethodASTSHA256':hashlib.sha256(before.encode()).hexdigest(),'currentMethodASTSHA256':hashlib.sha256(after.encode()).hexdigest(),'originalSelectionASTSHA256':hashlib.sha256(ast.dump(old,include_attributes=False).encode()).hexdigest(),'currentSelectionASTSHA256':hashlib.sha256(ast.dump(new,include_attributes=False).encode()).hexdigest(),'exactSelectionAssignments':1,'allOtherStatementsAssertionsUnchanged':True,'retiredPositionalExecuted':False}
 assert treatment==policy['F1']['currentTreatment'],'F1V2_EXACT_TRANSFORMED_METHOD';ast.fix_missing_locations(tree);return tree,treatment

def execute(source,mode,output,context,*,local_ids=None):
 source=Path(source);output=Path(output);policy=json.loads((H/'f03-policy.json').read_bytes())
 raw=source.read_bytes();assert hashlib.sha256(raw).hexdigest()==policy['F1']['originalTestFileSHA256'],'FROZEN_F03_FILE'
 tree,treatment=current_method(raw,policy);nodes=tree.body;prefix=[n for n in nodes if not(isinstance(n,ast.If)and ast.unparse(n.test)=="__name__ == '__main__'")]
 oldargv=sys.argv;sys.argv=[str(source),mode,str(output)];g={'__name__':'__main__','__file__':str(source)}
 exec(compile(ast.Module(body=prefix,type_ignores=[]),str(source),'exec'),g)
 cls=g['Current'];f=g['f'];S=g['S'];v=g['v'];native_http=cls.http;native_tear=cls.tearDown;events=[];states=[];calls=[];tracking=[False]
 selections=[]
 def current_proof(data,sid):
  posts=[e for e in events if e['method']=='POST'and e['path'].endswith('/responses')];assert len(posts)in(1,2)and posts[-1]['response']==data,'F1V2_ACTUAL_CREATE_BINDING'
  previous={r['id']for r in posts[-2]['response']['responses']}if len(posts)>1 else set();rows=data['responses'];ids={r['id']for r in rows};difference=ids-previous;assert len(rows)==len(ids)and len(difference)==1 and previous.issubset(ids),'F1V2_EXACT_CREATED_IDENTITY'
  eid=difference.pop();created=next(r for r in rows if r['id']==eid);assert created['canonical_root_key']==created['canonical_current_key']=='e:'+str(eid)and len(created['proofs'])==1,'F1V2_EXACT_CREATED_ROOT_PROOF';proof=created['proofs'][0];assert proof['source_id']==sid and proof['kind']=='person_mismatch','F1V2_CURRENT_BUSINESS_SOURCE'
  selections.append({'responseID':eid,'root':created['canonical_root_key'],'version':created['canonical_version'],'proofID':proof['id'],'source_id':sid,'fingerprint':proof['fingerprint']});return proof
 g['_f1_current_proof']=current_proof
 ids=json.loads(source.with_name('v332_ids.json').read_bytes())['current']
 if local_ids is not None:
  assert not sys.platform.startswith('linux')and context['actualLinux']is False,'NO_LINUX_SELECTOR'
  assert local_ids==[F03];ids=local_ids
 context={**context,'pid':os.getpid(),'uid':os.getuid()if hasattr(os,'getuid')else None,'gid':os.getgid()if hasattr(os,'getgid')else None,'database':str(S.DB_PATH),'sourceFileSHA256':hashlib.sha256(raw).hexdigest(),'environment':{k:os.environ[k]for k in('HOME','TMP','TEMP','TMPDIR','PQM_V330_JOB_HOME')}}
 def snapshot(tag):
  with S.db()as con:
   tables=('supplier_edr_profiles','supplier_managers','nazk_registry','supplier_nazk_checks','operational_tasks','operational_task_responses','supplier_nazk_check_evidence','supplier_nazk_check_documents','nazk_v33_facts','nazk_v33_proofs')
   rows={t:[dict(x)for x in con.execute('SELECT * FROM '+t+' ORDER BY rowid')]for t in tables}
   graphs={str(x['id']):S.nazk_evidence.canonical_graph(con,x['id'])for x in rows['supplier_nazk_checks']}
  states.append({'tag':tag,'committedIndependentConnection':True,'rows':rows,'canonicalGraphs':graphs,'pid':os.getpid(),'database':str(S.DB_PATH)})
 def observed_http(self,path,payload=None,method=None):
  if self._testMethodName!=F03.rsplit('.',1)[1]:return native_http(self,path,payload,method)
  tracking[0]=True
  if path.endswith('/responses')and payload is not None:snapshot('before-response-'+str(len(events)))
  status,data=native_http(self,path,payload,method)
  if path!='/api/login':events.append({'path':path,'method':method or('POST'if payload is not None else'GET'),'request':copy.deepcopy(payload),'HTTP':status,'response':copy.deepcopy(data)})
  if path.endswith('/responses')and payload is not None:snapshot('after-response-'+str(len(events)))
  return status,data
 def observed_tear(self):
  try:
   if self._testMethodName==F03.rsplit('.',1)[1]:
    snapshot('original-test-final');tid=next(x['id']for x in self.tasks()if x['status']not in('completed','cancelled'))
    with S.db()as con:out=v.reconcile(con,g['CODE'])
    snapshot('after-explicit-reconciliation');status,card=native_http(self,'/api/operational-tasks/'+tid)
    save(output.parent/'F03-RECONCILIATION.json',{'HTTP':status,'card':card,'reconcileReturn':out})
  finally:tracking[0]=False;native_tear(self)
 def profile(frame,event,arg):
  if tracking[0]and event=='call'and frame.f_code.co_name=='reconcile'and frame.f_code.co_filename.endswith('nazk_v33.py'):calls.append({'function':'reconcile','event':'call','file':frame.f_code.co_filename,'pid':os.getpid()})
 cls.http=observed_http;cls.tearDown=observed_tear;oldprofile=sys.getprofile();oldthreadprofile=threading.getprofile();sys.setprofile(profile);threading.setprofile(profile)
 try:
  import unittest
  from validation.v330_gate_core import run
  result=run(unittest.TestSuite(cls(id.rsplit('.',1)[1])for id in ids),ids,output)
  data=json.loads(output.read_bytes());one=next(x for x in data['outcomes']if x['id']==F03);one['predicateVersion']='F03_CURRENT_REQUIREMENT_V2';one['originalPositionalPredicate']='NOT_EXECUTED_SUPERSEDED';data['currentRequirementTreatment']=treatment;save(output,data)
  subset={'status':one['status'],'testsRun':1,'expectedCount':1,'expectedIds':[F03],'collectedIds':[F03],'complete':True,'outcomes':[one]}
  code=0 if result.wasSuccessful()and not result.skipped else 1
  bundle={'binding':{'mode':mode,'version':'final','trees':policy['frozenSource']},'testSHA256':hashlib.sha256(raw).hexdigest(),'current':subset,'currentExitCode':0 if one['status']=='PASS'else 1,'currentGroupSHA256':hashlib.sha256(output.read_bytes()).hexdigest(),'currentGroupExitCode':code,'currentRequirementTreatment':treatment,'identitySelections':selections,'originalPositionalPredicate':'NOT_EXECUTED_SUPERSEDED','context':context,'http':events,'committed':states,'reconciliation':json.loads((output.parent/'F03-RECONCILIATION.json').read_bytes()),'calls':calls}
  save(output.parent/'F03-BUNDLE.json',bundle)
  confirmation=verify_identity(bundle,mode=mode,test_sha256=policy['F1']['originalTestFileSHA256'])
  confirmation.update(kind='F03_CURRENT_REQUIREMENT_V2',actualLinux=context['actualLinux'],owner=context['owner'],pid=context['pid'],database=context['database'],currentGroupSHA256=bundle['currentGroupSHA256'],observerSHA256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
  save(output.parent/'F03-IDENTITY.json',confirmation)
  return code
 finally:
  cls.http=native_http;cls.tearDown=native_tear;sys.setprofile(oldprofile);threading.setprofile(oldthreadprofile);sys.argv=oldargv
  if f.TEMP.exists():f.cleanup()
if __name__=='__main__':
 assert sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001,'ACTUAL_LINUX_UID_REQUIRED'
 from r2_job_context import root_owner
 owner,parent=root_owner();assert parent['phase']=='methods'
 mode,output=sys.argv[1:3]
 raise SystemExit(execute('/candidate/validation/test_v332_current.py',mode,output,{'owner':owner,'actualLinux':True,'phase':'methods','mode':mode}))
