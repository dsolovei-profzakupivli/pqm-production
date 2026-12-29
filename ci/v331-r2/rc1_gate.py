"""Current RC1 resource/native receipts and exact final union accounting."""
from pathlib import Path,PurePosixPath
from collections import Counter
import json,os,sys
import r2_runtime as R
import r2_job_context as J
from rc1_accounting import exact,stress,writers,safe,clock_ns
H=Path(__file__).resolve().parent
SMALL={'fencing':['test_failed_job_completion_cannot_commit_notice_ack','test_ack_failure_rolls_back_job_success_and_ack_together','test_outdated_or_repeated_ack_cannot_erase_new_generation'],'repeats':['test_F04_unchanged_resave_idempotent_used_document','test_F03_other_refutation_cannot_bypass_document_requirements']}
N09_STATUS={'matrix.py':'PASS_INDEPENDENT_DIRECTED_MATRIX','download_checks.py':'PASS_AVAILABLE_INDEPENDENT_DOWNLOAD_CHECKS','generation_guards.py':'PASS_INDEPENDENT_GENERATION_GUARDS','filesystem_checks.py':'PASS_INDEPENDENT_NATIVE_FS_GUARDS'}
def accounting(outcomes,informational):
 contract=R.load(H/'rc1-approved.json');assert R.sha(H/'rc1-approved.json')=='fd05daccac3472fe7f07b224bd73e23455afb2f63006240721549899807ad7af','RC1_CRITERIA_PIN'
 exact(outcomes,contract['mandatoryIDs']);exact(informational,contract['informationalSQLIDs'],allowed=('PASS','FAIL'))
 assert len(outcomes)==35 and len(informational)==2,'CURRENT_EXACT_35_2'
 return {'testsRun':len(outcomes),'informationalCount':len(informational),'productOutcome':'PASS','stressOutcome':'FAIL'if any(r['outcome']=='FAIL'for r in informational)else'PASS'}
def container_evidence_path(root,value):
 """The /evidence/gate bind has one physical root per collection context."""
 logical=PurePosixPath(value);prefix=PurePosixPath('/evidence/gate');root=Path(root)
 assert isinstance(value,str)and str(logical)==value and '\\'not in value and '..'not in logical.parts and logical.is_relative_to(prefix),'CHILD_LOGICAL_EVIDENCE_PATH'
 assert root==root.resolve(strict=True)and root.is_dir()and not root.is_symlink()and not getattr(root,'is_junction',lambda:False)(),'CHILD_PHYSICAL_EVIDENCE_ROOT'
 relative=logical.relative_to(prefix);target=root.joinpath(*relative.parts)
 for p in [root,*[root.joinpath(*relative.parts[:i])for i in range(1,len(relative.parts)+1)]]:
  assert not p.is_symlink()and not getattr(p,'is_junction',lambda:False)()and p.resolve(strict=True).is_relative_to(root),'CHILD_PHYSICAL_EVIDENCE_PATH'
 return target

def child_proof(root,path,binding,argv,mode,phase):
 p=safe(root,path);target=p.parent.parent;process=R.load(target/'launch/PROCESS.json');launch=R.load(target/'LAUNCH-CONTEXT.json')
 assert launch['owner']==binding and launch['phase']==phase and launch['mode']==mode,'CHILD_CURRENT_LAUNCH_OWNER'
 base=container_evidence_path(root,launch['base']);job=container_evidence_path(root,launch['jobHome']);assert base==target and job.is_relative_to(target),'CHILD_PRIVATE_PATH'
 entry=R.load(container_evidence_path(root,str(PurePosixPath(launch['jobHome'])/'CHILD-ENTRY.json')))
 assert type(process['exitCode'])is int and process['exitCode']==0 and process['argv']==argv and process['source']==R.CFG['frozenSource'],'CHILD_PROCESS_ROUTE'
 assert launch['owner']==entry['owner']==binding and launch['phase']==entry['phase']==phase and launch['mode']==mode and type(entry['pid'])is int and entry['pid']>0,'CHILD_CURRENT_RUN_OWNER'
 assert entry['environment']['PQM_V330_JOB_HOME']==launch['jobHome'],'CHILD_PRIVATE_PATH'
 return p
def backend_controls(out):
 from rc1_children import n09,environment
 n09(out);other=[]
 for mode in('production','sandbox'):
  for kind in('fencing','repeats'):
   target=out/'controls'/(mode+'-'+kind);env=environment(target,'resource-flow',mode);Path(env['ACCEPT_OUTPUT']).mkdir()
   R.command([H/'rc1_control_child.py',kind],target/'launch',180,env=env);result=R.load(Path(env['ACCEPT_OUTPUT'])/'RESULT.json')
   assert result['status']=='PASS'and result['currentExecution']is True if kind=='fencing'else result['status']=='PASS'
   expected=SMALL[kind]
   exact(result['outcomes'],expected);assert result['testsRun']==len(expected)
   if kind=='fencing':assert result['actualForeignExpiredSupersededFencing']is True and result['staleSuccessCallbackCalls']==[]
   other.append({'kind':kind,'mode':mode,'path':str((Path(env['ACCEPT_OUTPUT'])/'RESULT.json').relative_to(out)),'sha256':R.sha(Path(env['ACCEPT_OUTPUT'])/'RESULT.json')})
 R.save(out/'small-backend-index.json',{'binding':J.root_owner()[0],'children':other,'actualExecutions':True})
def verify_backend(out,binding):
 out=Path(out);index=R.load(out/'n09-index.json');assert index['binding']==binding and index['currentExecutions']is True and index['reusedPriorPASS']is False
 assert Counter((r['mode'],r['script'])for r in index['index'])==Counter((m,s)for m in('production','sandbox')for s in R.load(H/'rc1-control-inventory.json')['n09']if not(m=='production'and s=='filesystem_checks.py')),'EXACT_NATIVE_N09_CHILD_ROUTING'
 for row in index['index']:
  p=child_proof(out,row['path'],binding,['/execution/rc1_control_child.py',row['script']],row['mode'],'resource-flow');assert R.sha(p)==row['sha256'];data=R.load(p);ids=R.load(H/'rc1-control-inventory.json')['n09'][row['script']];exact(data['outcomes'],ids);assert len(ids)==row['actualCases']and data['status']==N09_STATUS[row['script']],'N09_STATUS_CONTRADICTION'
  clean=R.load(p.parent/'CLEANUP.json')
  if row['script']=='filesystem_checks.py':assert clean['onlyOwnWorkRemoved']is True and data['actualPlatform'].startswith('linux')and data['UID10001']is True
  else:assert clean['fixtureRemoved']is True and clean['serverStopped']is True and data['mode']==row['mode']
 small=R.load(out/'small-backend-index.json');assert small['binding']==binding and small['actualExecutions']is True
 assert Counter((r['mode'],r['kind'])for r in small['children'])==Counter((m,s)for m in('production','sandbox')for s in('fencing','repeats'))
 for row in small['children']:
  p=child_proof(out,row['path'],binding,['/execution/rc1_control_child.py',row['kind']],row['mode'],'resource-flow');assert R.sha(p)==row['sha256'];data=R.load(p);assert data['status']=='PASS'and data['testsRun']==len(SMALL[row['kind']]);exact(data['outcomes'],SMALL[row['kind']])
  cleanup=R.load(p.parent/'CONTROL-CLEANUP.json');assert cleanup['fixtureRemoved']is True and cleanup['onlyOwnSyntheticFixture']is True and cleanup['kind']==row['kind'],'SMALL_CONTROL_CLEANUP_REQUIRED'
  if row['kind']=='fencing':assert data['actualForeignExpiredSupersededFencing']is True and data['staleSuccessCallbackCalls']==[],'FENCING_ACTUAL_RESULT'
  else:assert all(data[k]is True for k in('actualFieldNoop','actualNoteNoop','actualMetadataNoop','actualActiveProtocolRefusal','actualCAS409')),'REPEAT_ACTUAL_RESULT'
 return {'status':'PASS_CURRENT_BACKEND_CONTROLS','n09Actual':sum(r['actualCases']for r in index['index']),'smallActual':10,'priorLocalPASSImported':False}
def verify_resource(out,binding):
 out=Path(out);raw=R.load(out/'native-resource.json');assert raw['status']in('PASS','FAIL'),'ORIGINAL_BUSINESS_WORKLOAD_FAILED'
 assert raw['rows']==raw['population']==10000 and raw['registryRows']==50000 and raw['dependentTasks']is True
 assert raw['result']['successful']==raw['result']['manager_updates']==10000 and raw['result']['errors']==0 and raw['cancelledOldTasks']==raw['unfinishedTasks']==10000
 expected=[i for i in R.load(H/'rc1-approved.json')['mandatoryIDs']if '.W'in i];data=R.load(out/'writer-results.json');exact(data,expected)
 writer=R.load(out/'writer-report.json');assert writer['binding']==binding;w=writers(out,writer);measurement=R.load(out/'stress-report.json');info=stress(out,measurement,binding)
 for phase,frame in writer['windows'].items():
  match=[f for f in measurement['frames']if f['phase']==phase];assert len(match)==1 and all(match[0][k]==frame[k]for k in('start_ns','end_ns')),'INDEPENDENT_STRESS_EXACT_PHASE_BINDING'
 assert set(writer['windows'])=={'apply','nazk'}and raw['peakMemory']['peakRSS']>0 and raw['peakMemory']['rss']>0 and all(raw['phases'][p]['peakRSS']>0 for p in('preview','apply','nazk')),'ACTUAL_MEMORY_MEASUREMENTS_REQUIRED'
 for row in info:
  phase=row['id'].rsplit('.',1)[1];assert raw['phases'][phase]['independentWrites']['count']==row['commitsInside']and len(raw['phases'][phase]['independentWriteErrors'])==row['errors'],'STRESS_NATIVE_METRIC_MISMATCH'
 proof=R.load(out/'resource-route-proof.json');assert proof['originalAssertions']==16 and proof['currentBusinessAssertions']==15 and proof['originalHTTPCalls']==5
 prerequisite=R.load(out/'W07-approved-prerequisite.json');assert prerequisite['ownerApproved']is True and prerequisite['mandatory35AdditionalIDs']==0 and prerequisite['proofsUnchanged']is True
 backend=verify_backend(out,binding)
 return {'status':'PASS_CURRENT_RESOURCE_SUBSET','productOutcome':'PASS','stressOutcome':'FAIL'if any(r['outcome']=='FAIL'for r in info)else'PASS','evidenceOutcome':'PASS','executionOutcome':'PASS','informational':info,'writers':w,'backend':backend,'fullRC1':'REQUIRES_BROWSER_AND_COMPLETION','originalCombinedOutcome':raw['status']}
def ui_controls(out):
 from rc1_children import environment
 index=[]
 for mode in('production','sandbox'):
  target=out/'rc1-ui'/mode;env=environment(target,'resource-browser',mode)
  R.command([H/'rc1_ui/browser_accept.py',mode,'native-current'],target/'launch',R.CFG['resources'][2]['deadlineSeconds'],env=env)
  p=Path(env['ACCEPT_OUTPUT'])/'RESULT.json';d=R.load(p);exact(d['checks'],R.load(H/'rc1-control-inventory.json')['ui']);assert not d['pageErrors']and R.load(p.parent/'HOST-PROCESS.json')['exitCode']==0
  assert R.load(p.parent/'CLEANUP.json')['ownedFixtureRemoved']is True
  indications=R.load(p.parent/'INDICATIONS.json');assert indications and {r['kind']for r in indications}=={'saving','background','bulk-row'}
  for row in indications:assert row['observed_ns']>=row['dispatch_ns']and (row['observed_ns']-row['dispatch_ns'])/1e9<=row['limitSeconds']
  index.append({'mode':mode,'path':str(p.relative_to(out)),'sha256':R.sha(p),'actualCount':len(d['checks']),'indicationsSHA256':R.sha(p.parent/'INDICATIONS.json')})
 R.save(out/'rc1-ui-index.json',{'binding':J.root_owner()[0],'index':index,'currentExecutions':True,'reusedLocalPASS':False})
"""Pure readback guard; no product state, expected values or outcome IDs changed."""
def verify_readback_observation(early,final,mode,key,pid,module_sha):
 expected_sequence={'protocolOfficer':1,'managerName':2}[key]
 for d,kind in ((early,'EARLY'),(final,'FINAL')):
  assert d['kind']==kind and d['mode']==mode and d['key']==key and d['id']=='v330-92002101','READBACK_RECEIPT_TARGET'
  assert type(d['producerPID']) is int and d['producerPID']==pid and d['moduleSHA256']==module_sha,'READBACK_PRODUCER'
  c=d['completion'];assert c['version']=='RC1_READBACK_COMPLETION_V1','READBACK_VERSION'
  assert c['id']==d['id'] and c['key']==key,'READBACK_CONTEXT_TARGET'
  assert isinstance(c['nonce'],str) and len(c['nonce'])==32 and set(c['nonce'])<=set('0123456789abcdef'),'READBACK_PAGE_NONCE'
  assert type(c['sequence']) is int and c['sequence']==expected_sequence and type(c['after']) is int and c['after']==expected_sequence-1,'READBACK_SEQUENCE'
 assert early['completion']['nonce']==final['completion']['nonce'],'READBACK_SAME_PAGE'
 c=final['completion'];assert c['complete'] is True and c['error'] is None and c['originalPromiseObserved'] is True,'READBACK_ORIGINAL_PROMISE_COMPLETED'
 assert type(c['refreshCount']) is int and type(c['loadCount']) is int and c['refreshCount']==c['loadCount']==1,'READBACK_EXACT_REFRESH_LOAD'
 assert c['refreshComplete'] is True and c['loadComplete'] is True,'READBACK_FULL_CHAIN_COMPLETED'
 assert [e['event'] for e in c['events']]==['reconcile.begin','refresh.begin','load.begin','load.end','refresh.end','reconcile.end'],'READBACK_CHAIN_ORDER'
 times=[]
 for e in c['events']:
  assert type(e['sequence']) is int and e['sequence']==c['sequence'] and e['id']==c['id'] and e['key']==c['key'],'READBACK_EVENT_BINDING'
  assert type(e['at']) in (int,float) and 0<=e['at']<float('inf'),'READBACK_EVENT_CLOCK';times.append(e['at'])
 assert times==sorted(times),'READBACK_CLOCK_ORDER'
 assert c['events'][:len(early['completion']['events'])]==early['completion']['events'],'READBACK_EARLY_PREFIX'
 assert isinstance(early['state'],dict) and isinstance(final['state'],dict),'READBACK_EARLY_FINAL_STATE_REQUIRED'
 return {'version':c['version'],'nonce':c['nonce'],'sequence':c['sequence'],'id':c['id'],'key':key,'fullChainCompleted':True}


def verify_raw_projection(state):
 assert 'storedOfficer'in state and isinstance(state['storedOfficer'],str),'RAW_OFFICER_REQUIRED'
 assert state['draft']['status']=='unknown'and isinstance(state['draft']['value'],str)and state['draft']['value']and state['storedOfficer']==state['draft']['value'],'RAW_OFFICER_COMMITTED_PROJECTION'
 return True

def ui_process_roles(out,binding,mode,parent,launch,entry,process):
 """Bind each real role from kernel frames; never infer PID arithmetic."""
 out=Path(out);folder=out.parent;context=R.load(folder/'CONTEXT.json');home=R.load(folder/'HOME-RUNTIME.json');bound=R.load(out/'BINDING.json')
 assert mode in('production','sandbox')and context==home['context']and context['owner']==binding and context['phase']=='resource-browser'and context['role']=='browser','ROLE_CURRENT_CONTEXT'
 assert context['case']=={'id':'r2-first-preview-10000-reg50000'},'ROLE_EXACT_CASE'
 assert bound=={'phase':'resource-browser','source':R.CFG['frozenSource']|{'files':1510,'identitySHA256':R.CFG['sourceIdentitySHA256']},'owner':binding,'executionSHA256':os.environ['R2_EXECUTION_SHA']},'ROLE_SOURCE_EXECUTION'
 assert binding['source']==R.CFG['frozenSource']and binding['image']==R.CFG['image']['image'],'ROLE_FROZEN_SOURCE_IMAGE'
 logical=PurePosixPath('/evidence/gate/rc1-ui')/mode;actual=PurePosixPath('/evidence/gate')/parent.relative_to(out).as_posix()
 assert actual==logical/'actual'and launch['owner']==entry['owner']==binding and launch['phase']==entry['phase']=='resource-browser'and launch['mode']==mode,'ROLE_CHILD_OWNER_MODE'
 assert launch['syntheticOnly']is entry['syntheticOnly']is True and launch['base']==str(logical)and launch['jobHome']==str(logical/'job/worker')and launch['home']==str(logical/'job/worker/home')and launch['tmp']==str(logical/'tmp/worker'),'ROLE_EXACT_LAUNCH_PATHS'
 env=entry['environment'];assert env=={'HOME':str(actual/'home'),'PQM_V330_JOB_HOME':str(actual/'job'),'TEMP':str(actual/'tmp'),'TMP':str(actual/'tmp'),'TMPDIR':str(actual/'tmp')},'ROLE_EXACT_FIXTURE_PATHS'
 assert process['argv']==['/execution/rc1_ui/browser_accept.py',mode,'native-current']and process['source']==binding['source']and type(process['exitCode'])is int and process['exitCode']==0,'ROLE_BROWSER_ROUTE'
 assert home['status']=='PASS'and home['uid']==home['gid']==10001 and home['childExitCode']==0 and type(home['controllerPID'])is type(home['wrapperPID'])is int,'ROLE_RUNTIME_OWNER'
 observed=[json.loads(x)for x in(folder/'HOME-PROCESSES.jsonl').read_text(encoding='utf8').splitlines()];assert observed,'ROLE_KERNEL_FRAMES_REQUIRED'
 for row in observed:assert type(row['observedAt'])in(int,float)and home['startedAt']<=row['observedAt']<=home['finishedAt'],'ROLE_KERNEL_TIME'
 def select(command,ppid,expected_env):
  found=[r['process']for r in observed if r['process'].get('cmdline')==command and r['process'].get('ppid')==ppid]
  assert found,'ROLE_KERNEL_PROCESS_MISSING';pids={r['pid']for r in found};assert len(pids)==1 and all(type(r['pid'])is int and r['pid']>0 and type(r['ppid'])is int for r in found),'ROLE_EXACT_ONE_PID'
  for r in found:
   assert r['uid']==r['gid']==['10001']*4 and r['exe']=='/usr/local/bin/python3.12','ROLE_KERNEL_UID_EXE'
   assert all(r['env'][k]==v for k,v in expected_env.items()),'ROLE_KERNEL_PRIVATE_ENVIRONMENT'
  return next(iter(pids))
 root_env={k:home['environment'][k]for k in('HOME','TEMP','TMP','TMPDIR')}
 assert home['command']==['/execution/r2_runtime.py','--phase','resource-browser','--output','/evidence/gate'],'ROLE_RUNTIME_COMMAND'
 controller=select(['/usr/local/bin/python','-B',*home['command']],home['wrapperPID'],root_env);assert controller==home['controllerPID'],'ROLE_RUNTIME_CONTROLLER'
 scenario=select(['/usr/local/bin/python','-B','/execution/r2_scenarios.py','resource-browser','/evidence/gate'],controller,root_env)
 browser=select(['/usr/local/bin/python','-B',*process['argv']],scenario,{'HOME':launch['home'],'TEMP':launch['tmp'],'TMP':launch['tmp'],'TMPDIR':launch['tmp']})
 fixture=select(['/usr/local/bin/python','-X','utf8','-u','-B','/execution/rc1_ui/fixture_host.py'],browser,{k:env[k]for k in('HOME','TEMP','TMP','TMPDIR')})
 host=R.load(parent/'HOST-START.json');assert type(host['pid'])is type(entry['pid'])is int and fixture==entry['pid']==host['pid']and len({controller,scenario,browser,fixture})==4,'ROLE_FIXTURE_ENTRY_PARENT_CHILD'
 return {'observerPID':browser,'fixturePID':fixture,'runtimePID':controller,'scenarioPID':scenario,'version':'RC1_EXACT_BROWSER_FIXTURE_ROLES_V1'}


def verify_layout_readiness(d,mode,pid,module_sha,source,geometry_details):
 assert d['version']=='RC1_LAYOUT_READINESS_V1'and len(d['snapshots'])==2,'LAYOUT_READINESS_INVENTORY'
 inventories=[]
 for r,key in zip(d['snapshots'],('base','successor')):
  assert r['mode']==mode and type(r['producerPID'])is int and r['producerPID']==pid and r['moduleSHA256']==module_sha and r['source']==source,'LAYOUT_READINESS_PRODUCER'
  s=r['state'];assert s['module']=='applications'and s['search']=='920021'and s['page']==1 and s['pages']==2 and s['total']==72,'LAYOUT_READINESS_SCOPE'
  assert s['loading']is False and s['current']is True and s['profilesMetadataReady']is True and s['applicationsRegistryInitialized']is True,'LAYOUT_READINESS_STATE'
  assert s['initializationPending']is False and s['registryReloadPending']is False and s['activeLoads']==[],'LAYOUT_READINESS_ASYNC'
  assert type(s['generation'])is int and s['generation']>0 and type(r['sequence'])is int and r['sequence']>0,'LAYOUT_READINESS_GENERATION'
  latest=s['latestLoad'];assert latest['generation']==s['generation']and latest['sequence']==r['sequence']and latest['returned']is True and latest['error']is None and latest['end']>=latest['start'],'LAYOUT_READINESS_COMMITTED_LOAD'
  assert len(s['rowIDs'])==50 and len(set(s['rowIDs']))==50 and s['rowIDs']==s['domIDs'],'LAYOUT_READINESS_ROWS'
  assert r['geometry']==geometry_details[key],'LAYOUT_READINESS_ACTUAL_GEOMETRY'
  inventories.append({'ids':s['rowIDs'],'filters':s['filters'],'page':s['page'],'total':s['total']})
 assert inventories[0]==inventories[1],'LAYOUT_READINESS_EQUIVALENT_SCOPE'
 return {'status':'PASS_ACTUAL_COMPLETE_EQUIVALENT_LAYOUT_SNAPSHOTS','mode':mode,'rows':50}

def verify_ui(out,binding):
 out=Path(out);index=R.load(out/'rc1-ui-index.json');assert index['binding']==binding and index['currentExecutions']is True and index['reusedLocalPASS']is False
 assert Counter(r['mode']for r in index['index'])==Counter(('production','sandbox'))
 all_indications=[]
 for row in index['index']:
  p=safe(out,row['path']);assert R.sha(p)==row['sha256'];d=R.load(p);exact(d['checks'],R.load(H/'rc1-control-inventory.json')['ui']);host=R.load(p.parent/'HOST-PROCESS.json');assert len(d['checks'])==row['actualCount']and not d['pageErrors']and type(host['exitCode'])is int and host['exitCode']==0 and host['readerStopped']is True and d['status']=='PASS_CURRENT_NATIVE_UI_CONTROLS'and d['mode']==row['mode']
  process=R.load(p.parent.parent/'launch/PROCESS.json');launch=R.load(p.parent.parent/'LAUNCH-CONTEXT.json');entry=R.load(p.parent/'job/CHILD-ENTRY.json');assert type(process['exitCode'])is int and process['exitCode']==0 and process['argv']==['/execution/rc1_ui/browser_accept.py',row['mode'],'native-current']and process['source']==R.CFG['frozenSource'],'UI_CURRENT_PROCESS_ROUTING'
  assert launch['owner']==entry['owner']==binding and launch['phase']==entry['phase']=='resource-browser'and launch['mode']==row['mode'],'UI_CURRENT_CHILD_OWNER'
  for value in entry['environment'].values():assert container_evidence_path(out,value).is_relative_to(p.parent),'UI_CHILD_PRIVATE_PATH'
  roles=ui_process_roles(out,binding,row['mode'],p.parent,launch,entry,process)
  layout_check=next(c for c in d['checks']if c['id']=='INDEPENDENT.20a.baseline-layout')
  verify_layout_readiness(R.load(p.parent/'LAYOUT-READINESS.json'),row['mode'],roles['observerPID'],R.sha(H/'rc1_ui/browser_accept.py'),binding['source']['compositeTree'],layout_check['details'])
  from rc1_ui.changed_consumers import verify as verify_raw_consumers
  raw=R.load(p.parent/'RAW-OFFICER-CONSUMERS.json');verify_raw_consumers(raw,row['mode'])
  assert type(raw['producerPID'])is int and raw['producerPID']==roles['observerPID']and raw['moduleSHA256']==R.sha(H/'rc1_ui/changed_consumers.py'),'CHANGED_CONSUMER_PRODUCER'
  assert R.load(p.parent/'RAW-CONSUMER-RESTORE.json')['restored']is True,'CHANGED_CONSUMER_RESTORE'
  readback_proofs=[]
  for field,check_id in (('protocolOfficer','INDEPENDENT.21.officer-readback-projection'),('managerName','INDEPENDENT.22.manager-readback-projection')):
   early=R.load(p.parent/('READBACK-EARLY-'+field+'.json'));final=R.load(p.parent/('READBACK-FINAL-'+field+'.json'))
   proof=verify_readback_observation(early,final,row['mode'],field,roles['observerPID'],R.sha(H/'rc1_ui/browser_accept.py'));readback_proofs.append(proof)
   actual_check=next(c for c in d['checks']if c['id']==check_id);assert actual_check['details']==final['state'],'READBACK_MANDATORY_CHECK_USED_FINAL_STATE'
   if field=='protocolOfficer':verify_raw_projection(final['state'])
  restored=R.load(p.parent/'READBACK-OBSERVER-RESTORED.json');assert restored['version']=='RC1_READBACK_COMPLETION_V1'and restored['restored']is True and type(restored['invocations'])is int and restored['invocations']==2,'READBACK_RESTORED'
  assert restored['nonce']==readback_proofs[0]['nonce']==readback_proofs[1]['nonce'],'READBACK_SAME_OBSERVER_PAGE'

  assert R.load(p.parent/'CLEANUP.json')['ownedFixtureRemoved']is True and R.load(p.parent/'CLEANUP.json')['serverStopped']is True,'UI_CHILD_CLEANUP'
  assert R.sha(p.parent/'INDICATIONS.json')==row['indicationsSHA256'];actual=R.load(p.parent/'INDICATIONS.json');assert {r['kind']for r in actual}=={'saving','background','bulk-row'}
  for r in actual:
   limit={'saving':1,'background':2,'bulk-row':2}[r['kind']];assert r['limitSeconds']==limit,'UI_THRESHOLD_CONTRACT'
   assert r['observed_ns']>=r['dispatch_ns']and (r['observed_ns']-r['dispatch_ns'])/1e9<=limit
  for r in actual:clock_ns(r['observed_ns']);clock_ns(r['dispatch_ns'])
  all_indications.extend(actual)
 return {'status':'PASS_CURRENT_UI_CONTROLS','actualCases':sum(r['actualCount']for r in index['index']),'indications':all_indications,'priorLocalPASSImported':False}
def final(root,binding,execution):
 """Recompute every criterion from current children; never trust prior PASS text."""
 root=Path(root);flow=root/'containers/resource-flow/gate';ui=root/'containers/resource-browser/gate'
 resource=verify_resource(flow,binding);browser=verify_ui(ui,binding)
 from rc1_historical import current_receipts
 historical=current_receipts(root,root.parent/'source',binding,execution)
 assert R.load(root/'host/CLEANUP.json')['status']=='PASS'and R.load(root/'host/ALWAYS.json')['status']=='PASS'
 assert R.load(root/'PHASE-resource-category.json')['status']=='PASS'and R.load(root/'PHASE-postidentity.json')['status']=='PASS'
 assert R.load(root/'host/BROWSER-LIFECYCLE.json')['backendThreadStopped']is True
 from rc1_binding import superseded
 replacements=superseded(flow,root.parent/'source')
 contract=R.load(H/'rc1-approved.json');outcomes=[]
 assert R.sha(H/'rc1-approved.json')=='fd05daccac3472fe7f07b224bd73e23455afb2f63006240721549899807ad7af','RC1_CRITERIA_PIN'
 from validation.v330_ci_driver_v4 import validate_selfcheck
 validate_selfcheck(root/'containers',R.CFG['image']['image'])
 for w in R.load(flow/'writer-results.json'):outcomes.append({'id':w['id'],'outcome':w['outcome'],'basis':'CURRENT_STOCK_HTTP_AND_STORED_READBACK','receipt':'containers/resource-flow/gate/writer-results.json','receiptSHA256':R.sha(flow/'writer-results.json')})
 for id in contract['mandatoryIDs']:
  if '.N'in id:outcomes.append({'id':id,'outcome':'PASS','basis':'CURRENT_EXACT_NATIVE_AND_BROWSER_CHILDREN','receipt':'containers/resource-browser/gate/rc1-ui-index.json','receiptSHA256':R.sha(ui/'rc1-ui-index.json'),'nativeReceiptSHA256':R.sha(flow/'n09-index.json')})
 for id in contract['mandatoryIDs']:
  if '.M.'in id:outcomes.append({'id':id,'outcome':'PASS','basis':{'resource':resource['status'],'browser':browser['status'],'currentHistorical':historical['status'],'source':R.source(root.parent/'source',posix=False),'completion':'ACTUAL_LIFECYCLE_RECHECKED'},'executionSHA256':execution})
 counts=accounting(outcomes,resource['informational']);assert counts['stressOutcome']==resource['stressOutcome'],'SQL_STRESS_RESULT_CHANGED'
 return {'status':'PASS_CURRENT_RC1_PREUPLOAD_ONLY','binding':binding,'productSource':R.CFG['frozenSource'],**counts,'outcomes':outcomes,'informational':resource['informational'],'evidenceOutcome':'PASS','executionOutcome':'PASS','collectionOutcome':'PASS','retentionOutcome':'PASS','historical495':historical,'supersededMapping':replacements,'originalFailurePreserved':True,'linuxReleaseGO':False}
