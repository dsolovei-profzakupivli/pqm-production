"""Current REG09/10/12 lanes within unchanged v333-contracts deadline/profile."""
from pathlib import Path,PurePosixPath
from collections import Counter
import hashlib,json,os,secrets,subprocess,sys,time
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def exact(expected,rows):
 assert type(rows)is list and [r['id']for r in rows]==expected and Counter(r['id']for r in rows)==Counter(expected),'CURRENT_EXACT_IDS_ORDER'
 assert all(r.get('outcome')=='PASS'for r in rows),'CURRENT_ACTUAL_FAILURE'
def payload(root,mode,group,*,actual_linux=True,cleanup_name='FIXTURE-CLEANUP.json'):
 root=Path(root);spec=load(H/'v333-current.json');rule=spec['groups'][group];rows=[];subs=[]
 if group in('primary','person'):
  rows=load(root/'OUTCOMES.json');subs=load(root/'SUBTESTS.json');summary=load(root/'SUMMARY.json');assert summary['passed']is True and summary['actual']==10 and Counter(summary['expected'])==Counter(rule['ids'])
  assert len(subs)==rule['subtests']and all(r['outcome']=='PASS'for r in subs),'CURRENT_SUBTESTS'
  assert [{'id':r['id'],'subtest':r['subtest']}for r in subs]==rule['subtestInventory'],'CURRENT_EXACT_SUBTEST_INVENTORY'
 elif group=='browser':
  for n in('BROWSER-OUTCOMES.json','PERSON-BROWSER-OUTCOMES.json','REG09-BROWSER-OUTCOMES.json'):rows+=load(root/n)
  summary=load(root/'SUMMARY.json');assert summary['actual']==33 and summary['outcomes']=='PASS'and not load(root/'PAGE-ERRORS.json')
  assert {p.name for p in root.glob('*.png')}==set(spec['browserScreenshots']),'CURRENT_SCREENSHOT_INVENTORY'
  assert load(root/'REG09-NETWORK.json')['noManualUpdatePOST']is True and load(root/'BROWSER-HTTP.json')
 else:
  rows=load(root/'OUTCOMES.json');summary=load(root/'SUMMARY.json');assert summary['mode']==mode and summary['actualOutcomes']==len(rule['ids'])and summary['actualLinux']is actual_linux
 exact(rule['ids'],rows);assert all(v is True for v in load(root/cleanup_name).values()),'CURRENT_FIXTURE_CLEANUP'
 if group!='browser':assert load(root/'HTTP-TRACE.json'),'CURRENT_HTTP_TRACE_REQUIRED'
 return {'group':group,'mode':mode,'actualIDs':[r['id']for r in rows],'subtests':len(subs),'status':'PASS'}
def verify(out,owner):
 out=Path(out);cfg=load(H/'contract.json');spec=load(H/'v333-current.json');identity=load(H/'source-identity.json');by={r['path']:r for r in identity['productEntries']+identity['validationEntries']};actual=[];subtests=0
 assert owner['source']==spec['source']==cfg['frozenSource'],'CURRENT_SOURCE_OWNER'
 for mode in('production','sandbox'):
  for group,rule in spec['groups'].items():
   root=out/'changed'/(mode+'-'+group);entry=load(root/'CURRENT-ENTRY.json');end=load(root/'CURRENT-EXIT.json');process=load(root/'PROCESS.json');launch=load(root/'LAUNCH-CONTEXT.json');child=load(root/'CHILD-ENTRY.json');binding=load(root/'SOURCE-BINDING.json');transport=load(root/'CLEANUP.json')
   assert entry['owner']==end['owner']==process['owner']==launch['owner']==child['owner']==binding['owner']==owner,'CURRENT_CHILD_OWNER'
   proof=cfg['frozenSource']|{'files':1510,'identitySHA256':cfg['sourceIdentitySHA256']};assert entry['source']==end['sourceBefore']==end['sourceAfter']==binding['source']==proof and binding['trees']==cfg['frozenSource'],'CURRENT_CHILD_SOURCE'
   pid=process['pid'];assert type(pid)is int and pid>0 and pid==entry['PID']==end['PID']==binding['PID']==child['pid']and entry['UID']==binding['UID']==10001,'CURRENT_CHILD_PID_UID'
   assert entry['mode']==end['mode']==binding['mode']==mode and entry['group']==end['group']==binding['group']==group and binding['startupT0Rows']==0,'CURRENT_CHILD_CASE'
   nonce=entry['nonce'];assert len(nonce)==64 and nonce==end['nonce']==binding['nonce']and hashlib.sha256(nonce.encode()).hexdigest()==process['nonceSHA256'],'CURRENT_CHILD_NONCE'
   assert entry['script']=='/execution/adapters/'+rule['script']and entry['scriptSHA256']==rule['scriptSHA256']and entry['executionSHA256']==sha(H/'execution-manifest.json'),'CURRENT_CHILD_INPUT'
   assert process['argv'][1:]==['-B','/execution/adapters/transport_child.py','/execution/adapters/v333_changed_child.py',mode,group]and type(process['exitCode'])is int and process['exitCode']==0,'CURRENT_EXACT_LAUNCH_EXIT'
   assert type(end['exitCode'])is int and end['exitCode']==0 and end['primaryFailure']is None and end['stoppedMonotonic']>=entry['startedMonotonic']
   assert transport=={'status':'PASS','primaryFailure':None,'cleanupError':None,'runtimeRemoved':True},'CURRENT_TRANSPORT_CLEANUP'
   assert binding['loadedModules']and any(r['module']=='server'for r in binding['loadedModules'])
   for row in binding['loadedModules']:
    p=PurePosixPath(row['actualSource']);assert p.is_absolute()and '..'not in p.parts and str(p).startswith('/candidate/');n=p.relative_to('/candidate').as_posix();assert n in by and row['sha256']==by[n]['sha256'],'CURRENT_MODULE_ORIGIN'
   origins=load(root/'CURRENT-MODULE-ORIGINS.json');present=set()
   for row in origins:
    p=PurePosixPath(row['path']);assert p.is_absolute()and '..'not in p.parts and str(p).startswith('/candidate/');n=p.relative_to('/candidate').as_posix();assert n in by and row['sha256']==by[n]['sha256'];present.add(n)
   assert {'server.py',*rule['requiredModules']}<=present,'CURRENT_REQUIRED_MODULE_CLOSURE'
   for descriptor in spec['descriptors']:assert descriptor['path']in by and descriptor['sha256']==by[descriptor['path']]['sha256'],'CURRENT_DESCRIPTOR_PIN'
   if group=='browser':
    from v333_verify import verify_browser_home
    verify_browser_home(load(root/'BROWSER-HOME.json'),owner,pid)
    pre=load(root/'BROWSER-PRESTART.json');assert pre['owner']==owner and pre['PID']==pid and pre['UID']==10001 and pre['nonce']==nonce and pre['beforeCandidateServerImport']is True and entry['startedMonotonic']<=pre['browserStartedMonotonic']<=binding['nativeImportedAtMonotonic']<=end['stoppedMonotonic'],'CURRENT_BROWSER_NATIVE_START_ORDER'
   result=payload(root,mode,group);subtests+=result['subtests'];actual.extend('REG091012:'+mode+':'+group+':'+n for n in rule['ids'])
 assert actual==spec['phaseIDs']and subtests==32,'CURRENT_PHASE_INVENTORY'
 return {'status':'PASS','mandatoryOutcomes':106,'supplementalSubtests':32,'additionalIndependentControls':58,'source':cfg['frozenSource'],'phaseIDs':actual}
def run(out):
 import r2_runtime as R
 from r2_job_context import transport_environment
 out=Path(out);spec=load(H/'v333-current.json');owner=R.load('/work/OWNER.json')
 for mode in('production','sandbox'):
  for group in spec['groups']:
   target=out/'changed'/(mode+'-'+group);target.mkdir(parents=True);env=transport_environment(target,'v333-contracts');nonce=secrets.token_hex(32);env.update(V333_CURRENT_NONCE=nonce,V333_CURRENT_GROUP=group,PQM_R2_TEST_MODE=mode)
   command=[sys.executable,'-B',str(R.HERE/'adapters/transport_child.py'),str(R.HERE/'adapters/v333_changed_child.py'),mode,group];started=time.monotonic()
   with(target/'stdout.log').open('xb')as stdout,(target/'stderr.log').open('xb')as stderr:
    p=subprocess.Popen(command,cwd=R.C,env=env,stdout=stdout,stderr=stderr)
    try:p.wait(timeout=600)
    except BaseException:
     if p.poll()is None:p.kill()
     p.wait(timeout=20);raise
    finally:R.save(target/'PROCESS.json',{'argv':command,'pid':p.pid,'exitCode':p.poll(),'startedMonotonic':started,'owner':owner,'source':R.CFG['frozenSource'],'nonceSHA256':hashlib.sha256(nonce.encode()).hexdigest()})
   assert p.returncode==0,('CURRENT_CHILD_FAILURE',mode,group)
 return verify(out,owner)
