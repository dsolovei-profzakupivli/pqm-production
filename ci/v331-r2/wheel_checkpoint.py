"""Passive checkpoints for the one pinned REG08 original run/check pair."""
from pathlib import Path
import ast,copy,hashlib,sys,time
ORIGINAL_SHA256='d53041b3a0f379f2e79e2d4a59fae6b05434f6e4121126dace1e5bfd525d1ecc'
WAIT="document.querySelector('dialog.reg08-dialog .reg08-scroll').scrollTop>0"
def stamp():return {'hostMonotonicNS':time.perf_counter_ns(),'hostEpochNS':time.time_ns()}
def original_run_values(tb,run):
 matches=[]
 while tb:
  frame=tb.tb_frame
  if frame.f_code is run.__code__ and all(k in frame.f_locals for k in('before','after','center','theme')):
   matches.append(copy.deepcopy({k:frame.f_locals[k]for k in('before','after','center','theme')}))
  tb=tb.tb_next
 assert len(matches)<=1,'EXACT_ORIGINAL_RUN_FRAME'
 return matches[0]if matches else{}
def verify_packet(packet,*,expected_count=None,require_pass=False):
 assert packet['version']=='V334_EXACT_ORIGINAL_WHEEL_CHECKPOINT_1'and packet['scope']=='PASSIVE_ORIGINAL_CHECKPOINT_NOT_A_NEW_TEST_OUTCOME'
 assert packet['originalChecksUnchanged']is True and packet['originalWaitConditionUnchanged']==WAIT and packet['snapshotReplacementUsed']is False
 records=packet['checkpoints'];assert records and(expected_count is None or len(records)==expected_count)
 assert len({r['checkpoint']for r in records})==len(records),'NO_DUPLICATE_CHECKPOINTS'
 for r in records:
  assert r['originalSHA256']==ORIGINAL_SHA256 and r['originalRunFrameCode']=='run'
  v=r['values'];b,a=v['before'],v['after'];assert r['checkpoint']=='actual wheel central-only '+v['theme']and v['theme']in('light','dark')
  truth={'bodyIncreased':a['body']>b['body'],'outerZero':a['outer']==0,'backgroundUnchanged':a['background']==b['background']}
  expected={'bodyIncreased':{'left':a['body'],'right':b['body'],'operator':'>'},'outerZero':{'left':a['outer'],'right':0,'operator':'=='},'backgroundUnchanged':{'left':a['background'],'right':b['background'],'operator':'=='}}
  assert r['conjuncts']==truth and r['operands']==expected and r['originalValue']is all(truth.values()),'EXACT_RAW_OPERANDS_AND_CONJUNCTS'
  assert r['originalOutcome']==('PASS'if r['originalValue']else'FAIL')
  if not r['originalValue']:assert r['exception']['type']=='AssertionError'and r['exception']['message']==r['checkpoint'],'ORIGINAL_ASSERTION_FAILURE_PRESERVED'
  t=r['snapshotTimes'];m=lambda x:x['hostMonotonicNS']
  assert m(t['beforeEvaluateStart'])<=m(t['beforeEvaluateReturn'])<=m(r['wheelDispatch']['dispatchStart'])<=m(r['wheelDispatch']['dispatchReturn'])<=m(t['afterEvaluateStart'])<=m(t['afterEvaluateReturn'])<=m(r['assertionEnter'])<=m(r['assertionReturn']),'ORIGINAL_TIMELINE_ORDER'
  waits=[w for w in r['waitEvaluationsAndReturn']if m(r['wheelDispatch']['dispatchReturn'])<=m(w['enter'])<=m(w['return'])<=m(t['afterEvaluateStart'])]
  assert len(waits)==1 and waits[0]['expression']==WAIT,'EXACT_CURRENT_ORIGINAL_WAIT'
  native=r['currentNativeWheelIdentity']
  if require_pass:assert r['originalOutcome']=='PASS'and isinstance(native,dict)and native['isTrusted']is True and native['deltaX']==0 and native['deltaY']==650,'ACTUAL_CURRENT_NATIVE_WHEEL'
 return True
class Checkpoints:
 def __init__(self,control,page):
  path=Path(control.__file__);raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()==ORIGINAL_SHA256,'EXACT_WHEEL_ORIGINAL_BYTES'
  self.control=control;self.real=page;self.run=control.run;self.run_code=self.run.__code__
  compiled=compile(raw,str(path),'exec');expected=next(c for c in compiled.co_consts if isinstance(c,type(self.run_code))and c.co_name=='run')
  assert self.run_code==expected,'EXACT_FROZEN_RUN_CODE_NOT_A_SHADOW_MODULE'
  self.check_code=next(c for c in self.run_code.co_consts if isinstance(c,type(self.run_code))and c.co_name=='check')
  tree=ast.parse(raw);fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='run')
  self.lines={name:next(n.lineno for n in ast.walk(fn)if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id==name for t in n.targets))for name in('before','after')}
  self.records=[];self.operations=[];self.pending=None;self.evaluations=[];self.timestamps={};self.after_checkpoint=None;self.page=Page(self,page)
 def __enter__(self):
  self.previous=sys.gettrace();assert self.previous is None,'NO_FOREIGN_TRACE_REPLACED';sys.settrace(self.trace);return self
 def __exit__(self,*error):sys.settrace(self.previous)
 def trace(self,frame,event,arg):
  if frame.f_code is self.run_code:
   if event=='line':
    for name,line in self.lines.items():
     if frame.f_lineno==line:self.timestamps[name+'EvaluateStart']=stamp()
    # Returned original operands are copied only from the original run frame.
    # A helper frame can never overwrite them, even on exception unwinding.
    for name in('before','after'):
     if name in frame.f_locals and name+'EvaluateStart'in self.timestamps and name+'EvaluateReturn'not in self.timestamps and frame.f_lineno!=self.lines[name]:self.timestamps[name+'EvaluateReturn']=stamp()
   return self.trace
  if frame.f_code is self.check_code and frame.f_back is not None and frame.f_back.f_code is self.run_code:
   name=frame.f_locals.get('name','')
   if not name.startswith('actual wheel central-only '):return None
   if event=='call':
    run=frame.f_back;values=copy.deepcopy({k:run.f_locals[k]for k in('before','after','center','theme')});b,a=values['before'],values['after']
    operands={'bodyIncreased':{'left':a['body'],'right':b['body'],'operator':'>'},'outerZero':{'left':a['outer'],'right':0,'operator':'=='},'backgroundUnchanged':{'left':a['background'],'right':b['background'],'operator':'=='}}
    conjuncts={'bodyIncreased':a['body']>b['body'],'outerZero':a['outer']==0,'backgroundUnchanged':a['background']==b['background']}
    assert type(frame.f_locals['value'])is bool and all(conjuncts.values())is frame.f_locals['value'],'EXACT_ORIGINAL_CONJUNCTS'
    self.pending={'checkpoint':name,'originalPath':str(Path(self.control.__file__)),'originalSHA256':ORIGINAL_SHA256,'originalRunFrameCode':self.run_code.co_name,'values':values,'operands':operands,'conjuncts':conjuncts,'originalValue':frame.f_locals['value'],'assertionEnter':stamp(),'snapshotTimes':copy.deepcopy(self.timestamps),'wheelOperationOrdinal':len(self.operations),'exception':None}
   elif event=='exception'and self.pending is not None:self.pending['exception']={'type':arg[0].__name__,'message':str(arg[1]),'time':stamp()}
   elif event=='return'and self.pending is not None:
    self.pending['assertionReturn']=stamp();self.pending['originalOutcome']='FAIL'if self.pending['exception']else'PASS';self.records.append(self.pending);self.pending=None;self.timestamps={}
    if self.after_checkpoint and self.records[-1]['originalOutcome']=='PASS':self.after_checkpoint(self.records[-1])
   return self.trace
  return None
 def packet(self,observations=None):
  records=copy.deepcopy(self.records);native=[e for e in(observations or{}).get('events',[])if e.get('kind')=='wheel'and e.get('isTrusted')]
  for r in records:
   i=r['wheelOperationOrdinal']-1;op=self.operations[i]if 0<=i<len(self.operations)else None
   r['wheelDispatch']=copy.deepcopy(op);r['waitEvaluationsAndReturn']=copy.deepcopy(self.evaluations)
   r['currentNativeWheelIdentity']={'seq':native[i]['seq'],'performanceMS':native[i]['performanceMS'],'epochMS':native[i]['epochMS'],'deltaX':native[i]['deltaX'],'deltaY':native[i]['deltaY'],'isTrusted':native[i]['isTrusted']}if op and i<len(native)and(native[i]['deltaX'],native[i]['deltaY'])==(op['deltaX'],op['deltaY'])else'NOT_CAPTURED'
  return {'version':'V334_EXACT_ORIGINAL_WHEEL_CHECKPOINT_1','scope':'PASSIVE_ORIGINAL_CHECKPOINT_NOT_A_NEW_TEST_OUTCOME','originalChecksUnchanged':True,'originalWaitConditionUnchanged':WAIT,'checkpoints':records,'latePassiveObservations':observations,'snapshotReplacementUsed':False,'observerSchedulingImpact':'POSSIBLE_DIAGNOSTIC_LIMITATION'}
class Mouse:
 def __init__(self,session,real):self.s=session;self.real=real
 def __getattr__(self,n):return getattr(self.real,n)
 def wheel(self,dx,dy):
  op={'ordinal':len(self.s.operations)+1,'deltaX':dx,'deltaY':dy,'dispatchStart':stamp()};self.s.operations.append(op)
  try:return self.real.wheel(dx,dy)
  finally:op['dispatchReturn']=stamp()
class Page:
 def __init__(self,session,real):self.s=session;self.real=real;self.mouse=Mouse(session,real.mouse)
 def __getattr__(self,n):return getattr(self.real,n)
 def wait_for_function(self,expression,*args,**kw):
  if expression!=WAIT:return self.real.wait_for_function(expression,*args,**kw)
  entry={'kind':'original-wait','expression':expression,'originalArguments':repr(args),'originalKeywordArguments':copy.deepcopy(kw),'enter':stamp()};self.s.evaluations.append(entry)
  # Same boolean, polling and timeout. Only record each actual evaluation.
  expression="()=>{const value=("+WAIT+");window.__pqmWheelAddressedDiagnostic.waitSamples.push({time:performance.now(),epochMS:performance.timeOrigin+performance.now(),value,body:document.querySelector('dialog.reg08-dialog .reg08-scroll').scrollTop});return value;}"
  try:return self.real.wait_for_function(expression,*args,**kw)
  finally:entry['return']=stamp()

"""Execution-only additions to the accepted exact-frame collector."""
class CausalCheckpointComplete(Exception):pass

def causal_scope():
 import json
 here=Path(__file__).resolve().parent;cfg=json.loads((here/'contract.json').read_bytes())
 if cfg.get('operation')!='v334-exact-wheel-causal-checkpoint':return None
 raw=(here/'wheel-causal-scope.json').read_bytes();scope=json.loads(raw)
 assert hashlib.sha256(raw).hexdigest()==cfg['wheelCausalScopeSHA256'],'CAUSAL_SCOPE_PIN'
 assert scope['version']=='V334_EXACT_LINUX_CAUSAL_CHECKPOINT_1' and scope['source']==cfg['frozenSource']
 assert scope['branch']==cfg['branch'] and scope['parent']==cfg['futureCIParent']
 assert scope['prefix']==[['storage23','synthetic-shared',23],['initialization15','synthetic-shared',15],['simultaneous-activation','synthetic-shared',2],['http485','production',485],['http-negative18','production',18]],'CAUSAL_CLOSED_PREFIX'
 assert scope['prefixLeaves']==543 and scope['maximumOriginalLeafAttempts']==575 and scope['target']=='actual wheel central-only light'
 assert scope['originalSHA256']==ORIGINAL_SHA256 and scope['originalWait']==WAIT
 assert scope['profile']=={'cpus':2,'RAMGiB':4,'memoryPlusSwapGiB':4,'tmpfsGiB':2,'shmGiB':1,'UID':10001,'GID':10001}
 return scope

def run_values(tb,run):
 found=[]
 while tb:
  if tb.tb_frame.f_code is run.__code__:
   v=tb.tb_frame.f_locals
   if isinstance(v.get('outcomes'),list):found.append(copy.deepcopy(v['outcomes']))
  tb=tb.tb_next
 assert len(found)==1,'CAUSAL_EXACT_ORIGINAL_OUTCOMES'
 return found[0]

def causal_capture(session,page,outcomes,exception):
 """Only called after the original check returned or raised; never readiness."""
 import json
 scope=causal_scope();assert scope and len(session.records)==len(session.operations)==1
 original=copy.deepcopy(session.records[0]);passed=original['originalOutcome']=='PASS'
 assert original['checkpoint']==scope['target'] and isinstance(exception,CausalCheckpointComplete if passed else AssertionError)
 assert [r['id']for r in outcomes]==scope['browserPrefixIDs']+([scope['target']]if passed else[])
 assert all(r['status']=='PASS'for r in outcomes)
 remaining=max(0,session.operations[0]['dispatchStart']['hostMonotonicNS']/1e9+15-time.perf_counter())
 completion={'scope':'LATE_ONLY_AFTER_ORIGINAL_ASSERTION','remainingOriginal15sBudget':remaining,'status':'NOT_CAPTURED'}
 if remaining:
  try:
   page.wait_for_function("()=>{const e=window.__pqmWheelAddressedDiagnostic.events;const w=e.find(x=>x.kind==='wheel'&&x.isTrusted);return !!w&&e.some(x=>x.kind==='scrollend'&&x.performanceMS>=w.performanceMS&&String(x.target?.classes).split(' ').includes('reg08-scroll'));}",timeout=max(1,int(remaining*1000)))
   completion['status']='NATIVE_SCROLLEND_OBSERVED'
  except Exception as e:completion.update(errorType=type(e).__name__,status='NOT_CAPTURED_WITHIN_ORIGINAL_BUDGET')
 # Epoch correlation bracket is taken after the original check and late wait.
 h0=stamp();clock=page.evaluate('({epochMS:performance.timeOrigin+performance.now(),performanceMS:performance.now(),dateMS:Date.now()})');h1=stamp()
 completion['clock']={'hostBefore':h0,'browser':clock,'hostAfter':h1}
 late=page.evaluate('window.__pqmWheelAddressedDiagnostic.finish()')
 assert session.records[0]==original,'ORIGINAL_CHECKPOINT_IMMUTABLE'
 packet=session.packet(late);verify_packet(packet,expected_count=1,require_pass=False)
 assert isinstance(packet['checkpoints'][0]['currentNativeWheelIdentity'],dict),'CAUSAL_CURRENT_NATIVE_WHEEL_REQUIRED'
 return {'packet':packet,'originalCases':outcomes,'completion':completion,'browserVersion':page.context.browser.version,'originalException':{'type':type(exception).__name__,'message':str(exception)},'classification':classify_causal(packet,completion)}

def classify_causal(packet,completion):
 """Conservative per-run classification; never retroactively classify old CI."""
 verify_packet(packet,expected_count=1,require_pass=False)
 r=packet['checkpoints'][0];d=packet['latePassiveObservations'];events=d['events']
 wheels=[e for e in events if e['kind']=='wheel'and e.get('isTrusted')]
 assert len(wheels)==1 and wheels[0]['seq']==r['currentNativeWheelIdentity']['seq'],'CAUSAL_SINGLE_CURRENT_WHEEL'
 wheel=wheels[0];assert wheel['deltaX']==0 and wheel['deltaY']==650
 ends=[e for e in events if e['kind']=='scrollend'and e['performanceMS']>=wheel['performanceMS']and 'reg08-scroll'in str(e['target'].get('classes','')).split()]
 c=completion['clock'];lo=c['hostBefore']['hostEpochNS']/1e6-c['browser']['epochMS'];hi=c['hostAfter']['hostEpochNS']/1e6-c['browser']['epochMS']
 epochDelta=(c['hostAfter']['hostEpochNS']-c['hostBefore']['hostEpochNS'])/1e6;monoDelta=(c['hostAfter']['hostMonotonicNS']-c['hostBefore']['hostMonotonicNS'])/1e6
 assert lo<=hi and abs(epochDelta-monoDelta)<5,'CAUSAL_CLOCK_BRACKET'
 checkpoint=r['assertionReturn']['hostEpochNS']/1e6
 result={'scope':'NEW_RUN_ONLY_ORIGINAL_CI_CAUSE_UNKNOWN','originalOutcome':r['originalOutcome'],'clockOffsetBoundsMS':[lo,hi],'nativeCompletion':'NOT_CAPTURED','checkpointBeforeNativeCompletion':'NOT_VERIFIED','alreadyTrueBeforeCurrentWheel':r['values']['before']['body']>0,'lateIsOriginalAfter':False,'classification':'UNKNOWN_INCOMPLETE_COMPLETION'}
 if ends:
  end=ends[0];result.update(nativeCompletion={'seq':end['seq'],'performanceMS':end['performanceMS'],'hostEpochBoundsMS':[end['epochMS']+lo,end['epochMS']+hi]},checkpointBeforeNativeCompletion=checkpoint<end['epochMS']+lo)
  if r['originalOutcome']=='PASS':result['classification']='NATURAL_FAILURE_NOT_REPRODUCED_ORIGINAL_CAUSE_UNKNOWN'
  else:
   snapshots=d['snapshots'];assert snapshots and snapshots[-1]['label']=='diagnostic-final'
   late=snapshots[-1]['state'];b=r['values']['before']
   lateTruth={'bodyIncreased':late['body']['scrollTop']>b['body'],'outerZero':late['outer']['scrollTop']==0,'backgroundUnchanged':late['window']['scrollY']==b['background']}
   result['lateConjuncts']=lateTruth
   validRange=wheel['state']['body']['remainingDown']>0 and any('reg08-scroll'in str(a.get('classes','')).split()for a in wheel['ancestors'])
   noExtraWheel=len(wheels)==1
   # A supplied native end alone or a late531 cannot prove the cause.
   if result['checkpointBeforeNativeCompletion']and result['alreadyTrueBeforeCurrentWheel']and validRange and noExtraWheel and all(lateTruth.values()):
    result['classification']='PREMATURE_ORIGINAL_CHECKPOINT_CAUSALLY_DEMONSTRATED_IN_THIS_RUN'
   elif checkpoint>=end['epochMS']+hi:result['classification']='STABLE_RUNTIME_ASSERTION_FAILURE_ATTRIBUTION_PENDING'
   else:result['classification']='EARLY_OR_AMBIGUOUS_CHECKPOINT_CAUSE_UNKNOWN'
 return result

def verify_prefix(gate,groups,owner,source,execution,controller):
 """Closed five-group subset of the existing strict producer contracts."""
 import json
 from collections import Counter
 from v334_reg08_common import H,load,sha,verify_cases,verify_roles,transcript
 scope=causal_scope();assert [[r['group'],r['mode'],r['actualCount']]for r in groups]==scope['prefix'],'CAUSAL_EXACT_PREFIX_ORDER'
 gate=Path(gate);inventory=load(H/'reg0814/inventory.json');actual=0
 for row in groups:
  rel=Path(row['path']);assert not rel.is_absolute()and '..'not in rel.parts
  p=gate/rel;assert p.resolve().is_relative_to(gate.resolve())and not p.is_symlink()and sha(p)==row['sha256']
  d=load(p);assert d['status']=='PASS'and d['owner']==owner and d['source']==source and d['executionSHA256']==execution
  cases=d['cases'];assert len(cases)==row['actualCount']and all(r.get('status','PASS')=='PASS'and r.get('PASS',True)is True for r in cases)
  spec=next(r for r in inventory if r['mode']==row['mode']and r['group']==row['group'])
  if row['mode']=='synthetic-shared':
   assert d['mode']==row['mode']and d['group']==row['group']and type(d['pid'])is int and d['pid']>0
   if row['group']=='simultaneous-activation':
    ids=['simultaneous activation one winner one conflict','only one overlapping rule active']
    assert spec['referenceOrderedIDs']==[]and spec['caseIDs']==ids and spec['count']==2
   else:ids=spec['referenceOrderedIDs']
   assert Counter(c['id']for c in cases)==Counter(ids),'CAUSAL_NATIVE_EXACT_IDS'
   process=load(p.parent/'launch/PROCESS.json');assert process['exitCode']==0 and process['source']==owner['source']
   assert process['argv']==['/execution/v334_reg08_native.py','--child',row['group'],'/evidence/gate/'+row['group']+'/RESULT.json']
  else:
   roles=load(p.parent/'ACTUAL-KERNEL-ROLES.json');verify_roles(roles['observer'],roles['fixture'],controller)
   ready=load(p.parent/'READY.json');assert ready['PID']==roles['fixture']['pid']and ready['kernel']==roles['fixture']and ready['source']==source and ready['mode']==row['mode']and ready['group']==row['group']
   wire=transcript(p.parent,row['mode'],row['group'],ready['PID'],owner['source'],execution);packet=wire['packets'][1]
   events=load(p.parent/'HTTP.json');assert packet['events']==events and packet['cases']==cases
   assert d['eventsSHA256']==hashlib.sha256(json.dumps(events,ensure_ascii=False).encode()).hexdigest()
   assert verify_cases(row['group'],row['mode'],cases,events)==d['receipt']
   clean=load(p.parent/'CLEANUP.json');process=load(p.parent/'PROCESS.json')
   assert clean['status']=='PASS'and clean['errors']==[]and clean['fixtureRemoved']and clean['threadStopped']and clean['primaryFailure']is None
   assert process['exitCode']==0 and process['pid']==ready['PID']and process['source']==owner['source']
   assert process['argv']in [[exe,'-B','/execution/v334_reg08_fixture.py',row['mode'],row['group']]for exe in('/usr/local/bin/python','/usr/local/bin/python3.12')]
  actual+=len(cases)
 assert actual==543
 return actual

def verify_causal_gate(gate,owner,source,execution):
 import json
 from v334_reg08_common import H,load,sha,verify_roles,transcript
 gate=Path(gate);scope=causal_scope();r=load(gate/'CAUSAL-RESULT.json')
 assert r['version']==scope['version']and r['owner']==owner and r['source']==source and r['executionSHA256']==execution and r['scopeSHA256']==sha(H/'wheel-causal-scope.json')
 assert r['diagnosticOnly']and not r['fullGatePASS']and r['originalOutcome']in('PASS','FAIL')and not r['harnessError']
 verify_prefix(gate,r['prefixGroups'],owner,source,execution,r['controllerPID'])
 assert load(gate/'SOURCE-PRE.json')==load(gate/'SOURCE-POST.json')==source
 b=gate/'production-browser59';roles=load(b/'ACTUAL-KERNEL-ROLES.json');verify_roles(roles['observer'],roles['fixture'],r['controllerPID'])
 ready=load(b/'READY.json');assert ready['PID']==roles['fixture']['pid']and ready['kernel']==roles['fixture']and ready['source']==source
 wire=transcript(b,'production','browser59',ready['PID'],owner['source'],execution)
 assert wire['packets'][1]['events']==load(b/'HTTP.json')
 clean=load(b/'CLEANUP.json');process=load(b/'PROCESS.json');assert clean['status']=='PASS'and clean['errors']==[]and clean['fixtureRemoved']and clean['threadStopped']and clean['primaryFailure']is None
 assert process['pid']==ready['PID']and process['exitCode']==0 and process['source']==owner['source']
 assert process['argv']in [[exe,'-B','/execution/v334_reg08_fixture.py','production','browser59']for exe in('/usr/local/bin/python','/usr/local/bin/python3.12')]
 capture=load(b/'CAUSAL-CAPTURE.json');assert capture['owner']==owner and capture['source']==source and capture['observerPID']==r['controllerPID']and capture['fixturePID']==ready['PID']and capture['collectorSHA256']==sha(H/'wheel_checkpoint.py')
 data=capture['capture'];packet=data['packet'];verify_packet(packet,expected_count=1,require_pass=False)
 record=packet['checkpoints'][0];assert record['originalOutcome']==r['originalOutcome']and record['values']['theme']=='light'
 assert [c['id']for c in data['originalCases']]==scope['browserPrefixIDs']+([scope['target']]if r['originalOutcome']=='PASS'else[])
 assert all(c['status']=='PASS'for c in data['originalCases'])and r['originalLeafAttempts']==575
 assert data['classification']==classify_causal(packet,data['completion'])
 assert data['completion']['status']=='NATIVE_SCROLLEND_OBSERVED','CAUSAL_REQUIRED_NATIVE_COMPLETION'
 assert data['browserVersion']and load(b/'BROWSER.json')['pageErrors']==[]
 browser=load(b/'BROWSER.json');assert browser['source']==owner['source']and browser['observerPID']==r['controllerPID']and browser['fixturePID']==ready['PID']and browser['mode']=='production'and browser['group']=='browser59'
 assert load(gate/'EXIT.json')=={'exitCode':0 if r['originalOutcome']=='PASS'else 1,'completedGroups':5,'expectedGroups':5,'diagnosticOnly':True}
 assert not(gate/'REG08-INDEX.json').exists()and not(gate/'GATE-RESULT.json').exists(),'NO_DIAGNOSTIC_GATE_CREDIT'
 if r['originalOutcome']=='FAIL':
  failure=load(b/'BROWSER-PRIMARY-FAILURE.json');assert failure['actualPartialAssertions']==data['originalCases']and 'AssertionError: actual wheel central-only light'in failure['traceback']
  assert load(b/'WHEEL-ORIGINAL-FAILURE-OPERANDS.json')['values']==record['values']
 return {'evidenceCompleteness':'PASS_DIAGNOSTIC_ONLY','originalAssertion':r['originalOutcome'],'conjuncts':record['conjuncts'],'operands':record['operands'],'causality':data['classification'],'prefixExecutions':543,'originalLeafAttempts':575,'owner':owner,'ReleaseGate':'NO_GO_UNCHANGED'}
