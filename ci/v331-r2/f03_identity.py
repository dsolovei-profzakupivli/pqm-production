"""F1 exact original F03 identity predicates; no change to shared assertions/accounting."""
from collections import Counter
from pathlib import Path
import hashlib,json
F03='__main__.Current.test_F03_other_sources_specific_records_not_certificate_dates'
TREES={'productTree':'119cc0da184b7dfb45b97dcfaf2ae975583d0e5e','validationTree':'52c28d449c3722c5137957ab58431f1f71b401c5','compositeTree':'b4aea239eb84221d3986c3f04600c0b43d990502'}
def sha(b):return hashlib.sha256(b).hexdigest()
def verify_identity(bundle,*,mode,test_sha256):
 assert mode in('production','sandbox')and bundle['binding']['mode']==mode and bundle['binding']['version']=='final','MODE_OR_SOURCE_VERSION'
 assert bundle['binding']['trees']==TREES and bundle['testSHA256']==test_sha256,'EXACT_FROZEN_SOURCE_TEST'
 raw=bundle['original'];assert raw['expectedIds']==raw['collectedIds']==[F03]and raw['testsRun']==raw['expectedCount']==1 and type(raw['testsRun'])is int and raw['complete']is True,'ORIGINAL_INVENTORY'
 assert len(raw['outcomes'])==1 and raw['outcomes'][0]['id']==F03,'ORIGINAL_OUTCOME'
 row=raw['outcomes'][0];code=bundle['originalExitCode'];assert type(code)is int,'ORIGINAL_EXIT_TYPE'
 if row['status']=='FAIL':
  assert raw['status']=='FAIL'and code==1 and "AssertionError: '0' != '1'"in row['detail']and 'line 61, in test_F03_other_sources_specific_records_not_certificate_dates'in row['detail'],'EXACT_POSITIONAL_FAILURE_ONLY'
 elif row['status']=='PASS':assert raw['status']=='PASS'and code==0,'ORIGINAL_PASS_EXIT'
 else:raise AssertionError('ORIGINAL_ERROR_SKIP_NOT_TREATED')
 posts=[r for r in bundle['http']if r['method']=='POST'and r['path'].endswith('/responses')];assert len(posts)==2,'EXACT_TWO_ACTUAL_CREATES'
 states=bundle['committed'];assert len(states)==6 and all(s['committedIndependentConnection']is True for s in states),'COMMITTED_READBACK_REQUIRED'
 before=[s for s in states if s['tag'].startswith('before-response-')];after=[s for s in states if s['tag'].startswith('after-response-')];assert len(before)==len(after)==2,'EXACT_COMMIT_BOUNDARIES'
 assert not before[0]['rows']['supplier_nazk_check_evidence']and not before[0]['rows']['nazk_v33_proofs'],'INITIAL_EMPTY_EVIDENCE'
 assert {str(r['source_id'])for r in before[0]['rows']['nazk_registry']}=={'0','1'},'EXACT_F03_NAZK_RECORDS'
 created=[];previous_ids=set();preserved=[];proof_ids=[];task_id=None
 for index,(event,old,new)in enumerate(zip(posts,before,after)):
  selected=str(index);request=event['request'];card=event['response'];assert event['HTTP']==200,'ACTUAL_RESPONSE_ADMISSION'
  assert request['information_source']==('nazk_reply'if index==0 else'court_review')and request['record_ids']==[selected]and request['certificate_date']=='2099-01-01','EXACT_OTHER_SOURCE_REQUEST'
  assert request['identity_verified']is True and request['document_verified']is True,'EXPLICIT_DOCUMENT_AND_IDENTITY'
  task_id=task_id or card['id'];assert card['id']==task_id and event['path']=='/api/operational-tasks/'+task_id+'/responses','ACTUAL_TASK_REQUEST_BINDING'
  responses=card['responses'];ids=[r['id']for r in responses];assert all(type(id)is int for id in ids)and len(ids)==len(set(ids))==index+1,'DUPLICATE_OR_MISSING_RESPONSE'
  difference=set(ids)-previous_ids;assert len(difference)==1 and previous_ids.issubset(ids),'NEW_RESPONSE_IDENTITY'
  eid=difference.pop();current=next(r for r in responses if r['id']==eid);root='e:'+str(eid)
  assert current['canonical_root_key']==current['canonical_current_key']==root and current['canonical_root_id']==current['canonical_id']==eid,'CANONICAL_ROOT_CURRENT_BINDING'
  assert current['canonical_version_count']==len(current['canonical_versions'])==1 and not current['canonical_edit_history'],'EXACT_UNDUPLICATED_VERSION_HISTORY'
  version=current['canonical_versions'][0];assert version['key']==root and version['current']is True,'CURRENT_VERSION_KEY'
  db=new['rows'];records=db['supplier_nazk_check_evidence'];proofs=db['nazk_v33_proofs'];assert len(records)==len(proofs)==index+1,'COMMITTED_ROW_COUNTS'
  ev=next(r for r in records if r['id']==eid);check=ev['check_id'];graph=new['canonicalGraphs'][str(check)]
  assert graph['root_of'][root]==root and graph['nodes'][root]==ev==version['document'],'COMMITTED_ROOT_VERSION_DOCUMENT'
  token=sha(json.dumps({'root':root,'head':root,'event':graph['revisions'].get(root,0),'row':ev},ensure_ascii=False,sort_keys=True).encode())
  assert current['canonical_version']==token,'CANONICAL_VERSION_IDENTITY'
  assert len(current['proofs'])==1,'EXACT_NEW_PROOF';pr=current['proofs'][0];stored=next(p for p in proofs if p['id']==pr['id'])
  assert type(pr['id'])is int and stored['evidence_id']==eid and stored['check_id']==check and stored['supplier_code']=='00123456'and stored['manager_id']==request['expected_manager_id'],'COMMITTED_PROOF_EVIDENCE_MANAGER'
  assert pr['kind']==stored['kind']=='person_mismatch'and pr['source_id']==stored['source_id']==selected,'EXACT_SOURCE_ID_1_UNCHANGED'
  assert pr['fingerprint']==stored['fingerprint']==request['record_fingerprints'][selected],'EXACT_SELECTED_FINGERPRINT'
  fact=next(f for f in db['nazk_v33_facts']if f['check_id']==check and f['source_id']==selected)
  assert fact['fingerprint']==pr['fingerprint']and pr['id']in graph['active_by_root'][root]and pr['id']in graph['active_proof_ids'],'ACTUAL_SELECTED_FACT_AND_EFFECTIVE_PROOF'
  assert stored['tax_id']==request['expected_tax_id']==graph['manager']['manager_tax_id']and stored['manager_id']==graph['check']['manager_id'],'COMMITTED_PERSON_BINDING'
  assert stored['actor']==ev['recorded_by']=='v330.admin'and ev['source_task_id']==task_id,'ACTUAL_ACTOR_TASK_BINDING'
  assert current['covered_source_ids']==[selected]and card['nazk_record_coverage'][selected]==[pr['id']],'SELECTED_RECORD_ONLY'
  assert pr['id']not in proof_ids,'NEW_PROOF_IDENTITY'
  if index==0:assert card['nazk_record_coverage']['1']==[],'NO_CERTIFICATE_DATE_WIDE_COVERAGE'
  else:
   assert card['nazk_record_coverage']['0']==[proof_ids[0]],'PREVIOUS_RECORD_BINDING'
   for table in('supplier_nazk_check_evidence','nazk_v33_proofs'):
    oldrows=before[1]['rows'][table];old_ids={r['id']for r in oldrows};assert [r for r in db[table]if r['id']in old_ids]==oldrows,'PREVIOUS_HISTORY_CHANGED'
   old_response=next(r for r in responses if r['id']==created[0]['responseID'])
   assert old_response['canonical_root_key']==created[0]['root']and old_response['canonical_version']==created[0]['version']and old_response['proofs']==preserved[0]['proofs'],'PREVIOUS_API_PROOF_VERSION_CHANGED'
  assert card['status']=='in_progress','PRIMARY_COMPLETION_MUST_BE_EXPLICIT'
  created.append({'responseID':eid,'root':root,'version':token,'proofID':pr['id'],'source_id':selected,'fingerprint':pr['fingerprint'],'observedArrayPosition':ids.index(eid)})
  previous_ids=set(ids);proof_ids.append(pr['id']);preserved.append(current)
 end=states[-1]['rows'];pre=states[-2]['rows'];assert len(end['supplier_nazk_check_evidence'])==len(end['nazk_v33_proofs'])==2,'NO_LOSS_OR_DUPLICATE_AFTER_RECONCILE'
 assert end['supplier_nazk_check_evidence']==pre['supplier_nazk_check_evidence']and end['nazk_v33_proofs']==pre['nazk_v33_proofs'],'HISTORY_PRESERVED_AFTER_RECONCILE'
 rec=bundle['reconciliation'];assert rec['HTTP']==200 and rec['reconcileReturn']['record_coverage']=={'0':[proof_ids[0]],'1':[proof_ids[1]]}and rec['reconcileReturn']['uncovered_records']==[],'COMMITTED_RECONCILIATION_COVERAGE'
 assert rec['reconcileReturn']['created']==rec['reconcileReturn']['checks_created']==rec['reconcileReturn']['completed']==0 and rec['card']['status']=='in_progress','NO_NEW_CYCLE_OR_IMPLICIT_COMPLETION'
 assert rec['card']['id']==task_id and rec['card']['nazk_record_coverage']=={'0':[proof_ids[0]],'1':[proof_ids[1]]},'RECONCILIATION_TASK_BINDING'
 assert any(c['function']=='reconcile'for c in bundle['calls']),'ACTUAL_RECONCILIATION_CALL_REQUIRED'
 return {'kind':'F03_IDENTITY_CONFIRMATION_V1','mode':mode,'identityBasedConfirmation':'PASS','businessExpectedSourceID':'1','originalPositionalOutcome':row['status'],'originalExitCode':code,'originalFAILReclassified':False,'responses':created,'originalTestSHA256':test_sha256,'source':TREES,'actualLinux':False,'activeEligibilityRuleSatisfied':False,'ordinaryGateAuthorized':False}

def load(p):return json.loads(Path(p).read_bytes())
def file_sha(p):return sha(Path(p).read_bytes())
def verify_group(target,group,owner,*,strict_linux=True):
 target=Path(target);raw=load(target/'results.json');ids=group['requiredIDs'];policy=load(Path(__file__).parent/'f03-policy.json')
 assert group['group']=='current'and group['mode']in('production','sandbox')and len(ids)==25 and ids.count(F03)==1
 assert raw['testsRun']==raw['expectedCount']==len(ids)and type(raw['testsRun'])is int and raw['complete']is True
 assert Counter(raw['expectedIds'])==Counter(raw['collectedIds'])==Counter(r['id']for r in raw['outcomes'])==Counter(ids),'ORIGINAL25_EXACT_INVENTORY'
 failures=[r for r in raw['outcomes']if r['status']!='PASS'];assert len(failures)<=1 and all(r['id']==F03 and r['status']=='FAIL'for r in failures),'ONLY_F03_POSITIONAL_FAIL_ALLOWED'
 process=load(target.parent.parent/'launch'/target.name/'PROCESS.json');code=1 if failures else 0
 assert type(process['exitCode'])is int and process['exitCode']==code and raw['status']==('FAIL'if failures else'PASS')and not process.get('timedOut',False),'ORIGINAL_CHILD_EXIT_PRESERVED'
 bundle=load(target/'F03-BUNDLE.json');ctx=bundle['context'];entry=load(target/'CHILD-ENTRY.json');launch=load(target/'LAUNCH-CONTEXT.json');own=load(target/'OWNER.json');clean=load(target/'CLEANUP.json')
 assert ctx['owner']==entry['owner']==launch['owner']==owner and ctx['mode']==group['mode']and ctx['phase']=='methods'and type(ctx['pid'])is int and ctx['pid']==entry['pid']==process['pid'],'SAME_EXECUTION_OWNER_PID'
 assert ctx['sourceFileSHA256']==bundle['testSHA256']==policy['F1']['originalTestFileSHA256'],'EXACT_OBSERVED_TEST_SOURCE'
 assert bundle['originalGroupSHA256']==file_sha(target/'results.json')and bundle['originalGroupExitCode']==code,'SAME_ORIGINAL_GROUP_REPORT'
 case=next(r for r in raw['outcomes']if r['id']==F03);assert bundle['original']['outcomes']==[case],'ORIGINAL_F03_NOT_REWRITTEN'
 assert clean['status']=='PASS'and clean['runtimeRemoved']is True and clean['cleanupError']is None and own['runtimeRemoved']is True and own['synthetic']is True and own['source']=='/candidate','CLEANUP_AND_SOURCE_BOUNDARY'
 if code:
  primary=clean['primaryFailure'];assert primary['type']=='SystemExit'and primary['traceback'].rstrip().endswith('SystemExit: 1'),'ONLY_PRESERVED_EXPECTED_PRIMARY_FAILURE'
 else:assert clean['primaryFailure']is None
 runtime=Path(own['runtime']);database=Path(ctx['database']);assert database.is_absolute()and database.is_relative_to(runtime/'tmp'),'SAME_OWNED_DATABASE'
 assert Path(launch['base'])==target and Path(ctx['environment']['PQM_V330_JOB_HOME'])==target and all(s['pid']==ctx['pid']and s['database']==ctx['database']for s in bundle['committed']),'SAME_CASE_DB_READBACK'
 if strict_linux:
  assert ctx['actualLinux']is True and ctx['uid']==ctx['gid']==10001 and runtime.is_relative_to(Path(launch['tmp']))and runtime.name.startswith('pqm-v330-child-'),'ACTUAL_LINUX_PRIVATE_RUNTIME'
  assert ctx['environment']['HOME']==launch['home']and all(ctx['environment'][k]==str(runtime/'tmp')for k in('TMP','TEMP','TMPDIR'))and entry['phase']=='methods','UNCHANGED_PRIVATE_ENVIRONMENT'
  assert own['jobScript']=='/execution/adapters/f03_observed.py'and process['argv']==['/execution/adapters/transport_child.py','/execution/adapters/f03_observed.py',group['mode'],str(target/'results.json')],'EXACT_OBSERVER_DISPATCH'
 proof=verify_identity(bundle,mode=group['mode'],test_sha256=policy['F1']['originalTestFileSHA256']);proof.update(kind='F03_IDENTITY_CONFIRMATION_V1',actualLinux=ctx['actualLinux'],owner=ctx['owner'],pid=ctx['pid'],database=ctx['database'],originalGroupSHA256=bundle['originalGroupSHA256'],observerSHA256=file_sha(Path(__file__).parent/'adapters/f03_observed.py'))
 assert load(target/'F03-IDENTITY.json')==proof,'IDENTITY_RECEIPT_RECOMPUTED'
 return {'status':'PASS','kind':'F03_APPLICABILITY_V1','mode':group['mode'],'originalTestsRun':25,'originalCounts':dict(Counter(r['status']for r in raw['outcomes'])),'originalChildExitCode':code,'identityConfirmationID':group['mode']+'|F03.created-response-identity-v1','identityConfirmation':'PASS','originalFAILReclassified':False,'rawResultSHA256':file_sha(target/'results.json'),'bundleSHA256':file_sha(target/'F03-BUNDLE.json'),'identitySHA256':file_sha(target/'F03-IDENTITY.json')}

def verify_methods(gate,proof,owner):
 from validation.v330_gate_accounting_v3 import actual
 from validation.v330_gate_artifacts_v3 import inventory
 gate=Path(gate);plan=load(gate/'PLAN.json');report=load(gate/'GATE-RESULT.json');manifest=load(gate/'ARTIFACTS.json');groups=proof['groups'];counts=Counter();extra=[]
 assert report['status']=='PASS'and report['sourceUnchanged']is True and manifest['complete']is True,'AMENDED_METHODS_NOT_COMPLETE'
 assert [(j['name'],j['expected'])for j in plan['jobs']]==[(j['name'],j['ids'])for j in proof['confirmationIDs']['methods']]
 assert len(report['jobs'])==len(plan['jobs'])==len(groups)==16
 for group,want,row in zip(groups,plan['jobs'],report['jobs']):
  name=group['mode']+'-'+group['group'];target=gate/'native'/name;original=load(target/'results.json');process=load(gate/'launch'/name/'PROCESS.json');expected_kind='f03-applicability-v1'if group['group']=='current'else'unittest'
  assert row['name']==want['name']=='r2-'+name and row['expected']==want['expected']==group['requiredIDs']and row['kind']==want['kind']==expected_kind and row['status']=='PASS'and type(row['exitCode'])is int and row['exitCode']==0
  assert want['relativeResult']==name+'.json'and(gate/(row['name']+'.log')).is_file()
  if group['group']=='current':
   treated=verify_group(target,group,owner);assert load(gate/want['relativeResult'])==treated;extra.append(treated['identityConfirmationID'])
  else:
   actual(original,group['requiredIDs'],process['exitCode']);assert load(gate/want['relativeResult'])==original
   own=load(target/'OWNER.json');clean=load(target/'CLEANUP.json');assert own['synthetic']is True and own['runtimeRemoved']is True and own['source']=='/candidate'and clean['status']=='PASS'and clean['runtimeRemoved']is True and not clean['primaryFailure']
  counts.update(r['status']for r in original['outcomes'])
 assert sum(counts.values())==166 and counts.get('FAIL',0)<=2 and not(counts.keys()-{'PASS','FAIL'})and extra==proof['F1']['identityConfirmationIDs']
 rows=manifest['files'];current=inventory(gate);assert {r['path']for r in rows}=={r['path']for r in current}and len(rows)==len(current),'EXACT_ARTIFACT_INVENTORY'
 for r in rows:
  p=(gate/r['path']).resolve();assert p.is_relative_to(gate.resolve())and p.is_file()and not p.is_symlink()and p.stat().st_size==r['bytes']and file_sha(p)==r['sha256'],'ARTIFACT_BYTES_UNCHANGED'
 return {'status':'PASS','jobs':16,'files':len(rows),'originalMethods':166,'originalCounts':dict(counts),'identityConfirmationIDs':extra,'identityConfirmations':2,'originalFAILReclassified':False}
