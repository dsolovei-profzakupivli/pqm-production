"""Independent regression controls beyond developer cases, on owned HTTP/SQLite."""
from pathlib import Path
import ast,copy,hashlib,importlib,importlib.util,json,sys,traceback,uuid,urllib.request,urllib.error
from v333_current_fixture import boot,D
mode=sys.argv[1];label=sys.argv[2]if len(sys.argv)>2 else'own-controls-'+mode;scope=sys.argv[3]if len(sys.argv)>3 else'all';f,g,R=boot(mode,label)
import test_v331r2_current as current
T=current.Current(methodName='runTest');T.setUpClass();S=current.S;out=[];trace=[]
def save(n,x):(R/n).write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
http=T.http
def call(path,payload=None,method=None):
 code,data=http(path,payload,method);trace.append({'path':path,'method':method or('POST'if payload is not None else'GET'),'payload':payload,'HTTP':code,'response':data});save('HTTP-TRACE.json',trace);return code,data
T.http=call
def module(name):
 spec=importlib.util.spec_from_file_location(name,g['source_path']('validation/'+name+'.py'));m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
H=module('test_reg12_reg10_v333');H.configure(S,T,f);h=H.HistoricalReview(methodName='runTest')
M=module('test_reg12_person_v333');M.configure(S,T,f,current.base);p=M.PersonWide(methodName='runTest')
def passed(n,detail):out.append({'id':n,'outcome':'PASS','detail':detail});save('OUTCOMES.json',out)
def binary(path,authenticated=True):
 request=urllib.request.Request(T.url+path,headers={'Cookie':T.cookie}if authenticated else{})
 try:
  with urllib.request.urlopen(request,timeout=15)as r:body=r.read();result={'HTTP':r.status,'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),'headers':dict(r.headers)}
 except urllib.error.HTTPError as e:body=e.read();result={'HTTP':e.code,'body':body.decode(errors='replace')}
 trace.append({'path':path,'method':'GET','binary':result,'authenticated':authenticated});save('HTTP-TRACE.json',trace);return result,body
try:
 T.setUp();tid,cid,eid=h.seed(cycle=False,count=1);item,payload,url=h.payload(tid);record=item['nazk_records'][0];original=copy.deepcopy(record)
 with S.db()as con:
  stored=dict(con.execute('SELECT *FROM nazk_registry_evidence_sources WHERE source_id=?',(record['source_id'],)).fetchone())
  con.execute("UPDATE nazk_registry SET court_case_number='CURRENT-ONLY-DIFFERENT',sentence_date='2026-12-28'WHERE source_id=?",(record['source_id'],))
 again=T.card(tid)['nazk_records'][0];assert again==original and again['fact_fingerprint']==S.nazk_v33.fingerprint(again)
 with S.db()as con:assert dict(con.execute('SELECT *FROM nazk_registry_evidence_sources WHERE source_id=?',(record['source_id'],)).fetchone())==stored
 if scope=='all':passed('OWN.HISTORICAL_NOT_REPLACED_BY_CURRENT_REGISTRY',{'historical':original,'currentRegistryChangedSyntheticOnly':True,'storedHistoricalRowUnchanged':True})
 before=h.stored(cid)
 for label,change in ([('boolean-hash',{'record_fingerprints':{record['source_id']:False}}),('list-hashes',{'record_fingerprints':[]}),('foreign-record',{'record_ids':['foreign-owned-negative'],'record_fingerprints':{'foreign-owned-negative':original['fact_fingerprint']}})]if scope=='all'else[]):
  status,error=T.http(url+'/preview',{**payload,**change});assert status in(400,404),(label,status,error);assert h.stored(cid)==before
  passed('OWN.CONTEXT_REJECT.'+label,{'HTTP':status,'error':error,'committedBeforeAfterEqual':True})
 status,preview=T.http(url+'/preview',payload);assert status==200
 status,error=T.http(url,{**payload,'canonical_root_key':'e:999999','impact_confirmed':True,'impact_token':preview['impact_token'],'protected_reason':'Власний негативний контроль canonical root'},'PATCH');assert status==400 and h.stored(cid)==before
 passed('OWN.CONTEXT_REJECT.foreign-root-PATCH',{'HTTP':status,'error':error,'committedBeforeAfterEqual':True,'previewAuthoritativeRoot':preview['canonical_root_key']})
 # A real synthetic stored DOCX carries the original parent-projection binding.
 # It is a seeded historical artifact, not a claim of prior external generation.
 I=json.loads((D/'IDENTITY.json').read_bytes());B=json.loads((D/'BASELINE.json').read_bytes());n='nazk_registry_evidence.py';oldraw=Path(B['sourceMapping'][n]).read_bytes();node=next(n for n in ast.parse(oldraw).body if isinstance(n,ast.FunctionDef)and n.name=='record_projection');project=importlib.import_module('nazk_registry_evidence');ns=dict(vars(project));exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'exact-parent-record-projection','exec'),ns)
 with S.db()as con:oldrecord=ns['record_projection'](con,json.loads(stored['payload_json']),registry_source='historical_web_snapshot',current_registry_present=True,cycle_snapshot_verified=False)
 assert 'fact_fingerprint'not in oldrecord and {k:v for k,v in original.items()if k!='fact_fingerprint'}==oldrecord
 td=importlib.import_module('task_documents');oldhash=td.record_fingerprint(oldrecord);newhash=td.record_fingerprint(original);assert oldhash!=newhash
 from docx import Document
 storage=Path(S.GENERATED_DOCUMENTS_DIR);assert storage.resolve().is_relative_to(R.resolve()),str(storage)
 docid=uuid.uuid4().hex;name=docid+'/independent-original.docx';target=storage/name;target.parent.mkdir(parents=True,exist_ok=False);doc=Document();doc.add_paragraph('Незалежний синтетичний раніше збережений документ НАЗК');doc.save(target);raw=target.read_bytes();digest=hashlib.sha256(raw).hexdigest();metadata={'__pqm_v329_nazk_record_snapshot':{'source_id':record['source_id'],'fingerprint':oldhash},'fixtureOrigin':'OWN_SYNTHETIC_STORED_DOCUMENT_WITH_EXACT_PARENT_PROJECTION_BINDING'}
 with S.db()as con:
  con.execute('INSERT INTO generated_documents(id,task_id,supplier_code,document_type,template_key,template_reference,filename,storage_name,created_at,created_by,generation_provider,status,document_date,version,sha256,metadata_json)VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(docid,tid,item['supplier_code'],td.AUTHORITY_KEY,td.AUTHORITY_KEY,'own-parent-template-pin','independent-original.docx',name,'2026-12-01T10:00:00Z','own.previous','own synthetic stored historical fixture','generated','2026-12-01',1,digest,json.dumps(metadata)))
  row=dict(con.execute('SELECT *FROM generated_documents WHERE id=?',(docid,)).fetchone());total=con.execute('SELECT COUNT(*)FROM generated_documents').fetchone()[0]
 endpoint='/api/operational-tasks/'+tid+'/documents/'+docid+'/download';download,body=binary(endpoint);assert download['HTTP']==200 and body==raw
 currentitem=T.card(tid);assert next(d for d in currentitem['document_generation']['documents']if d['id']==docid)['metadata']==metadata
 saved=h.save(tid);download2,body2=binary(endpoint);assert download2['HTTP']==200 and body2==raw
 with S.db()as con:
  assert dict(con.execute('SELECT *FROM generated_documents WHERE id=?',(docid,)).fetchone())==row and con.execute('SELECT COUNT(*)FROM generated_documents').fetchone()[0]==total
 assert target.read_bytes()==raw
 passed('OWN.PREVIOUS_DOCUMENT_DOWNLOAD_AND_BINDINGS',{'oldFullRecordDigest':oldhash,'newFullRecordDigest':newhash,'historicalFixtureOrigin':metadata['fixtureOrigin'],'digestChanged':True,'before':download,'afterProtectedClarification':download2,'storedRowAndMetadataUnchanged':True,'documentCountUnchanged':True,'autoRegeneration':False,'sha256':digest})
 status,_=binary(endpoint,False);assert status['HTTP']==401;passed('OWN.DOCUMENT_ANONYMOUS_DENIED',status)
 foreign='/api/operational-tasks/'+'f'*32+'/documents/'+docid+'/download';status,_=binary(foreign);assert status['HTTP']==404;passed('OWN.DOCUMENT_FOREIGN_TASK_DENIED',status)
 with S.db()as con:
  try:td._authority_record({**item,'source_context':{'selected_nazk_record':record['source_id'],'selected_nazk_record_fingerprint':oldhash}})
  except ValueError:pass
  else:raise AssertionError('Old full-record selection hash accepted against changed projected record')
 passed('OWN.DOCUMENT_SELECTION_STALE_GUARD',{'oldSelectionRejected':True,'existingDownloadStillAvailable':True,'noSizeHashGuardRemoved':True})
 # New explicit proof is younger than both tasks. Negative proof bindings must
 # not silently establish the old empty historical identity.
 T.setUp();p.setUp();source,other=p.seed();p.add(source);done=p.complete(source);root=done['responses'][0]['canonical_root_key'];bound=done['responses'][0]['canonical_edit_context']['historical_identity'];assert bound['confirmed']is True
 with S.db()as con:proof=dict(con.execute('SELECT *FROM nazk_v33_proofs WHERE id=?',(bound['proof_ids'][0],)).fetchone())
 for field,value in [('manager_id',-98765),('person_name','ІНША ОСОБА'),('actor',''),('document_url','file://foreign')]:
  with S.db()as con:con.execute('UPDATE nazk_v33_proofs SET '+field+'=?WHERE id=?',(value,proof['id']))
  bad=T.card(source['id'])['responses'][0]['canonical_edit_context']['historical_identity'];assert not bad['confirmed'],(field,bad)
  with S.db()as con:con.execute('UPDATE nazk_v33_proofs SET '+field+'=?WHERE id=?',(proof[field],proof['id']))
  assert T.card(source['id'])['responses'][0]['canonical_edit_context']['historical_identity']['confirmed']
  passed('OWN.BOUND_IDENTITY_REJECT.'+field,{'wrongBindingConfirmed':False,'restoredProofConfirmed':True})
 with S.db()as con:
  check=dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(source['nazk_check_id'],)).fetchone());graph=S.nazk_evidence.canonical_graph(con,source['nazk_check_id']);result=S.nazk_v33.document_bound_historical_identity(con,check,'e:foreign-root',graph);assert result['confirmed']is False
 passed('OWN.BOUND_IDENTITY_FOREIGN_ROOT',result)
 save('SUMMARY.json',{'status':'PASS_INDEPENDENT_OWN_CONTROLS','mode':mode,'actualOutcomes':len(out),'actualLinux':True})
except BaseException:
 save('ERROR.json',{'traceback':traceback.format_exc(),'mode':mode});raise
finally:
 T.tearDownClass();save('FIXTURE-CLEANUP.json',{'HTTPClosed':not T.thread.is_alive(),'fixtureRemoved':not f.TEMP.exists()})
