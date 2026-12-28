"""Owner-approved exact frozen1496 UI treatment; never relabel original checks."""
from pathlib import Path
from contextlib import closing
import hashlib,json,os,sqlite3
def joint_business_proof(browser,mode,out,source,source_binding):
 import queue,subprocess,sys,threading,traceback
 folder=Path(out)/'joint-confirmation-proof';folder.mkdir();backend=folder/'backend';backend.mkdir()
 env=dict(os.environ);env['PQM_V330_JOB_HOME']=str(backend);env['PQM_R2_TEST_MODE']=mode
 child=Path(__file__).parent/'adapters/child.py';p=subprocess.Popen([sys.executable,'-B',str(child),'validation/v332_browser_fixture.py',mode],cwd=source,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8')
 result={'type':'DOM3_ACTUAL_UI_PAYLOAD_COMMITTED_V1','mode':mode,'source':SOURCE,'sourceBinding':source_binding,'controllerPID':os.getpid(),'states':[],'status':'ERROR'};context=None
 try:
  q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();ready=json.loads(q.get(timeout=60));result['fixture']=ready;url=ready['url']
  transport=json.loads((backend/'OWNER.json').read_bytes());runtime=Path(transport['runtime']).resolve(strict=True);db=(Path(ready['temp'])/'pqm_sandbox.sqlite3').resolve(strict=True)
  assert transport['synthetic']is True and transport['runtimeRemoved']is False and Path(transport['source']).resolve()==Path(source).resolve()and Path(transport['jobScript']).resolve()==(Path(source)/'validation/v332_browser_fixture.py').resolve(),'DOM3_EXACT_TRANSPORT_OWNER'
  assert runtime.name.startswith('pqm-v330-child-')and not runtime.is_symlink()and db.parent.parent==runtime/'tmp'and db.parent.name.startswith('pqm-v330-tests-')and not db.is_symlink(),'DOM3_EXACT_TRANSPORT_DATABASE'
  result['transportOwnerBefore']=transport;result['childPID']=p.pid;result['database']=str(db)
  context=browser.new_context(viewport={'width':1536,'height':790},locale='uk-UA');context.route('**/*',lambda r:r.continue_()if r.request.url.startswith(url)else r.abort())
  login=context.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'});assert login.status==200
  key,value=login.headers['set-cookie'].split(';')[0].split('=',1);context.add_cookies([{'name':key,'value':value,'url':url}]);page=context.new_page();page.goto(url,wait_until='networkidle');tid=ready['active']
  def rows():
   with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))as con:
    con.row_factory=sqlite3.Row;task=dict(con.execute('SELECT * FROM operational_tasks WHERE id=?',(tid,)).fetchone());cid=json.loads(task['source_context'])['nazk_check_id'];check=dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone());evidence=[dict(r)for r in con.execute('SELECT * FROM supplier_nazk_check_evidence WHERE check_id=?',(cid,))];proofs=[dict(r)for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE check_id=?',(cid,))];events=[dict(r)for r in con.execute('SELECT * FROM supplier_nazk_check_events WHERE check_id=?',(cid,))]
   return {'task':task,'check':check,'evidence':evidence,'proofs':proofs,'events':events}
  for state in('neutral','confirms','insufficient','refutes'):
   page.evaluate('(id)=>openOperationalTask(id)',tid);page.locator('.operational-add-response').click();form=page.locator('.v332-information-form');form.wait_for();control=form.locator('[data-information-document]');assert control.count()==1 and not control.is_checked()
   form.locator('[data-op="information_result"]').select_option(state);assert control.is_visible()==(state=='refutes')and control.get_attribute('aria-required')==str(state=='refutes').lower()
   number='DOM3-'+mode+'-'+state;form.locator('[data-op="certificate_date"]').fill('2026-12-22');form.locator('[data-op="incoming_number"]').fill(number);form.locator('[data-op="reference_url"]').fill('https://example.invalid/'+number)
   before=rows();negative=None
   if state=='refutes':
    form.locator('[data-inline-save]').click();page.wait_for_timeout(100);after=rows();assert after['evidence']==before['evidence']and after['proofs']==before['proofs'],'DOM3_UNCONSENTED_COMMIT'
    error=form.locator('[data-information-error]').inner_text();assert error,'DOM3_UNCONSENTED_NOT_REJECTED';negative={'consent':False,'message':error,'committedEvidenceUnchanged':True,'committedProofsUnchanged':True};control.check()
   with page.expect_response(lambda r:r.url.endswith('/responses')and r.request.method=='POST')as saved:form.locator('[data-inline-save]').click()
   response=saved.value;payload=response.request.post_data_json;assert response.status==200 and payload['identity_verified']is(state=='refutes')and payload['document_verified']is(state=='refutes'),'DOM3_ACTUAL_PAYLOAD'
   committed=rows();matches=[r for r in committed['evidence']if r['document_number']==number];assert len(matches)==1 and matches[0]['source_task_id']==tid and matches[0]['recorded_by']=='v330.admin'and matches[0]['information_result']==state,'DOM3_COMMITTED_DOCUMENT'
   evidence=matches[0];proofs=[r for r in committed['proofs']if r['evidence_id']==evidence['id']]
   if state=='refutes':assert proofs and all(r['tax_id']==committed['check']['person_tax_id']and r['document_url']==evidence['evidence_url']and r['actor']=='v330.admin'for r in proofs),'DOM3_COMMITTED_PERSON_DOCUMENT_BINDING'
   else:assert not proofs,'DOM3_NON_REFUTING_PROOF'
   assert any(r['event_type']=='information_processed_v332'and json.loads(r['details_json']).get('evidence_id')==evidence['id']for r in committed['events']),'DOM3_COMMITTED_EVENT'
   result['states'].append({'result':state,'actualPayload':payload,'HTTP':response.status,'negativeUnsetConsent':negative,'committed':committed,'evidenceID':evidence['id'],'proofsForEvidence':proofs,'documentNumber':number,'status':'PASS'})
   page.screenshot(path=str(folder/(state+'.png')));page.locator('#operationalTaskDialog .dialog-close').first.click()
  result['status']='PASS'
 except BaseException:
  result['traceback']=traceback.format_exc()
  try:result['failureDOM']=page.content();result['failureCheckbox']=page.locator('[data-information-document]').evaluate_all('(es)=>es.map(e=>({checked:e.checked,visible:!!e.getClientRects().length,outerHTML:e.outerHTML}))');page.screenshot(path=str(folder/'failure.png'))
  except Exception:pass
  raise
 finally:
  if context:context.close()
  stdout,stderr=p.communicate('\n',timeout=30);(folder/'stdout.log').write_text(stdout,encoding='utf8');(folder/'stderr.log').write_text(stderr,encoding='utf8');result['backendExit']=p.returncode;result['transportOwnerAfter']=json.loads((backend/'OWNER.json').read_bytes())if(backend/'OWNER.json').is_file()else None;save(folder/'RESULT.json',result)
 assert result['backendExit']==0,'DOM3_PROOF_BACKEND_CLEANUP'
 return result
LABEL='Покрито належним доказом цієї фізичної особи'
SOURCE={'productTree':'8f705863ed48ce97c79c456638a36d9c3c747d05','validationTree':'52c28d449c3722c5137957ab58431f1f71b401c5','compositeTree':'fde8f8ff9b4781a81a5132c0a3239b7b00081c1c'}
def created_document_binding(page,ctx,url,ready,out,source,response,theme,report):
 payload=response.request.post_data_json;assert response.status==200 and payload['incoming_number']=='OWN-'+theme,'CREATED_DOCUMENT_REQUEST'
 matches=[r for r in response.json()['responses']if r['incoming_number']==payload['incoming_number']and r['reference_url']==payload['reference_url']];assert len(matches)==1,'CREATED_DOCUMENT_EXACT_RESPONSE'
 created=matches[0];root=created['canonical_root_key'];assert created['canonical_current_key']==root and root.startswith('e:')and created['canonical_version'],'CREATED_DOCUMENT_CURRENT_VERSION'
 assert len(created['processing']['documents'])==2 and created['processing']['documents'][1]['kind']=='mvs_extract'and created['processing']['documents'][1]['number']=='MVS-'+theme,'CREATED_DOCUMENT_UNCHANGED_BUSINESS_ASSERTION'
 transport=json.loads((Path(out)/'backend/OWNER.json').read_bytes());runtime=Path(transport['runtime']).resolve(strict=True);db=(Path(ready['temp'])/'pqm_sandbox.sqlite3').resolve(strict=True)
 assert transport['synthetic']is True and transport['runtimeRemoved']is False and Path(transport['source']).resolve()==Path(source).resolve()and db.parent.parent==runtime/'tmp'and db.parent.name.startswith('pqm-v330-tests-'),'CREATED_DOCUMENT_OWN_DATABASE'
 with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))as con:
  con.row_factory=sqlite3.Row;row=dict(con.execute('SELECT * FROM supplier_nazk_check_evidence WHERE id=?',(int(root[2:]),)).fetchone())
 assert row['document_number']==payload['incoming_number']and row['source_task_id']==ready['active']and row['evidence_url']==payload['reference_url']and row['recorded_by']=='v330.admin','CREATED_DOCUMENT_COMMITTED_IDENTITY'
 report.setdefault('createdDocumentBindings',[]).append({'source':SOURCE,'theme':theme,'taskID':ready['active'],'root':root,'canonicalVersion':created['canonical_version'],'currentKey':created['canonical_current_key'],'actualRequest':payload,'actualResponse':created,'committedEvidence':row,'database':str(db),'controllerPID':os.getpid(),'arrayReordered':False,'F03WaiverApplied':False})
 save(Path(out)/'CREATED-DOCUMENT-IDENTITY.json',report['createdDocumentBindings']);return root
def save(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def database(ready,out):
 db=(Path(ready['temp'])/'pqm_sandbox.sqlite3').resolve(strict=True);assert db.is_relative_to(Path(out).resolve())and db.parent.name.startswith('pqm-v330-tests-')and not db.is_symlink(),'APPLICABILITY_OWN_DATABASE'
 return db
def dom2_readiness(page,ctx,url,ready,out,report):
 page.wait_for_function("()=>document.getElementById('operationalTaskDialog').textContent.includes('Покрито належним доказом цієї фізичної особи')")
 tid=ready['cancelled'];detail=ctx.request.get(url+'/api/operational-tasks/'+tid).json();assert detail['id']==tid and detail['resolution_code']=='covered_by_historical_evidence'and detail['events'],'DOM2_EXACT_TASK_HISTORY'
 db=database(ready,out)
 with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))as con:
  con.row_factory=sqlite3.Row;task=dict(con.execute('SELECT * FROM operational_tasks WHERE id=?',(tid,)).fetchone());cid=json.loads(task['source_context'])['nazk_check_id'];check=dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone());proofs=[dict(r)for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE tax_id=?',(check['person_tax_id'],))];history=[dict(r)for r in con.execute('SELECT * FROM supplier_nazk_check_events WHERE check_id=?',(cid,))]
 assert task['resolution_code']=='covered_by_historical_evidence'and check['person_tax_id']and proofs and history,'DOM2_COMMITTED_PERSON_PROOF_HISTORY'
 assert all(p['tax_id']==check['person_tax_id']for p in proofs),'DOM2_FOREIGN_PROOF_PERSON'
 value={'type':'DOM2_EXACT_LABEL_AND_COMMITTED_IDENTITY_V1','source':SOURCE,'taskID':tid,'resolutionCode':task['resolution_code'],'check':check,'proofs':proofs,'history':history,'detail':detail,'database':str(db),'controllerPID':os.getpid(),'originalReadiness':'ERROR_RETAINED_IN_CANONICAL609','status':'PASS'}
 report['DOM2']=value;save(Path(out)/'DOM2-READBACK.json',value)
def verify_dom2(p,tid):
 assert p['type']=='DOM2_EXACT_LABEL_AND_COMMITTED_IDENTITY_V1'and p['source']==SOURCE and p['taskID']==tid and p['detail']['id']==tid and p['detail']['resolution_code']==p['resolutionCode']=='covered_by_historical_evidence'and p['detail']['events']and p['status']=='PASS','DOM2_TYPED_TASK_PROOF'
 assert p['check']['person_tax_id']and p['proofs']and p['history']and all(r['tax_id']==p['check']['person_tax_id']for r in p['proofs']),'DOM2_TYPED_PERSON_HISTORY'
 detail=p['detail'];check=p['check'];assert detail['nazk_check_id']==check['id']and detail['nazk_current_state']['person_tax_id']==check['person_tax_id']and detail['task_person_is_current']is True,'DOM2_TYPED_CHECK_PERSON_BINDING'
 records={str(r['source_id']):r for r in detail['nazk_records']};coverage=detail['source_context']['historical_coverage']['records'];assert records and set(coverage)==set(records)and detail['source_context']['nazk_uncovered_record_ids']==[],'DOM2_TYPED_EXACT_COVERAGE'
 proofs={r['id']:r for r in p['proofs']}
 for source_id,links in coverage.items():
  assert links,'DOM2_MISSING_RECORD_PROOF'
  for link in links:
   proof=proofs[link['proof_id']];assert proof['check_id']==link['check_id']and proof['tax_id']==check['person_tax_id']and proof['document_url'],'DOM2_HISTORICAL_PROOF_IDENTITY'
   assert proof['kind']=='certificate'and proof['certificate_date']>=records[source_id]['basis_date'],'DOM2_CERTIFICATE_COVERAGE'
def joint_open_check(form,report,theme,mode,ready,out):
 control=form.locator('[data-information-document]');assert control.count()==1 and form.locator('[data-information-person]').count()==0 and not control.is_checked(),'DOM3_EXACT_ONE_UNCHECKED'
 states=[]
 for state in('neutral','refutes','confirms','insufficient'):
  form.locator('[data-op="information_result"]').select_option(state)
  assert not control.is_checked()and control.is_visible()==(state=='refutes')and control.get_attribute('aria-required')==str(state=='refutes').lower(),'DOM3_STATE_VISIBILITY_REQUIRED'
  states.append({'result':state,'checked':False,'visible':control.is_visible(),'required':control.get_attribute('aria-required')})
 form.locator('[data-op="information_result"]').select_option('neutral')
 label=control.locator('..').text_content();assert 'особу'in label and 'документ'in label,'DOM3_JOINT_LABEL_SEMANTICS'
 identifier='confirmations-not-prefilled-'+theme
 value={'type':'DOM3_JOINT_CONFIRMATION_V1','mode':mode,'theme':theme,'source':SOURCE,'taskID':ready['active'],'controllerPID':os.getpid(),'originalPredicate':'two separate person/document controls unchecked','originalOutcome':'ERROR'if theme=='light'else'NOT_RUN','originalEvidence':'pqm-v332-final-browser-binding-local-20261227/ original parent reports preserved','replacementPredicate':'exact one joint confirmation, unchecked; all result states visibility/required; person+document semantics','states':states,'label':label,'status':'PASS'}
 report['checks'].append({'id':identifier,'status':'APPLICABILITY_SATISFIED','originalStatus':value['originalOutcome'],'replacement':value});report.setdefault('DOM3',[]).append(value);save(Path(out)/'DOM3-OPEN.json',report['DOM3'])
def verify_report(d,ids):
 from collections import Counter
 assert d['status']=='PASS'and type(d['backendExit'])is int and d['backendExit']==0 and not d['scriptErrors'],'CURRENT_PARENT_FAILURE'
 assert Counter(r['id']for r in d['checks'])==Counter(ids),'CURRENT_PARENT_EXACT_INVENTORY'
 dom3={'confirmations-not-prefilled-'+t for t in('light','dark')};history={'historical-reason-and-explicit-checkboxes-'+t for t in('light','dark')};route={'exact-history-new-tab','parent-card-stays-open','history-documents-available'};seen=set()
 for row in d['checks']:
  identifier=row['id']
  if identifier not in dom3|history|route:assert row['status']=='PASS','OTHER_CURRENT_ASSERTION_BLOCKING';continue
  assert row['status']=='APPLICABILITY_SATISFIED'and row['originalStatus']in('ERROR','NOT_RUN'),'NO_ORIGINAL_PREDICATE_RELABEL'
  proof=row['replacement'];assert proof['mode']==d['mode']and proof['source']==SOURCE and proof['controllerPID']==d['DOM3Business']['controllerPID'],'CURRENT_PROOF_EXECUTION_BINDING'
  if identifier in dom3:
   assert proof['type']=='DOM3_JOINT_CONFIRMATION_V1'and proof['status']=='PASS'and identifier=='confirmations-not-prefilled-'+proof['theme']and proof['taskID']==d['fixture']['active'],'DOM3_EXACT_BINDING'
   assert proof['originalOutcome']==('ERROR'if proof['theme']=='light'else'NOT_RUN')and proof['states']==[{'result':v,'checked':False,'visible':v=='refutes','required':str(v=='refutes').lower()}for v in('neutral','refutes','confirms','insufficient')],'DOM3_CURRENT_STATES'
  elif identifier in history:
   assert identifier=='historical-reason-and-explicit-checkboxes-'+proof['theme']and proof['taskID']==d['fixture']['terminal'],'HISTORY_EXACT_SLOT_BINDING';verify_history(proof,d['mode'])
  else:verify_supplier(proof,d['mode'],d['fixture']['category'])
  seen.add(identifier)
 assert seen==dom3|history|route and len(d['DOM3'])==2 and len(d['protectedHistory'])==2,'ALL_CURRENT_REPLACEMENT_PROOFS_REQUIRED'
 verify_business(d['DOM3Business'],d['mode'],d['sourceBinding'])
 return {'unchangedOriginalPASS':len(ids)-7,'currentRequirementPASS':7,'retiredOriginalPredicates':7,'retiredOriginalPASS':False,'normativeCurrentSlots':len(ids)}


def verify_business(p,mode,source_binding):
 assert p['type']=='DOM3_ACTUAL_UI_PAYLOAD_COMMITTED_V1'and p['status']=='PASS'and type(p['backendExit'])is int and p['backendExit']==0 and p['mode']==mode and p['source']==SOURCE and p['sourceBinding']==source_binding,'DOM3_FULL_BUSINESS_PROOF_REQUIRED'
 assert [r['result']for r in p['states']]==['neutral','confirms','insufficient','refutes'],'DOM3_FULL_BUSINESS_STATES'
 before=p['transportOwnerBefore'];after=p['transportOwnerAfter'];assert before['synthetic']is True and before['runtimeRemoved']is False and after==dict(before,runtimeRemoved=True)and type(p['childPID'])is int and p['childPID']!=p['controllerPID'],'DOM3_TRANSPORT_CLEANUP_BINDING'
 assert type(p['controllerPID'])is int and p['controllerPID']>0 and p['childPID']>0,'DOM3_PROCESS_IDS'
 from pathlib import PurePosixPath,PureWindowsPath
 cls=PurePosixPath if p['database'].startswith('/')else PureWindowsPath;db=cls(p['database']);runtime=cls(before['runtime']);assert db.is_absolute()and runtime.is_absolute()and '..'not in db.parts and '..'not in runtime.parts and db.parent.parent==runtime/'tmp'and db.parent.name.startswith('pqm-v330-tests-')and runtime.name.startswith('pqm-v330-child-')and db.name=='pqm_sandbox.sqlite3','DOM3_EXACT_ARCHIVED_DATABASE_MAPPING'
 assert len({r['evidenceID']for r in p['states']})==4,'DOM3_DISTINCT_CREATED_DOCUMENTS'
 for r in p['states']:
  assert r['status']=='PASS'and r['HTTP']==200 and r['actualPayload']['identity_verified']is(r['result']=='refutes')and r['actualPayload']['document_verified']is(r['result']=='refutes'),'DOM3_BUSINESS_FLAGS'
  c=r['committed'];matches=[e for e in c['evidence']if e['id']==r['evidenceID']];assert len(matches)==1,'DOM3_EXACT_COMMITTED_EVIDENCE';e=matches[0];payload=r['actualPayload'];assert e['document_number']==r['documentNumber']==payload['incoming_number']and e['source_task_id']==p['fixture']['active']==c['task']['id']and e['recorded_by']=='v330.admin'and e['information_result']==payload['information_result']==r['result']and e['evidence_url']==payload['reference_url'],'DOM3_BUSINESS_DOCUMENT'
  assert e['check_id']==c['check']['id']==json.loads(c['task']['source_context'])['nazk_check_id']and c['check']['person_tax_id']==payload['expected_tax_id']and c['check']['manager_id']==payload['expected_manager_id'],'DOM3_BUSINESS_PERSON_BINDING'
  assert r['proofsForEvidence']==[x for x in c['proofs']if x['evidence_id']==e['id']]and any(x['event_type']=='information_processed_v332'and json.loads(x['details_json']).get('evidence_id')==e['id']for x in c['events']),'DOM3_COMMITTED_EVENT_PROOF_BINDING'
  if r['result']=='refutes':
   assert r['negativeUnsetConsent']['committedEvidenceUnchanged']is True and r['negativeUnsetConsent']['committedProofsUnchanged']is True and r['proofsForEvidence'],'DOM3_BUSINESS_MISSING_NEGATIVE'
   assert all(x['evidence_id']==e['id']and x['check_id']==e['check_id']and x['tax_id']==c['check']['person_tax_id']and x['document_url']==e['evidence_url']and x['actor']=='v330.admin'and x['supplier_code']==c['task']['supplier_code']and x['kind']=='certificate'and x['certificate_date']==payload['certificate_date']for x in r['proofsForEvidence']),'DOM3_BUSINESS_PERSON_DOCUMENT'
  else:assert not r['proofsForEvidence'],'DOM3_NONREFUTING_PROOF_FORBIDDEN'
def phase_applicability(out):
 out=Path(out);spec=json.loads((Path(__file__).parent/'native-spec.json').read_bytes());proofs=[]
 for mode in('production','sandbox'):
  path=out/'native'/('parent_browser-'+mode)/'results.json';d=json.loads(path.read_bytes());accounting=verify_report(d,spec['parent_browser'][mode]);proofs.append({'mode':mode,'reportSHA256':hashlib.sha256(path.read_bytes()).hexdigest(),'accounting':accounting})
 return {'type':'V332_EXACT_CURRENT_UI_REQUIREMENTS_V2','source':SOURCE,'unchangedOriginalPASS':86,'currentRequirementPASS':14,'retiredOriginalPredicates':14,'retiredOriginalPASS':False,'normativeParentSlots':100,'proofs':proofs}


def _history_rows(ready,out,source,tid):
 transport=json.loads((Path(out)/'backend/OWNER.json').read_bytes());runtime=Path(transport['runtime']).resolve(strict=True);db=(Path(ready['temp'])/'pqm_sandbox.sqlite3').resolve(strict=True)
 assert transport['synthetic']is True and transport['runtimeRemoved']is False and Path(transport['source']).resolve()==Path(source).resolve()and Path(transport['jobScript']).resolve()==Path(source)/'validation/v332_browser_fixture.py','HISTORY_OWN_TRANSPORT'
 assert db.parent.parent==runtime/'tmp'and db.parent.name.startswith('pqm-v330-tests-')and db.name=='pqm_sandbox.sqlite3'and not db.is_symlink(),'HISTORY_EXACT_DB_MAPPING'
 with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))as con:
  con.row_factory=sqlite3.Row;task=dict(con.execute('SELECT * FROM operational_tasks WHERE id=?',(tid,)).fetchone());cid=json.loads(task['source_context'])['nazk_check_id'];check=dict(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone());evidence=[dict(r)for r in con.execute('SELECT * FROM supplier_nazk_check_evidence WHERE check_id=? ORDER BY id',(cid,))];proofs=[dict(r)for r in con.execute('SELECT * FROM nazk_v33_proofs WHERE check_id=? ORDER BY id',(cid,))];events=[dict(r)for r in con.execute('SELECT * FROM supplier_nazk_check_events WHERE check_id=? ORDER BY id',(cid,))]
 return {'database':str(db),'transportOwner':transport,'task':task,'check':check,'evidence':evidence,'proofs':proofs,'events':events}

def protected_history_check(page,ctx,url,ready,out,source,report,theme):
 tid=ready['terminal'];detail=ctx.request.get(url+'/api/operational-tasks/'+tid);assert detail.status==200;before_detail=detail.json();before=_history_rows(ready,out,source,tid)
 assert before_detail['id']==tid and before_detail['status']=='completed'and before_detail['information_permissions']['protected']is True,'HISTORY_AUTHORIZED_TERMINAL'
 roots=[r for r in before_detail['responses']if r['used_for_final_decisions']];assert len(roots)==1,'HISTORY_EXACT_CONSUMED_ROOT';original=roots[0];root=original['canonical_root_key'];assert root.startswith('e:')and original['canonical_edit_context']['person_tax_id']==before['check']['person_tax_id'],'HISTORY_EXACT_PERSON_ROOT'
 control=page.locator('#operationalTaskBody .operational-edit-response[data-canonical-root="'+root+'"]');assert control.count()==1 and control.is_visible()and control.get_attribute('aria-label')=='Уточнити історичний доказ','HISTORY_CURRENT_ENTRYPOINT';control.click()
 form=page.locator('#operationalTaskBody .v332-information-form');form.wait_for();joint=form.locator('[data-information-document]');assert joint.count()==1 and joint.is_visible()and not joint.is_checked()and form.get_attribute('data-task-id')==tid,'HISTORY_NO_PREFILLED_CONSENT'
 assert form.locator('[data-op="information_result"]').input_value()=='refutes','HISTORY_REFUTING_FORM'
 label=joint.locator('..').inner_text();assert 'особу'in label and 'документ'in label,'HISTORY_JOINT_SEMANTICS'
 form.locator('[data-op="incoming_number"]').fill('HISTORY-'+theme)
 endpoint=url+'/api/operational-tasks/'+tid+'/responses/'+root.replace(':','')
 with page.expect_response(lambda r:r.url==endpoint+'/preview'and r.request.method=='POST')as pending:form.locator('[data-inline-save]').click()
 denied=pending.value;assert denied.status in(400,409)and _history_rows(ready,out,source,tid)==before,'HISTORY_UNCONSENTED_BLOCKING'
 joint.check()
 with page.expect_response(lambda r:r.url==endpoint+'/preview'and r.request.method=='POST')as pending:form.locator('[data-inline-save]').click()
 preview_response=pending.value;assert preview_response.status==200,'HISTORY_ACTUAL_PREVIEW';preview=preview_response.json();payload=preview_response.request.post_data_json
 assert preview['canonical_root_key']==root and preview['canonical_version']==original['canonical_version']and preview['consumed']is True and preview['requires_protected_confirmation']is True,'HISTORY_PREVIEW_EXACT_VERSION'
 reason=form.locator('[data-impact-reason]');consent=form.locator('[data-impact-confirm]');reason.wait_for();assert reason.is_visible()and consent.is_visible()and reason.input_value()==''and not consent.is_checked(),'HISTORY_REQUIRED_REASON_EXPLICIT_UNCHECKED'
 negatives=[{'name':'joint-unchecked','http':denied.status}]
 for name,change in [('missing-impact-consent',{'impact_confirmed':False,'protected_reason':'Addressed reason'}),('missing-reason',{'impact_confirmed':True,'protected_reason':''}),('foreign-person',{'expected_tax_id':'9999999999','impact_confirmed':True,'protected_reason':'Addressed reason'}),('stale-version',{'expected_version':-1,'impact_confirmed':True,'protected_reason':'Addressed reason'})]:
  request={**payload,'impact_token':preview['impact_token'],**change};response=ctx.request.patch(endpoint,data=request);assert response.status in(400,403,409)and _history_rows(ready,out,source,tid)==before,'HISTORY_NEGATIVE_'+name;negatives.append({'name':name,'http':response.status,'committedUnchanged':True,'request':request,'body':response.json()})
 anon=ctx.browser.new_context();response=anon.request.patch(endpoint,data={**payload,'impact_token':preview['impact_token'],'impact_confirmed':True,'protected_reason':'Addressed reason'});anon.close();assert response.status in(401,403)and _history_rows(ready,out,source,tid)==before,'HISTORY_AUTHORIZATION';negatives.append({'name':'anonymous','http':response.status,'committedUnchanged':True})
 reason.fill('Addressed protected historical clarification '+theme);consent.check();assert joint.is_checked(),'HISTORY_JOINT_STILL_EXPLICIT'
 page.screenshot(path=str(Path(out)/('protected-history-'+theme+'.png')))
 with page.expect_response(lambda r:r.url==endpoint and r.request.method=='PATCH')as pending:form.locator('[data-inline-save]').click()
 saved=pending.value;assert saved.status==200,'HISTORY_PROTECTED_SAVE';actual=saved.request.post_data_json;after_detail=ctx.request.get(url+'/api/operational-tasks/'+tid).json();after=_history_rows(ready,out,source,tid)
 current=[r for r in after_detail['responses']if r['canonical_root_key']==root];assert len(current)==1,'HISTORY_ROOT_NO_DUPLICATE';current=current[0]
 save(Path(out)/('PROTECTED-COMMIT-RAW-'+theme+'.json'),{'before':before,'after':after,'original':original,'current':current,'payload':actual,'HTTP':saved.status})
 assert isinstance(current['canonical_version'],str)and current['canonical_version']!=original['canonical_version']and current['canonical_version_count']==original['canonical_version_count']+1 and current['canonical_current_key']!=original['canonical_current_key']and current['canonical_edit_context']['person_tax_id']==original['canonical_edit_context']['person_tax_id'],'HISTORY_NEW_CURRENT_VERSION_SAME_PERSON'
 assert all(r in after['evidence']for r in before['evidence'])and all(r in after['proofs']for r in before['proofs'])and all(r in after['events']for r in before['events']),'HISTORY_ORIGINAL_EVIDENCE_IMMUTABLE'
 assert after['task']['status']==before['task']['status']=='completed'and after['check']['person_tax_id']==before['check']['person_tax_id']and after['check']['result']==before['check']['result'],'HISTORY_PROTECTED_COMPLETED_RESULT'
 assert actual['identity_verified']is True and actual['document_verified']is True and actual['impact_confirmed']is True and actual['protected_reason'].strip()and actual['expected_tax_id']==before['check']['person_tax_id']and actual['expected_manager_id']==before['check']['manager_id'],'HISTORY_ACTUAL_CONSENT_PERSON_PAYLOAD'
 record={'type':'PROTECTED_HISTORY_CURRENT_UI_V1','source':SOURCE,'mode':report['mode'],'theme':theme,'taskID':tid,'controllerPID':os.getpid(),'root':root,'originalResponse':original,'currentResponse':current,'beforeDetail':before_detail,'afterDetail':after_detail,'before':before,'after':after,'preview':preview,'payload':actual,'HTTP':saved.status,'negativeControls':negatives,'jointInitiallyUnchecked':True,'impactInitiallyUnchecked':True,'reasonInitiallyEmpty':True,'status':'PASS'}
 report.setdefault('protectedHistory',[]).append(record);report['checks'].append({'id':'historical-reason-and-explicit-checkboxes-'+theme,'status':'APPLICABILITY_SATISFIED','originalStatus':'ERROR'if theme=='light'else'NOT_RUN','replacement':record});save(Path(out)/'PROTECTED-HISTORY.json',report['protectedHistory'])

def supplier_history_checks(page,ctx,url,ready,out,source,report):
 from urllib.parse import parse_qs,urlsplit
 code=ready['category'];page.evaluate('(code)=>openSupplierProfile(code)',code);button=page.locator('#supplierAllApplications');button.wait_for();assert button.count()==1 and button.is_visible(),'SUPPLIER_HISTORY_EXACT_ENTRYPOINT'
 parent_url=page.url;parent_code=page.locator('#supplierProfileBody').get_attribute('data-supplier-code');assert parent_code==code,'SUPPLIER_HISTORY_PARENT_IDENTITY'
 responses=[]
 def capture(r):
  if urlsplit(r.url).path=='/api/application-history':responses.append(r)
 ctx.on('response',capture)
 with page.expect_popup()as popup:button.click()
 child=popup.value;child.wait_for_load_state('networkidle');child.locator('#historyRows [data-history-docs]').first.wait_for();query=parse_qs(urlsplit(child.url).query)
 candidates=[r for r in responses if parse_qs(urlsplit(r.url).query).get('code')==[code]and parse_qs(urlsplit(r.url).query).get('code_exact')==['1']];assert candidates,'SUPPLIER_EXACT_ACTUAL_HTTP_QUERY';response=candidates[-1];data=response.json();params=parse_qs(urlsplit(response.url).query);items=data['items']
 assert response.status==200 and items and query.get('view')==['history']and query.get('supplier_code')==[code]and 'submission_id'not in query and params.get('code_exact')==['1']and all(r['supplier_code']==code for r in items),'SUPPLIER_EXACT_NO_FOREIGN_RESULTS'
 dom_codes=child.locator('#historyRows td[data-history-column="code"]').all_text_contents();assert len(dom_codes)==len(items)and all(c.strip()==code for c in dom_codes)and child.locator('[data-history="code"]').input_value()==code,'SUPPLIER_EXACT_ACTUAL_VISIBLE_ROWS'
 assert page.locator('#supplierProfileDialog').evaluate('(e)=>e.open')and page.url==parent_url and page.locator('#supplierProfileBody').get_attribute('data-supplier-code')==parent_code,'SUPPLIER_HISTORY_PARENT_RETAINED'
 docs=child.locator('[data-history-docs]');assert docs.count()==len(items)and docs.first.is_visible(),'SUPPLIER_HISTORY_DOCUMENT_CONTROLS';docs.first.click();child.locator('#docsDialog').wait_for();assert child.locator('#docsDialog').evaluate('(e)=>e.open'),'SUPPLIER_HISTORY_DOCUMENTS_OPEN'
 child.screenshot(path=str(Path(out)/'supplier-exact-history.png'))
 expected_urls={d['url']for d in items[0]['documents']};links=child.locator('#docsDialog a[href]').evaluate_all('(es)=>es.map(e=>({href:e.href,visible:!!e.getClientRects().length}))');assert expected_urls and all(any(r['href']==u and r['visible']for r in links)for u in expected_urls),'SUPPLIER_HISTORY_EXACT_DOCUMENT_LINKS'
 record={'type':'F58_SUPPLIER_EXACT_HISTORY_V1','source':SOURCE,'mode':report['mode'],'controllerPID':os.getpid(),'supplierCode':code,'parentCode':parent_code,'parentURL':parent_url,'childURL':child.url,'actualRequestURL':response.url,'actualHTTP':response.status,'actualResponse':data,'visibleCodes':dom_codes,'parentRetained':True,'documentControls':docs.count(),'documentsDialogOpen':True,'actualDocumentLinks':links,'status':'PASS'}
 report['supplierHistory']=record
 for identifier in('exact-history-new-tab','parent-card-stays-open','history-documents-available'):report['checks'].append({'id':identifier,'status':'APPLICABILITY_SATISFIED','originalStatus':'ERROR'if identifier=='exact-history-new-tab'else'NOT_RUN','replacement':record})
 save(Path(out)/'SUPPLIER-HISTORY.json',record);ctx.remove_listener('response',capture);child.close()


def verify_history(p,mode):
 assert p['type']=='PROTECTED_HISTORY_CURRENT_UI_V1'and p['source']==SOURCE and p['mode']==mode and p['status']=='PASS'and p['theme']in('light','dark')and type(p['controllerPID'])is int and p['controllerPID']>0 and p['HTTP']==200,'HISTORY_TYPED_BINDING'
 b,a=p['before'],p['after'];old,new=p['originalResponse'],p['currentResponse'];tid=p['taskID'];payload=p['payload'];root=p['root'];preview=p['preview']
 assert b['task']['id']==a['task']['id']==p['beforeDetail']['id']==p['afterDetail']['id']==tid and b['task']['status']==a['task']['status']=='completed','HISTORY_SAME_TERMINAL_TASK'
 assert p['beforeDetail']['information_permissions']['protected']is True and old['used_for_final_decisions']is True and old['canonical_root_key']==new['canonical_root_key']==preview['canonical_root_key']==root,'HISTORY_EXACT_AUTH_ROOT'
 assert preview['canonical_version']==old['canonical_version']and new['canonical_version']!=old['canonical_version']and new['canonical_version_count']==old['canonical_version_count']+1 and new['canonical_current_key']!=old['canonical_current_key'],'HISTORY_TYPED_CURRENT_VERSION'
 assert b['check']['person_tax_id']==a['check']['person_tax_id']==old['canonical_edit_context']['person_tax_id']==new['canonical_edit_context']['person_tax_id']==payload['expected_tax_id']and b['check']['manager_id']==payload['expected_manager_id'],'HISTORY_TYPED_PERSON_IDENTITY'
 assert old['canonical_current_key']in {r['key']for r in new['canonical_versions']}and any(r['current']and r['key']==new['canonical_current_key']for r in new['canonical_versions']),'HISTORY_VERSION_CHAIN'
 assert all(r in a['evidence']for r in b['evidence'])and all(r in a['proofs']for r in b['proofs'])and all(r in a['events']for r in b['events'])and b['check']['result']==a['check']['result'],'HISTORY_TYPED_IMMUTABLE_OLD_PROOF'
 current_id=int(new['canonical_current_key'].removeprefix('e:'));evidence=next(r for r in a['evidence']if r['id']==current_id);proof_ids={r['id']for r in new['proofs']};proofs=[r for r in a['proofs']if r['id']in proof_ids];version_events=[json.loads(r['details_json'])for r in a['events']if r['event_type']=='document_version_recorded'and json.loads(r['details_json']).get('evidence_id')==current_id];assert len(proofs)==len(proof_ids)and len(version_events)==1 and version_events[0]['canonical_root_key']==root and version_events[0]['previous_key']==old['canonical_current_key']and set(version_events[0]['proof_ids'])==proof_ids,'HISTORY_EXACT_VERSION_EVENT_PROOF_BINDING'
 assert evidence['source_task_id']==tid and evidence['recorded_by']=='v330.admin'and evidence['check_id']==b['check']['id']and evidence['document_number']==payload['incoming_number']and proofs and all(r['tax_id']==payload['expected_tax_id']and r['document_url']==evidence['evidence_url']and r['actor']=='v330.admin'for r in proofs),'HISTORY_TYPED_COMMITTED_CURRENT_PROOF'
 assert p['jointInitiallyUnchecked']is True and p['impactInitiallyUnchecked']is True and p['reasonInitiallyEmpty']is True and payload['identity_verified']is True and payload['document_verified']is True and payload['impact_confirmed']is True and payload['protected_reason'].strip()and payload['impact_token']==preview['impact_token']and preview['requires_protected_confirmation']is True,'HISTORY_TYPED_EXPLICIT_CONSENT_REASON'
 negatives=p['negativeControls'];assert [r['name']for r in negatives]==['joint-unchecked','missing-impact-consent','missing-reason','foreign-person','stale-version','anonymous']and all(r['http']in(400,401,403,409)for r in negatives)and all(r.get('committedUnchanged',False)is True for r in negatives[1:]),'HISTORY_TYPED_REQUIRED_NEGATIVES'
 from pathlib import PureWindowsPath,PurePosixPath
 cls=PurePosixPath if b['database'].startswith('/')else PureWindowsPath;db=cls(b['database']);runtime=cls(b['transportOwner']['runtime']);assert b['database']==a['database']and b['transportOwner']==a['transportOwner']and b['transportOwner']['synthetic']is True and b['transportOwner']['runtimeRemoved']is False and db.parent.parent==runtime/'tmp'and db.name=='pqm_sandbox.sqlite3'and '..'not in db.parts,'HISTORY_TYPED_OWN_DATABASE'
 return True

def verify_supplier(p,mode,code):
 from urllib.parse import urlsplit,parse_qs
 assert p['type']=='F58_SUPPLIER_EXACT_HISTORY_V1'and p['source']==SOURCE and p['mode']==mode and p['status']=='PASS'and type(p['controllerPID'])is int and p['controllerPID']>0 and p['actualHTTP']==200,'SUPPLIER_TYPED_BINDING'
 assert p['supplierCode']==p['parentCode']==code and p['parentRetained']is True,'SUPPLIER_TYPED_PARENT_IDENTITY'
 child=urlsplit(p['childURL']);parent=urlsplit(p['parentURL']);request=urlsplit(p['actualRequestURL']);q=parse_qs(request.query);route=parse_qs(child.query)
 assert(child.scheme,child.netloc)==(parent.scheme,parent.netloc)==(request.scheme,request.netloc)and child.hostname in('127.0.0.1','localhost','::1')and route.get('view')==['history']and route.get('supplier_code')==[code]and 'submission_id'not in route and request.path=='/api/application-history'and q.get('code')==[code]and q.get('code_exact')==['1']and 'submission_id'not in q,'SUPPLIER_TYPED_EXACT_ROUTE'
 items=p['actualResponse']['items'];assert items and all(r['supplier_code']==code for r in items)and len(p['visibleCodes'])==len(items)and all(c.strip()==code for c in p['visibleCodes']),'SUPPLIER_TYPED_NO_FOREIGN_RESULTS'
 assert p['documentControls']==len(items)and p['documentsDialogOpen']is True,'SUPPLIER_TYPED_DOCUMENT_AVAILABILITY'
 urls={d['url']for d in items[0]['documents']};assert urls and all(any(r['href']==u and r['visible']is True for r in p['actualDocumentLinks'])for u in urls),'SUPPLIER_TYPED_EXACT_DOCUMENT_LINKS'
 return True
