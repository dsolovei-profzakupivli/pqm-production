"""F1 exact original F03 identity predicates; no change to shared assertions/accounting."""
from collections import Counter
from pathlib import Path,PurePosixPath
import hashlib,json
F03='__main__.Current.test_F03_other_sources_specific_records_not_certificate_dates'
TREES={'productTree':'8ca57e43ae6bc64b09f5148caaf8aec47ce8dcf6','validationTree':'52c28d449c3722c5137957ab58431f1f71b401c5','compositeTree':'e91c135f02970baba2843df4f0ec925b010934da'}
def sha(b):return hashlib.sha256(b).hexdigest()
def verify_identity(bundle,*,mode,test_sha256):
 assert mode in('production','sandbox')and bundle['binding']['mode']==mode and bundle['binding']['version']=='final','MODE_OR_SOURCE_VERSION'
 assert bundle['binding']['trees']==TREES and bundle['testSHA256']==test_sha256,'EXACT_FROZEN_SOURCE_TEST'
 policy=load(Path(__file__).parent/'f03-policy.json');treatment=policy['F1']['currentTreatment'];assert bundle['currentRequirementTreatment']==treatment and treatment['version']=='F03_CURRENT_REQUIREMENT_V2'and treatment['originalFileSHA256']==test_sha256 and treatment['exactSelectionAssignments']==1 and treatment['allOtherStatementsAssertionsUnchanged']is True and treatment['retiredPositionalExecuted']is False and bundle['originalPositionalPredicate']=='NOT_EXECUTED_SUPERSEDED','F1V2_CURRENT_REQUIREMENT_TREATMENT'
 raw=bundle['current'];assert raw['expectedIds']==raw['collectedIds']==[F03]and raw['testsRun']==raw['expectedCount']==1 and type(raw['testsRun'])is int and raw['complete']is True,'CURRENT_INVENTORY'
 assert len(raw['outcomes'])==1 and raw['outcomes'][0]['id']==F03,'CURRENT_OUTCOME';row=raw['outcomes'][0];code=bundle['currentExitCode'];assert type(code)is int and code==0 and raw['status']==row['status']=='PASS'and row['predicateVersion']=='F03_CURRENT_REQUIREMENT_V2'and row['originalPositionalPredicate']=='NOT_EXECUTED_SUPERSEDED','NO_CURRENT_FAILURE_TOLERATED'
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
 assert bundle['identitySelections']==[{k:r[k]for k in('responseID','root','version','proofID','source_id','fingerprint')}for r in created],'SAME_ACTUAL_IDENTITY_SELECTIONS'
 return {'kind':'F03_CURRENT_REQUIREMENT_V2','mode':mode,'identityBasedConfirmation':'PASS','businessExpectedSourceID':'1','currentOutcome':row['status'],'currentExitCode':code,'retiredPositionalPredicate':'NOT_EXECUTED_SUPERSEDED','historicalOriginalFAILReclassified':False,'responses':created,'originalTestSHA256':test_sha256,'treatment':treatment,'source':TREES,'actualLinux':False,'activeEligibilityRuleSatisfied':False,'ordinaryGateAuthorized':False}


def load(p):return json.loads(Path(p).read_bytes())
def file_sha(p):return sha(Path(p).read_bytes())
def logical_path(value):
 assert isinstance(value,str)and '\\'not in value,'F03_LOGICAL_PATH_TYPE'
 p=PurePosixPath(value)
 assert p.is_absolute()and p.root=='/'and '..'not in p.parts and str(p)==value,'F03_LOGICAL_PATH_CANONICAL'
 return p

def mount_mapping(owner,context,inspect,root_owner):
 assert context['owner']==root_owner==owner and context['phase']==context['case']['id']=='methods','F03_MOUNT_OWNER_CONTEXT'
 assert inspect['Config']['Image']==owner['image']and inspect['Config']['User']=='10001:10001'and inspect['HostConfig']['ReadonlyRootfs']is True,'F03_MOUNT_RUNTIME'
 mounts=inspect['Mounts'];want={'/evidence','/candidate','/execution','/work','/gate-inputs/closure'}
 assert len(mounts)==len(want)and {m['Destination']for m in mounts}==want and all(m['Type']=='bind'for m in mounts),'F03_EXACT_MOUNT_INVENTORY'
 by={m['Destination']:m for m in mounts};evidence=logical_path(by['/evidence']['Source']);root=evidence.parent.parent.parent
 assert evidence==root/'evidence/containers/methods'and root.name=='pqm-v332-r1-'+owner['run']+'-'+owner['attempt'],'F03_OWNED_MOUNT_ROOT'
 assert owner['run'].isdigit()and owner['attempt']=='1','F03_RUN_ATTEMPT_PATH_BINDING'
 for destination,relative in [('/work','work'),('/candidate','source'),('/gate-inputs/closure','closure')]:
  assert logical_path(by[destination]['Source'])==root/relative,'F03_MOUNT_SOURCE_IDENTITY'
 logical_path(by['/execution']['Source'])
 for destination,m in by.items():assert m['RW']is(destination in('/evidence','/work'))and m['Propagation']=='rprivate','F03_MOUNT_ACCESS'
 assert len(inspect['Id'])==64 and all(c in '0123456789abcdef'for c in inspect['Id']),'F03_CONTAINER_ID'
 return {'hostRoot':str(root),'hostGate':str(evidence/'gate'),'containerGate':'/evidence/gate','containerId':inspect['Id']}

def physical_path(root,path):
 root=Path(root);path=Path(path)
 assert root.is_absolute()and path.is_absolute()and '..'not in root.parts and '..'not in path.parts and path.is_relative_to(root),'F03_PHYSICAL_ROOT'
 for p in [root,*[root.joinpath(*path.relative_to(root).parts[:i])for i in range(1,len(path.relative_to(root).parts)+1)]]:
  assert not p.is_symlink()and not getattr(p,'is_junction',lambda:False)()and p.resolve(strict=True)==p and p.resolve().is_relative_to(root),'F03_PHYSICAL_ALIAS'
 return path

def host_context(gate,owner):
 gate=Path(gate);root=gate.parent.parent.parent.parent
 physical_path(root,gate)
 assert load(root/'OWNER.json')==load(root/'evidence/original-run-root/OWNER.json')==owner,'F03_HOST_ROOT_OWNER'
 folder=gate.parent
 inspect=load(folder/'container-inspect.json');assert len(inspect)==1,'F03_ONE_INSPECT'
 context={'kind':'host','readbackGate':str(gate),'context':load(folder/'CONTEXT.json'),'inspect':inspect[0],'rootOwner':load(root/'OWNER.json')}
 mapping=mount_mapping(owner,context['context'],context['inspect'],context['rootOwner'])
 assert str(gate)==mapping['hostGate'],'F03_HOST_MOUNT_DESTINATION'
 for name in ('container-inspect-after-logs.json','container-inspect-always.json','container-inspect-always-after-logs.json'):
  f=folder/name
  if f.is_file():
   other=load(f);assert len(other)==1 and mount_mapping(owner,context['context'],other[0],context['rootOwner'])==mapping,'F03_FRESH_MOUNT_DRIFT'
 return context

def archive_context(gate,owner,context,inspect,root_owner):
 mapping=mount_mapping(owner,context,inspect,root_owner)
 return {'kind':'archive','readbackGate':str(gate),'context':context,'inspect':inspect,'rootOwner':root_owner}

def case_target(target,group,owner,path_context):
 target=Path(target);relative=PurePosixPath('native')/(group['mode']+'-current');logical=PurePosixPath('/evidence/gate')/relative
 assert group['mode']in('production','sandbox')and group['group']=='current','F03_CASE_MODE'
 if path_context is None:
  assert str(target)==str(logical),'F03_CONTAINER_CASE_PATH'
  physical_path(Path('/evidence/gate'),target)
 else:
  assert path_context['kind']in('host','archive'),'F03_PATH_CONTEXT_KIND'
  mapping=mount_mapping(owner,path_context['context'],path_context['inspect'],path_context['rootOwner'])
  gate=Path(path_context['readbackGate'])
  assert target==gate.joinpath(*relative.parts)and target.relative_to(gate).as_posix()==str(relative),'F03_EXACT_RELATIVE_CASE'
  if path_context['kind']=='host':assert str(gate)==mapping['hostGate'],'F03_HOST_MOUNT_DESTINATION'
  if path_context['kind']=='host'or hasattr(gate,'resolve'):physical_path(gate,target)
  else:assert str(gate)==mapping['containerGate'],'F03_ARCHIVE_LOGICAL_ROOT'
 return logical

def current_report(raw,ids,policy):
 assert ids.count(F03)==1 and raw['testsRun']==raw['expectedCount']==len(ids)and type(raw['testsRun'])is type(raw['expectedCount'])is int and raw['complete']is True,'CURRENT_EXACT_COUNT'
 assert Counter(raw['expectedIds'])==Counter(raw['collectedIds'])==Counter(r['id']for r in raw['outcomes'])==Counter(ids),'CURRENT_EXACT_INVENTORY'
 assert raw['status']=='PASS'and all(r['status']=='PASS'for r in raw['outcomes'])and raw['currentRequirementTreatment']==policy['F1']['currentTreatment'],'ALL_CURRENT_REQUIRED_PASS'
 row=next(r for r in raw['outcomes']if r['id']==F03);assert row['predicateVersion']=='F03_CURRENT_REQUIREMENT_V2'and row['originalPositionalPredicate']=='NOT_EXECUTED_SUPERSEDED','CURRENT_F03_TYPED_OUTCOME';return row

def verify_group(target,group,owner,*,strict_linux=True,path_context=None):
 target=Path(target);logical=case_target(target,group,owner,path_context);raw=load(target/'results.json');ids=group['requiredIDs'];policy=load(Path(__file__).parent/'f03-policy.json')
 assert group['group']=='current'and group['mode']in('production','sandbox')and len(ids)==25 and ids.count(F03)==1
 current_case=current_report(raw,ids,policy)
 process=load(target.parent.parent/'launch'/target.name/'PROCESS.json');code=0
 assert type(process['exitCode'])is int and process['exitCode']==code and raw['status']=='PASS'and not process.get('timedOut',False),'ORIGINAL_CHILD_EXIT_PRESERVED'
 bundle=load(target/'F03-BUNDLE.json');ctx=bundle['context'];entry=load(target/'CHILD-ENTRY.json');launch=load(target/'LAUNCH-CONTEXT.json');own=load(target/'OWNER.json');clean=load(target/'CLEANUP.json')
 assert ctx['owner']==entry['owner']==launch['owner']==owner and ctx['mode']==group['mode']and ctx['phase']=='methods'and type(ctx['pid'])is int and ctx['pid']==entry['pid']==process['pid'],'SAME_EXECUTION_OWNER_PID'
 assert ctx['sourceFileSHA256']==bundle['testSHA256']==policy['F1']['originalTestFileSHA256'],'EXACT_OBSERVED_TEST_SOURCE'
 assert bundle['currentGroupSHA256']==file_sha(target/'results.json')and bundle['currentGroupExitCode']==code,'SAME_ORIGINAL_GROUP_REPORT'
 case=current_case;assert bundle['current']['outcomes']==[case],'ORIGINAL_F03_NOT_REWRITTEN'
 assert clean['status']=='PASS'and clean['runtimeRemoved']is True and clean['cleanupError']is None and own['runtimeRemoved']is True and own['synthetic']is True and own['source']=='/candidate','CLEANUP_AND_SOURCE_BOUNDARY'
 assert clean['primaryFailure']is None,'CURRENT_CLEANUP_PRIMARY_FAILURE'
 runtime=logical_path(own['runtime']);database=logical_path(ctx['database']);assert database.is_absolute()and database.is_relative_to(runtime/'tmp'),'SAME_OWNED_DATABASE'
 assert logical_path(launch['base'])==logical and logical_path(ctx['environment']['PQM_V330_JOB_HOME'])==logical and all(s['pid']==ctx['pid']and s['database']==ctx['database']for s in bundle['committed']),'SAME_CASE_DB_READBACK'
 if strict_linux:
  assert ctx['actualLinux']is True and ctx['uid']==ctx['gid']==10001 and runtime.is_relative_to(logical_path(launch['tmp']))and runtime.name.startswith('pqm-v330-child-'),'ACTUAL_LINUX_PRIVATE_RUNTIME'
  assert ctx['environment']['HOME']==launch['home']and all(ctx['environment'][k]==str(runtime/'tmp')for k in('TMP','TEMP','TMPDIR'))and entry['phase']=='methods','UNCHANGED_PRIVATE_ENVIRONMENT'
  assert own['jobScript']=='/execution/adapters/f03_observed.py'and process['argv']==['/execution/adapters/transport_child.py','/execution/adapters/f03_observed.py',group['mode'],str(logical/'results.json')],'EXACT_OBSERVER_DISPATCH'
 proof=verify_identity(bundle,mode=group['mode'],test_sha256=policy['F1']['originalTestFileSHA256']);proof.update(kind='F03_CURRENT_REQUIREMENT_V2',actualLinux=ctx['actualLinux'],owner=ctx['owner'],pid=ctx['pid'],database=ctx['database'],currentGroupSHA256=bundle['currentGroupSHA256'],observerSHA256=file_sha(Path(__file__).parent/'adapters/f03_observed.py'))
 assert load(target/'F03-IDENTITY.json')==proof,'IDENTITY_RECEIPT_RECOMPUTED'
 return {'status':'PASS','kind':'F03_CURRENT_REQUIREMENT_V2','mode':group['mode'],'currentTestsRun':25,'unchangedOriginalPASS':24,'currentF03PASS':1,'retiredPositionalPredicate':'NOT_EXECUTED_SUPERSEDED','currentChildExitCode':code,'identityConfirmationID':group['mode']+'|F03.created-response-identity-v1','identityConfirmation':'PASS','historicalOriginalFAILReclassified':False,'currentResultSHA256':file_sha(target/'results.json'),'bundleSHA256':file_sha(target/'F03-BUNDLE.json'),'identitySHA256':file_sha(target/'F03-IDENTITY.json')}


def verify_methods(gate,proof,owner,*,path_context=None):
 from validation.v330_gate_accounting_v3 import actual
 from validation.v330_gate_artifacts_v3 import inventory
 gate=Path(gate);path_context=host_context(gate,owner)if path_context is None else path_context;plan=load(gate/'PLAN.json');report=load(gate/'GATE-RESULT.json');manifest=load(gate/'ARTIFACTS.json');groups=proof['groups'];counts=Counter();extra=[]
 assert report['status']=='PASS'and report['sourceUnchanged']is True and manifest['complete']is True,'AMENDED_METHODS_NOT_COMPLETE'
 assert [(j['name'],j['expected'])for j in plan['jobs']]==[(j['name'],j['ids'])for j in proof['confirmationIDs']['methods']]
 assert len(report['jobs'])==len(plan['jobs'])==len(groups)==18
 for group,want,row in zip(groups,plan['jobs'],report['jobs']):
  name=group['mode']+'-'+group['group'];target=gate/'native'/name;original=load(target/'results.json');process=load(gate/'launch'/name/'PROCESS.json');expected_kind='f03-current-v2'if group['group']=='current'else'unittest'
  assert row['name']==want['name']=='r2-'+name and row['expected']==want['expected']==group['requiredIDs']and row['kind']==want['kind']==expected_kind and row['status']=='PASS'and type(row['exitCode'])is int and row['exitCode']==0
  assert want['relativeResult']==name+'.json'and(gate/(row['name']+'.log')).is_file()
  if group['group']=='current':
   treated=verify_group(target,group,owner,path_context=path_context);assert load(gate/want['relativeResult'])==treated;extra.append(treated['identityConfirmationID'])
  else:
   actual(original,group['requiredIDs'],process['exitCode']);assert load(gate/want['relativeResult'])==original
   own=load(target/'OWNER.json');clean=load(target/'CLEANUP.json');assert own['synthetic']is True and own['runtimeRemoved']is True and own['source']=='/candidate'and clean['status']=='PASS'and clean['runtimeRemoved']is True and not clean['primaryFailure']
  counts.update(r['status']for r in original['outcomes'])
 assert sum(counts.values())==222 and counts==Counter({'PASS':222})and extra==proof['F1']['identityConfirmationIDs']
 rows=manifest['files'];current=inventory(gate);assert {r['path']for r in rows}=={r['path']for r in current}and len(rows)==len(current),'EXACT_ARTIFACT_INVENTORY'
 for r in rows:
  p=(gate/r['path']).resolve();assert p.is_relative_to(gate.resolve())and p.is_file()and not p.is_symlink()and p.stat().st_size==r['bytes']and file_sha(p)==r['sha256'],'ARTIFACT_BYTES_UNCHANGED'
 return {'status':'PASS','jobs':18,'files':len(rows),'applicableMethods':222,'unchangedOriginalPASS':220,'currentF03PASS':2,'currentCounts':dict(counts),'retiredPositionalPredicates':'2_NOT_EXECUTED_SUPERSEDED','identityConfirmationIDs':extra,'identityConfirmations':2,'historicalOriginalFAILReclassified':False}
