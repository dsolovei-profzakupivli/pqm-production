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
def verify_packet(packet,*,expected_count=None,require_pass=False,require_sync=False):
 assert packet['version']=='V334_EXACT_ORIGINAL_WHEEL_CHECKPOINT_1'and packet['scope']in('PASSIVE_ORIGINAL_CHECKPOINT_NOT_A_NEW_TEST_OUTCOME','ORIGINAL_WHEEL_CHECKPOINT_WITH_APPROVED_SYNC_1')
 if require_sync:assert packet['scope']=='ORIGINAL_WHEEL_CHECKPOINT_WITH_APPROVED_SYNC_1'and packet['synchronizationCorrectionApplied']=='V334_CURRENT_WHEEL_SYNC_1','MANDATORY_CURRENT_SYNC_RECEIPT'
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
  if require_sync:verify_synchronization(r)
 if require_sync:
  assert len({r['operationSynchronization']['nonce']for r in records})==len(records)and len({r['currentNativeWheelIdentity']['seq']for r in records})==len(records),'NO_REUSED_WHEEL_OPERATION_PROOF'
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
   proof=op.get('synchronization')if op else None
   r['operationSynchronization']=copy.deepcopy(proof)
   matching=[e for e in native if proof and proof['nativeWheel']and e['seq']==proof['nativeWheel']['seq']]
   r['currentNativeWheelIdentity']={k:matching[0][k]for k in('seq','performanceMS','epochMS','deltaX','deltaY','isTrusted')}if len(matching)==1 else'NOT_CAPTURED'
  return {'version':'V334_EXACT_ORIGINAL_WHEEL_CHECKPOINT_1','scope':'ORIGINAL_WHEEL_CHECKPOINT_WITH_APPROVED_SYNC_1','synchronizationCorrectionApplied':SYNC_VERSION,'legacyPositiveScrollTopIsCompletionProof':False,'originalChecksUnchanged':True,'originalWaitConditionUnchanged':WAIT,'checkpoints':records,'operationTraces':copy.deepcopy(self.operations),'waitTraces':copy.deepcopy(self.evaluations),'latePassiveObservations':observations,'snapshotReplacementUsed':False,'observerSchedulingImpact':'POSSIBLE_DIAGNOSTIC_LIMITATION'}
SYNC_VERSION='V334_CURRENT_WHEEL_SYNC_1'
SYNC_IDLE="()=>window.__pqmWheelAddressedDiagnostic.syncIdle()"
SYNC_READY="nonce=>{const s=window.__pqmWheelAddressedDiagnostic.currentWheelStatus(nonce);return s.error||s.complete?s:false;}"
EXISTING_WHEEL_TIMEOUT_MS=15000
def remaining_ms(op):
 left=(op['deadlineMonotonicNS']-time.perf_counter_ns())/1e6
 if left<=0:raise TimeoutError('CURRENT_WHEEL_EXISTING_15000MS_DEADLINE')
 return left

def verify_synchronization(record):
 import re
 op=record['wheelDispatch'];s=record['operationSynchronization'];b=record['values']['before'];center=record['values']['center']
 assert s['version']==SYNC_VERSION and re.fullmatch('[a-f0-9]{32}',s['nonce'])and s['nonce']==op['nonce'],'WHEEL_SYNC_EXACT_OPERATION_NONCE'
 assert type(s['ordinal'])is int and s['ordinal']==record['wheelOperationOrdinal']==op['ordinal']and s['theme']==record['values']['theme']
 assert s['phase']=='COMPLETED'and s['error']is None and type(s['wheelCount'])is int and s['wheelCount']==1,'WHEEL_SYNC_CURRENT_COMPLETE_ONCE'
 p=s['pre'];assert p['originalBefore']==b and p['originalCenter']==center and p['requestedPoint']=={'x':center['x']+center['width']-30,'y':center['y']+center['height']/2}
 assert p['hitInsideBody']is True and p['pointer']['isTrusted']is True and p['body']['scrollTop']==b['body']and p['outer']['scrollTop']==b['outer']and p['background']['scrollTop']==b['background'],'WHEEL_SYNC_ACTUAL_PREINPUT_STATE'
 assert p['body']['clientHeight']>0 and p['body']['scrollHeight']-p['body']['clientHeight']==p['body']['maxScrollTop']and p['body']['remainingDown']==p['body']['maxScrollTop']-b['body']and p['body']['remainingDown']>0,'WHEEL_SYNC_REAL_PREINPUT_RANGE'
 w=s['nativeWheel'];assert w['isTrusted']is True and type(w['seq'])is int and type(s['armSequence'])is int and w['seq']>s['armSequence']and(w['deltaX'],w['deltaY'])==(s['deltaX'],s['deltaY'])==(op['deltaX'],op['deltaY'])==(0,650),'WHEEL_SYNC_CURRENT_NATIVE_EVENT'
 assert(w['clientX'],w['clientY'])==(p['pointer']['clientX'],p['pointer']['clientY'])and w['seq']==record['currentNativeWheelIdentity']['seq']
 assert s['scrolls']and s['completions'],'WHEEL_SYNC_ACTUAL_SCROLL_AND_END'
 for e in s['scrolls']+s['completions']:assert e['operationNonce']==s['nonce']and e['seq']>w['seq']and e['isTrusted']is True and e['targetRole']in('body','outer','background','document','descendant')
 for end in s['completions']:
  assert end['kind']=='scrollend'and end['seq']>end['firstScrollSeq']>w['seq']
  assert any(x['seq']==end['firstScrollSeq']and x['kind']=='scroll'and x['target']==end['target']for x in s['scrolls']),'WHEEL_SYNC_MATCHING_CURRENT_SCROLLEND'
 waits=record['waitEvaluationsAndReturn'];own=[x for x in waits if x.get('operationNonce')==s['nonce']];assert len(own)==1
 gate=own[0];assert gate['gateStatus']=={'nonce':s['nonce'],'phase':'COMPLETED','error':None,'wheelCount':1,'complete':True,'pendingCurrentScrolls':0}
 n=lambda t:t['hostMonotonicNS']
 assert n(op['prepareStart'])<n(op['dispatchStart'])<=n(op['dispatchReturn'])<=n(gate['enter'])<=n(gate['synchronizationReturn'])<=n(gate['originalBooleanEnter'])<=n(gate['return'])<=n(record['snapshotTimes']['afterEvaluateStart'])
 assert op['deadlineMonotonicNS']==n(op['prepareStart'])+EXISTING_WHEEL_TIMEOUT_MS*1000000 and n(gate['return'])<=op['deadlineMonotonicNS']and 0<gate['originalEffectiveTimeoutMS']<=EXISTING_WHEEL_TIMEOUT_MS,'WHEEL_SYNC_EXISTING_SHARED_DEADLINE'
 return True

class Mouse:
 def __init__(self,session,real):self.s=session;self.real=real
 def __getattr__(self,n):return getattr(self.real,n)
 def move(self,x,y,*args,**kw):
  self.s.lastMove={'x':x,'y':y,'enter':stamp()}
  try:return self.real.move(x,y,*args,**kw)
  finally:self.s.lastMove['return']=stamp()
 def wheel(self,dx,dy):
  import secrets
  frame=sys._getframe(1);assert frame.f_code is self.s.run_code and all(k in frame.f_locals for k in('before','center','theme')),'WHEEL_SYNC_EXACT_ORIGINAL_CALLER'
  assert(dx,dy)==(0,650)and hasattr(self.s,'lastMove'),'WHEEL_SYNC_ONE_ORIGINAL_ACTION'
  point={k:self.s.lastMove[k]for k in('x','y')};center=frame.f_locals['center'];assert point=={'x':center['x']+center['width']-30,'y':center['y']+center['height']/2}
  op={'ordinal':len(self.s.operations)+1,'nonce':secrets.token_hex(16),'deltaX':dx,'deltaY':dy,'prepareStart':stamp(),'originalBefore':copy.deepcopy(frame.f_locals['before'])};op['deadlineMonotonicNS']=op['prepareStart']['hostMonotonicNS']+EXISTING_WHEEL_TIMEOUT_MS*1000000;self.s.operations.append(op)
  try:
   # A previous event's end cannot be used as the current event's completion.
   self.s.real.wait_for_function(SYNC_IDLE,timeout=remaining_ms(op))
   op['preDispatch']=self.s.real.evaluate('input=>window.__pqmWheelAddressedDiagnostic.armCurrentWheel(input)',{'nonce':op['nonce'],'ordinal':op['ordinal'],'deltaX':dx,'deltaY':dy,'before':op['originalBefore'],'center':copy.deepcopy(center),'theme':frame.f_locals['theme'],'point':point})
   op['dispatchStart']=stamp()
   try:return self.real.wheel(dx,dy)
   finally:op['dispatchReturn']=stamp()
  except BaseException as e:
   op['failure']={'type':type(e).__name__,'message':str(e),'time':stamp()}
   try:op['failureObservation']=self.s.real.evaluate('window.__pqmWheelAddressedDiagnostic.currentWheelSyncSnapshot()')
   except Exception as secondary:op['observationError']=type(secondary).__name__
   raise

class Page:
 def __init__(self,session,real):self.s=session;self.real=real;self.mouse=Mouse(session,real.mouse)
 def __getattr__(self,n):return getattr(self.real,n)
 def wait_for_function(self,expression,*args,**kw):
  if expression!=WAIT:return self.real.wait_for_function(expression,*args,**kw)
  op=self.s.operations[-1];assert 'dispatchReturn'in op and not any(x.get('operationNonce')==op['nonce']for x in self.s.evaluations),'WHEEL_SYNC_SINGLE_WAIT_FOR_CURRENT_ACTION'
  entry={'kind':'original-wait','expression':expression,'originalArguments':repr(args),'originalKeywordArguments':copy.deepcopy(kw),'operationNonce':op['nonce'],'enter':stamp()};self.s.evaluations.append(entry)
  try:
   handle=self.real.wait_for_function(SYNC_READY,arg=op['nonce'],timeout=remaining_ms(op));entry['synchronizationReturn']=stamp();entry['gateStatus']=handle.json_value()
   assert entry['gateStatus']['complete']is True and entry['gateStatus']['error']is None,'CURRENT_WHEEL_DELIVERY_COMPLETION_REQUIRED'
   snapshot=self.real.evaluate('window.__pqmWheelAddressedDiagnostic.currentWheelSyncSnapshot()');matches=[r for r in snapshot['operations']if r['nonce']==op['nonce']];assert len(matches)==1;op['synchronization']=matches[0]
   left=remaining_ms(op);assert kw.get('timeout',EXISTING_WHEEL_TIMEOUT_MS)<=EXISTING_WHEEL_TIMEOUT_MS;effective=min(left,kw.get('timeout',EXISTING_WHEEL_TIMEOUT_MS));entry['originalEffectiveTimeoutMS']=effective;entry['originalBooleanEnter']=stamp()
   expression="()=>{const value=("+WAIT+");window.__pqmWheelAddressedDiagnostic.waitSamples.push({time:performance.now(),epochMS:performance.timeOrigin+performance.now(),value,body:document.querySelector('dialog.reg08-dialog .reg08-scroll').scrollTop});return value;}"
   return self.real.wait_for_function(expression,*args,**dict(kw,timeout=effective))
  except BaseException as e:
   entry['failure']={'type':type(e).__name__,'message':str(e),'time':stamp()}
   try:op['failureObservation']=self.real.evaluate('window.__pqmWheelAddressedDiagnostic.currentWheelSyncSnapshot()')
   except Exception as secondary:op['observationError']=type(secondary).__name__
   raise
  finally:entry['return']=stamp()
