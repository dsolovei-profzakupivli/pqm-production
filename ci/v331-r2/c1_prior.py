"""C1 exact prior origin. Full sealed archive; raw measurements recomputed.

Original ERROR/FAIL is retained. This module never manufactures current receipts.
"""
from pathlib import Path,PurePosixPath
from collections import Counter
import ast,hashlib,importlib.util,json,tarfile,zipfile
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def policy():return load(H/'c1-policy.json')
def integer0(n):assert type(n)is int and n==0,'C1_INTEGER_ZERO'
def owner():
 p=policy();b=p['original'];return {'run':str(b['run']),'attempt':'1','ciSHA':b['ciSHA'],'ciTree':b['ciTree'],'image':p['image']['image'],'source':p['source']}
def metadata(meta,run):
 p=policy()['original']
 assert type(run['id'])is int and run['id']==p['run'] and run['run_attempt']==1 and type(run['run_attempt'])is int,'C1_RUN_ATTEMPT'
 assert run['head_sha']==p['ciSHA'] and run['head_commit']['tree_id']==p['ciTree'] and run['head_branch']==p['branch'] and run['workflow_id']==p['workflowID'] and run['event']=='push','C1_HEAD_WORKFLOW'
 assert run['status']=='completed' and run['conclusion']=='failure','C1_ORIGINAL_FAILURE'
 assert meta['id']==p['artifact'] and type(meta['id'])is int and meta['expired']is False and meta['digest']=='sha256:'+p['zipSHA256'],'C1_ARTIFACT'
 assert meta['workflow_run']['id']==p['run'] and meta['workflow_run']['head_sha']==p['ciSHA'],'C1_PROVIDER_OWNER'

class Archive:
 def __init__(self,path):
  from v332_union import Archive as OriginalArchive
  e=OriginalArchive(path,policy()['original'])
  self.files,self.json,self.text,self.receipt=e.files,e.json,e.text,e.receipt
  expected={'evidence/'+r['path']:{'bytes':r['bytes'],'sha256':r['sha256']} for r in policy()['originalMembers']}
  assert {n:v for n,v in self.files.items()if n not in('evidence/MANIFEST.json','evidence/SEAL.sha256')}==expected,'C1_CLOSED_ARCHIVE_INVENTORY'
  self.processes=[]
  with zipfile.ZipFile(path)as z:
   with z.open('evidence.tar.gz')as f,tarfile.open(fileobj=f,mode='r|gz')as t:
    for member in t:
     if member.name=='evidence/containers/browser/HOME-PROCESSES.jsonl':
      raw=t.extractfile(member).read();assert hashlib.sha256(raw).hexdigest()==self.files[member.name]['sha256'];self.processes=[json.loads(line)for line in raw.splitlines()];break
  assert self.processes,'C1_HOME_PROCESS_OBSERVATIONS_REQUIRED'
 def j(self,n):return self.json['evidence/'+n]

def applicability():
 p=policy();assert p['noticeTreatment']['ownerApproved']is True and p['noticeTreatment']['version']=='C1_N_PRIOR_NOTICE_EXECUTION_PROOF_V1'
 cfg=load(H/'contract.json');assert cfg['frozenSource']==p['source']and cfg['image']==p['image']and sha(H/'source-identity.json')==p['sourceIdentitySHA256'],'C1_CURRENT_EXACT_SOURCE_IMAGE_IDENTITY_PIN'
 for name in ('adapters/r1_browser.py','adapters/browser_home.py','v332_execution.py','f03_identity.py','adapters/f03_observed.py','browser_applicability.py','final-historical-proof.json','f03-policy.json','rc1_accounting.py','rc1_gate.py','rc1_oauth.py','r2_job_context.py'):
  assert sha(H/name)==p['originalExecutionPins'][name],('C1_ORIGINAL_SEMANTIC_PIN',name)
 assert sha(H/'adapters/r1_browser.py')==p['noticeTreatment']['producerSHA256'],'C1_N_PRODUCER'
 exact=p['noticeTreatment']['exactInstances'];assert len(exact)==210 and len({(r['ID'],r['occurrence'])for r in exact})==210,'C1_N_CLOSED210'
 return p

def notice_outcome(d,key):
 p=policy();rows=[r for r in p['noticeTreatment']['exactInstances']if (r['ID'],r['occurrence'])==key]
 assert len(rows)==1 and type(d['notice'])is bool and d['notice']is rows[0]['configuredNotice'] and d['PASS']is True,'C1_N_EXACT_EXECUTED_ORIGINAL_CONJUNCT'
 selected=[r for r in p['selected']if(r['ID'],r['occurrence'])==key]
 assert len(selected)==1 and selected[0]['sourceReport']==rows[0]['sourceReport'] and selected[0]['sourceReportSHA256']==rows[0]['sourceReportSHA256'] and selected[0]['oldOwner']==owner() and selected[0]['originalStatus']=='PASS','C1_N_RECEIPT_ORIGIN'
 # No notice fields inferred or synthesized. The original executed conjunct is
 # admitted only by the owner's exact210 evidence amendment; all retained fields
 # continue through the original geometry expression below.
 return True

def geometry(d,module,*,key=None):
 # Exact original measure() boolean. No tolerance change in prior eligibility.
 overflow=d['scrollHeight']>d['clientHeight']+1
 if module=='history':notice_ok=d['contextCount']<=1
 else:
  if type(d['notice'])is bool:
   assert key is not None,'C1_NOTICE_MEASUREMENT_NOT_RETAINED'
   notice_ok=notice_outcome(d,key)and(d['contextCount']==1 if d['notice']else d['contextCount']<=1)
  else:
   assert isinstance(d['notice'],dict) and type(d['notice']['required'])is bool and type(d['notice']['visible'])is bool,'C1_NOTICE_MEASUREMENT_NOT_RETAINED'
   notice_ok=(d['contextCount']==1 if d['notice']['required']else d['contextCount']<=1)and(not d['notice']['required']or d['notice']['visible'])
 return bool(d['underNav']==0 and notice_ok and d['footerFullyVisible'] and all(x['hit'] for x in d['controls']) and d['footer']['bottom']<=d['bottom']+.5 and d['windowY']==0 and d['root']['bottom']<=(d['viewport'][1]if module=='history'else d['bottom'])+.5 and (not overflow or(d['sticky'] and d['allHeadersPinned'] and d['rowMoved'] and d['scroller']['bottom']-d['headerAfter']['bottom']>=16)) and (d['scrollWidth']<=d['clientWidth']+1 or d['actualX']>0) and d['style']['headerBackground']not in('transparent','rgba(0, 0, 0, 0)'))

def browser_rows(d,mode,source_hashes):
 from browser_applicability import verify_dom2
 spec=load(H/'native-spec.json')['r1'][mode]
 assert d['mode']==mode and d['sourceBinding']==source_hashes,'C1_BROWSER_SOURCE'
 integer0(d['fixtureExit']);assert not d['scriptErrors'] and d['scale']==1 and d['fullscreen']is False and d['liveAccess']is False,'C1_BROWSER_CONTEXT'
 assert d['status']==('PASS'if mode=='production'else'ERROR'),'C1_BROWSER_ORIGINAL_STATUS'
 if mode=='sandbox':
  tb=d['traceback'];assert tb.rstrip().endswith('AssertionError: F21_TRANSITION_GEOMETRY_FAILED') and tb.count('Traceback (most recent call last):')==1,'C1_SOLE_ORIGINAL_ERROR'
 else:assert not d.get('traceback'),'C1_UNEXPECTED_PRODUCTION_ERROR'
 verify_dom2(d['DOM2'],d['fixture']['cancelled'])
 assert Counter(r['id'] for r in d['matrix'])==Counter(spec['matrix']) and [r['id']for r in d['dependent']]==spec['dependent'],'C1_BROWSER_INVENTORY'
 transition=lambda r:r['module']+'-'+r['kind']+('-'+str(r['notice'])if r['kind']=='notice-transition'else'')
 assert [transition(r)for r in d['transitions']]==spec['transitions'],'C1_TRANSITION_INVENTORY'
 rows=[];occurrences=Counter()
 for r in d['matrix']:
  valid=r['rows']==1 if r['few'] else r['rows']>=10
  identifier=mode+'|r1_browser|matrix:'+r['id'];occurrences[identifier]+=1
  result=geometry(r,r['module'],key=(identifier,occurrences[identifier])) and valid
  if 'nextPage'in r:result=result and r['nextPage']['counter']==2 and geometry(r['nextPage']['geometry'],r['module']) and r['nextPage']['geometry']['rows']>0
  assert r['datasetValid']is valid and r['PASS']is result and result,'C1_MATRIX_RECOMPUTATION'
  rows.append(('matrix:'+r['id'],'PASS'))
 for r in d['dependent']:
  assert r['status']=='PASS','C1_DEPENDENT_FAILURE';rows.append(('dependent:'+r['id'],'PASS'))
 for r in d['transitions']:
  local='transition:'+transition(r);identifier=mode+'|r1_browser|'+local;occurrences[identifier]+=1
  result=geometry(r,r['module'],key=(identifier,occurrences[identifier]));assert r['PASS']is result,'C1_TRANSITION_RECOMPUTATION'
  if not result:assert mode=='sandbox' and local=='transition:history-resize','C1_UNAPPROVED_FAILURE'
  rows.append((local,'PASS'if result else'FAIL'))
 assert d['logoutStatus']==204 and d['transientToastsSettled']is True,'C1_FINAL_BROWSER_PREDICATES'
 return [(mode+'|r1_browser|'+n,status)for n,status in rows]

def external(e,phase,*,failed_browser=False):
 p=policy();o=owner();prefix='containers/'+phase+'/'
 b=e.j(prefix+'container-inspect-always.json')[0];a=e.j(prefix+'container-inspect-always-after-logs.json')[0];s=e.j(prefix+'EXTERNAL-RESULT.json');logs=e.j(prefix+'container-always-retrieval.json')
 from validation.v330_ci_driver_v4 import identity
 assert identity(a)==identity(b) and a['Id']==s['containerId'] and a['Name'].lstrip('/')==s['container'],'C1_CONTAINER_IDENTITY'
 if failed_browser:
  assert 'containerIdentity'not in s and s['executionError']=="AssertionError('EXIT_STATUS_MISMATCH')" and s['evidenceError']=="AssertionError('CURRENT_EXECUTION_NOT_CONFIRMED')",'C1_EXACT_FAILED_BROWSER_SHAPE'
 else:assert identity(a)==s['containerIdentity'],'C1_SUCCESS_CONTAINER_IDENTITY'
 for i in(b,a):
  assert i['State']['Running']is False and i['State']['OOMKilled']is False and type(i['State']['ExitCode'])is int and i['State']['ExitCode']==(1 if failed_browser else 0),'C1_EXIT_OOM'
  assert i['Config']['Image']==o['image'] and i['Config']['User']=='10001:10001' and i['HostConfig']['ReadonlyRootfs']is True,'C1_UID_IMAGE_READONLY'
 assert s['status']==('FAIL'if failed_browser else'PASS') and s['containerExitCode']==(1 if failed_browser else 0) and type(s['containerExitCode'])is int,'C1_EXTERNAL_OUTCOME'
 integer0(logs['exitCode']);assert logs['status']=='PASS' and e.files['evidence/'+prefix+logs['logFile']]['sha256']==logs['sha256'],'C1_LOG_COLLECTION'
 ctx=e.j(prefix+'CONTEXT.json');assert ctx['owner']==o and ctx['phase']==phase,'C1_CONTAINER_OWNER'
 expected={'/evidence':('/evidence/containers/'+phase,True),'/work':('/work',True),'/candidate':('/source',False),'/gate-inputs/closure':('/closure',False)}
 root=PurePosixPath(next(m['Source']for m in a['Mounts']if m['Destination']=='/candidate')).parent
 assert root.name=='pqm-v332-r1-'+o['run']+'-1','C1_OWNED_OLD_ROOT'
 for dest,(relative,rw)in expected.items():
  matches=[m for m in a['Mounts']if m['Destination']==dest];assert len(matches)==1 and matches[0]['Type']=='bind' and matches[0]['RW']is rw and PurePosixPath(matches[0]['Source'])==root/relative.lstrip('/'),'C1_MOUNT_BINDING'
 if phase in('compatibility','current-oauth'):
  assert e.j('PHASE-'+phase+'.json')=={'status':'PASS','owner':o,'external':s},'C1_ORIGINAL_PHASE'
 return s

def methods(e):
 """Exact existing F1-v2 verifier, read-only logical archive view."""
 import importlib.util
 p=H/'f03_identity.py';assert sha(p)==policy()['originalExecutionPins']['f03_identity.py'],'C1_F1_VERIFIER_PIN'
 spec=importlib.util.spec_from_file_location('c1_original_f03',p);f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
 f.Path=PurePosixPath;f.__file__='/execution/f03_identity.py'
 def archived_name(p):
  n=str(p);prefix='/evidence/gate/'
  return 'containers/methods/gate/'+n[len(prefix):]if n.startswith(prefix)else None
 f.load=lambda p:e.j(archived_name(p))if archived_name(p)else load(H/str(p).removeprefix('/execution/'))
 f.file_sha=lambda p:e.files['evidence/'+archived_name(p)]['sha256']if archived_name(p)else sha(H/str(p).removeprefix('/execution/'))
 o=owner();folder='containers/methods/';inspect=e.j(folder+'container-inspect.json')[0]
 context=f.archive_context(PurePosixPath('/evidence/gate'),o,e.j(folder+'CONTEXT.json'),inspect,e.j('original-run-root/OWNER.json'))
 for n in('container-inspect-after-logs.json','container-inspect-always.json','container-inspect-always-after-logs.json'):
  assert f.mount_mapping(o,context['context'],e.j(folder+n)[0],o)==f.mount_mapping(o,context['context'],inspect,o),'C1_F1_MOUNT_DRIFT'
 proof=load(H/'final-historical-proof.json');counts=Counter();confirmations=[]
 from validation.v330_gate_accounting_v3 import actual
 gate='containers/methods/gate/';plan=e.j(gate+'PLAN.json');report=e.j(gate+'GATE-RESULT.json');artifacts=e.j(gate+'ARTIFACTS.json')
 assert report['status']=='PASS' and report['sourceUnchanged']is True and artifacts['complete']is True and len(plan['jobs'])==len(report['jobs'])==len(proof['groups'])==16,'C1_METHOD_PARENT_COMPLETE'
 assert [(r['name'],r['expected'])for r in plan['jobs']]==[(r['name'],r['ids'])for r in proof['confirmationIDs']['methods']],'C1_METHOD_PLAN'
 for g,want,job in zip(proof['groups'],plan['jobs'],report['jobs']):
  name=g['mode']+'-'+g['group'];target=PurePosixPath('/evidence/gate/native')/name;raw=e.j(gate+'native/'+name+'/results.json');process=e.j(gate+'launch/'+name+'/PROCESS.json');integer0(process['exitCode']);integer0(job['exitCode'])
  assert job['status']=='PASS' and all(job[k]==want[k]for k in('name','kind','expected','relativeResult')) and job['name']=='r2-'+name and job['expected']==g['requiredIDs'] and want['relativeResult']==name+'.json','C1_METHOD_CHILD_BINDING'
  if g['group']=='current':
   typed=f.verify_group(target,g,o,path_context=context);assert typed==e.j(gate+name+'.json');confirmations.append(typed['identityConfirmationID'])
  else:
   actual(raw,g['requiredIDs'],process['exitCode']);assert raw==e.j(gate+name+'.json')
   own=e.j(gate+'native/'+name+'/OWNER.json');clean=e.j(gate+'native/'+name+'/CLEANUP.json');assert own['synthetic']is True and own['runtimeRemoved']is True and own['source']=='/candidate' and clean['status']=='PASS' and clean['runtimeRemoved']is True and not clean['primaryFailure'],'C1_METHOD_CLEANUP'
  counts.update(r['status']for r in raw['outcomes'])
 assert counts==Counter({'PASS':166}) and confirmations==proof['F1']['identityConfirmationIDs'],'C1_F1_COUNTS'
 files={n[len('evidence/'+gate):]:v for n,v in e.files.items()if n.startswith('evidence/'+gate)and not n.endswith('ARTIFACTS.json')}
 assert len(artifacts['files'])==len(files) and {r['path']for r in artifacts['files']}==set(files),'C1_METHOD_ARTIFACT_CLOSURE'
 for r in artifacts['files']:assert files[r['path']]=={'bytes':r['bytes'],'sha256':r['sha256']},'C1_METHOD_ARTIFACT_BYTES'
 result=e.j('FINAL-PRECONDITIONS.json')['confirmations']['methods']['F1']
 assert result['status']=='PASS' and result['jobs']==16 and result['files']==len(files) and result['applicableMethods']==166 and result['unchangedOriginalPASS']==164 and result['currentF03PASS']==2 and result['currentCounts']==dict(counts) and result['identityConfirmations']==2 and result['identityConfirmationIDs']==confirmations and result['retiredPositionalPredicates']=='2_NOT_EXECUTED_SUPERSEDED','C1_F1_FULL_PROOF_CHANGED'
 return result

def verify(e,meta,run):
 metadata(meta,run);p=applicability();o=owner();proof=p['source']|{'files':1496,'identitySHA256':p['sourceIdentitySHA256']}
 assert e.receipt['owner']==e.j('MANIFEST.json')['owner']==e.j('original-run-root/OWNER.json')==o,'C1_ORIGINAL_OWNER'
 assert e.j('SOURCE-PRE.json')==proof and e.j('host/CLEANUP.json')=={'status':'PASS','errors':[],'primaryStatusesUnchanged':True,'source':proof},'C1_SOURCE_CLEANUP'
 assert e.j('PREUPLOAD-VERDICT.json')['status']=='FAIL' and e.j('host/ALWAYS.json')['status']=='FAIL','C1_ORIGINAL_FAILURES_PRESERVED'
 assert e.j('containers/browser/SOURCE-BEFORE.json')==e.j('containers/browser/SOURCE-AFTER.json')==proof,'C1_BROWSER_SOURCE_PRE_POST'
 runtime=e.j('containers/browser/HOME-RUNTIME.json');transport=e.j('containers/browser/TRANSPORT-RESULT.json')
 assert runtime['status']==transport['status']=='FAIL' and type(runtime['childExitCode'])is int and runtime['childExitCode']==1 and runtime['primaryError']=='ValueError: NATIVE_PREVIEW_CLIENT_EXIT' and transport['nativeExitCode']==1,'C1_ORIGINAL_BROWSER_EXIT'
 assert runtime['context']['owner']==o and runtime['runtimeRemoved']is True and not runtime['cleanupErrors'] and runtime['defaultHomeModified']is False and runtime['uid']==runtime['gid']==10001,'C1_BROWSER_OWNERSHIP_CLEANUP'
 assert runtime['changedKeys']==['HOME','TEMP','TMP','TMPDIR'] and runtime['home']['mode']=='0o700' and all(r['status']=='PASS' for r in runtime['writeProofs']),'C1_HOME_BOUNDARY'
 assert runtime['scriptSHA256']==p['originalExecutionPins']['adapters/browser_home.py'] and runtime['command']==['/execution/r2_runtime.py','--phase','browser','--output','/evidence/gate'] and transport['nativeScript']=='/execution/r2_runtime.py' and transport['nativeArgs']==runtime['command'][1:] and transport['context']==runtime['context'],'C1_ORIGINAL_CONTROLLER_COMMAND'
 for mode,code in[('production',0),('sandbox',1)]:
  command=e.j('containers/browser/gate/launch/r1_browser-'+mode+'/PROCESS.json');assert command['argv']==['/execution/adapters/r1_browser.py',mode,'/work/evidence/matrix-'+mode,'all'] and command['source']==p['source'] and type(command['exitCode'])is int and command['exitCode']==code,'C1_EXACT_PRODUCER_COMMAND'
 raw=(H/'adapters/browser_home.py').read_bytes();tree=ast.parse(raw);nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('roles','check')];keys=next(ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='KEYS'for t in n.targets));import re
 ns={'re':re,'KEYS':keys};exec(compile(ast.Module(body=nodes,type_ignores=[]),'exact-original-HOME-process-guard','exec'),ns)
 assert all(type(r['observedAt'])in(int,float)and runtime['startedAt']<=r['observedAt']<=runtime['finishedAt']for r in e.processes),'C1_PROCESS_OBSERVATION_INTERVAL'
 roles=ns['roles']([r['process']for r in e.processes],runtime['home']['path'],wrapper_pid=runtime['wrapperPID'],environment=runtime['environment']);assert all(roles.values())and roles==runtime['effectiveInheritance'],'C1_OLD_HOME_PID_ENV_BINDING'
 pre=e.j('FINAL-PRECONDITIONS.json');assert pre['status']=='PASS' and pre['owner']==o and pre['source']==proof and pre['executionSHA256']==p['original']['executionManifestSHA256'],'C1_CLOSED_F1_BINDING'
 assert {n:r['actualCount']for n,r in pre['confirmations'].items()}=={'methods':166,'akvatinta':6,'interruption':6},'C1_CLOSED178_INVENTORY'
 for phase,row in pre['confirmations'].items():
  external(e,phase)
  for r in row['files']:assert e.files['evidence/containers/'+phase+'/'+r['path']]['sha256']==r['sha256'],'C1_CLOSED178_BYTES'
 f1=methods(e)
 from validation.v330_gate_accounting_v3 import actual
 for phase in('akvatinta','interruption'):
  for r in load(H/'final-historical-proof.json')['confirmationIDs'][phase]:
   actual(e.j('containers/'+phase+'/gate/phase-outcomes.json'),r['ids'],0)
 external(e,'compatibility');external(e,'current-oauth');external(e,'browser',failed_browser=True)
 actual(e.j('containers/compatibility/gate/phase-outcomes.json'),['r2-runtime-compatibility'],0)
 ident=load(H/'source-identity.json');hashes={r['path']:r['sha256']for r in ident['productEntries']+ident['validationEntries']};rows=[];origins=[]
 for mode in('production','sandbox'):
  name='containers/browser/gate/native/r1_browser-production/results.json'if mode=='production'else'host/FAILED-OWN-WORK/evidence/matrix-sandbox/results.json'
  new=browser_rows(e.j(name),mode,hashes);rows+=new;origins.extend((n,'evidence/'+name)for n,status in new if status=='PASS')
 oauth=e.j('containers/current-oauth/gate/phase-outcomes.json');ids=load(H/'phase-ids.json')['current-oauth'];actual(oauth,ids,0)
 native=e.j('containers/current-oauth/gate/oauth-actual.json');assert native['uid']==native['gid']==10001 and native['sourceReadonly']is True and native['currentExecution']is True and native['outcomes']==[{'id':r['id'],'outcome':r['status']}for r in oauth['outcomes']],'C1_OAUTH_NATIVE'
 rows.extend((n,'PASS')for n in ids);origins.extend((n,'evidence/containers/current-oauth/gate/phase-outcomes.json')for n in ids)
 seen=Counter();selected=[];failed=[]
 for n,status in rows:
  seen[n]+=1;r={'ID':n,'occurrence':seen[n]};(selected if status=='PASS'else failed).append(r)
 assert selected==[{'ID':r['ID'],'occurrence':r['occurrence']}for r in p['selected']] and failed==[{'ID':p['failed']['ID'],'occurrence':1}],'C1_EXACT_SELECTED358'
 for row,(n,path)in zip(p['selected'],origins):assert row['ID']==n and row['sourceReport']==path and row['sourceReportSHA256']==e.files[path]['sha256'] and row['oldOwner']==o and row['originalStatus']=='PASS','C1_PER_INSTANCE_ORIGIN'
 return {'type':'C1_EXACT_PRIOR358_RECOMPUTED_V1','status':'PASS_ELIGIBLE_PRIOR_ONLY','originalOwner':o,'artifact':p['original']['artifact'],'zipSHA256':p['original']['zipSHA256'],'source':p['source'],'priorCount':358,'originalCI':'FAILURE','originalBrowser':'ERROR','originalF21':'FAIL_PRESERVED','currentResultsFabricated':False,'closedHistorical':{'current178':178,'identity2':2,'F1':f1},'selected':selected,'freshRequired':p['fresh'],'noticeEvidence':{'version':'C1_N_PRIOR_NOTICE_EXECUTION_PROOF_V1','exactCount':210,'fullRawNoticeRecomputation':False,'rawFieldsSynthesized':False,'originalConjunctiveOutcomeUsedForExact210Only':True}}
