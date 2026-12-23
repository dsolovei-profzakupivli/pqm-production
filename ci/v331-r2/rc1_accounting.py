"""Exact RC1 accounting; stress errors never become product success or disappear."""
from pathlib import Path,PurePosixPath
from collections import Counter
import hashlib,json,math
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def clock_ns(n):assert type(n)is int and n>0,'VALID_MONOTONIC_NS_REQUIRED'
def safe(root,name):
 p=PurePosixPath(name);root=Path(root)
 assert isinstance(name,str)and p.parts and not p.is_absolute()and '..'not in p.parts and '\\'not in name,'EVIDENCE_RELATIVE_PATH'
 target=root.joinpath(*p.parts)
 for at in [root,*[root.joinpath(*p.parts[:i])for i in range(1,len(p.parts)+1)]]:assert not at.is_symlink()and not getattr(at,'is_junction',lambda:False)(),'EVIDENCE_ALIAS'
 assert root==root.resolve(strict=True)and target.resolve(strict=True).is_relative_to(root),'EVIDENCE_BOUNDARY'
 assert target.is_file(),'EVIDENCE_REQUIRED_FILE';return target
def exact(rows,ids,*,allowed=('PASS',)):
 assert type(rows)is list and Counter(r['id']for r in rows)==Counter(ids),'EXACT_OUTCOME_MULTISET'
 assert all(set(r)>={'id','outcome'}and r['outcome']in allowed for r in rows),'ACTUAL_OUTCOME_REQUIRED'
 return {r['id']:r for r in rows}
def percentiles(samples):
 assert all(type(s)in(int,float)and math.isfinite(s)and s>=0 for s in samples),'INVALID_LATENCY'
 ordered=sorted(samples);n=len(ordered)
 return {'n':n,'max':max(ordered,default=None),'p50':ordered[math.ceil(.5*n)-1]if n else None,'p95':ordered[math.ceil(.95*n)-1]if n>=20 else'INSUFFICIENT_SAMPLES','p99':ordered[math.ceil(.99*n)-1]if n>=100 else'INSUFFICIENT_SAMPLES','method':'nearest-rank'}
def stress(root,report,binding):
 assert report['binding']==binding and report['status']=='PASS'and report['readiness']is True and report['workerError']is None and report['windowIncludesCollectorWait']is False,'STRESS_COMPLETENESS'
 assert report['timeoutSeconds']==2 and report['cadenceSeconds']==.025 and report['applicationRetry']is False,'STRESS_CONTRACT'
 path=safe(root,report['ledger']);assert sha(path)==report['ledgerSHA256']and path.stat().st_size==report['ledgerBytes'],'STRESS_LEDGER_HASH'
 events=[json.loads(line)for line in path.read_text(encoding='utf8').splitlines()];assert events and [e['seq']for e in events]==list(range(1,len(events)+1)),'STRESS_LEDGER_SEQUENCE'
 for e in events:assert type(e['seq'])is int;clock_ns(e['monotonic_ns'])
 assert sum(e['event']=='READY'for e in events)==1 and events[-1]['event']=='collector-finish'and not any(e['event']=='worker-error'for e in events),'STRESS_LIFECYCLE'
 starts={};ends={};executes={}
 for e in events:
  if e['event']=='attempt-start':assert e['attempt']not in starts;starts[e['attempt']]=e
  elif e['event']in('commit','error'):assert e['attempt']not in ends;ends[e['attempt']]=e
  elif e['event']=='execute':assert e['attempt']not in executes;executes[e['attempt']]=e
 assert set(starts)==set(ends)==set(range(1,len(starts)+1)),'STRESS_ATTEMPT_TERMINALS'
 attempts=report['attempts'];assert Counter(r['attempt']for r in attempts)==Counter(starts.keys()),'STRESS_REPORTED_ATTEMPTS'
 assert type(report['pid'])is int and report['pid']>0 and all(e['pid']==report['pid']for e in events),'STRESS_PROCESS_BINDING'
 for r in attempts:
  assert type(r['attempt'])is int and r['attempt']>0 and type(r['token'])is int and r['token']>0,'STRESS_INTEGER_ID_TOKEN'
  clock_ns(r['start_ns']);clock_ns(r['end_ns'])
  a=starts[r['attempt']];b=ends[r['attempt']]
  assert a['phase']==b['phase']==r['phase']and a['token']==b['token']==r['token']and a['monotonic_ns']==r['start_ns']and b['monotonic_ns']==r['end_ns']and r['end_ns']>=r['start_ns'],'STRESS_ATTEMPT_CLOCK_TOKEN'
  assert (r['status']=='COMMIT')==(b['event']=='commit')and r['status']in('COMMIT','ERROR'),'STRESS_OUTCOME_CONTRADICTION'
  if r['execute_ns']is not None:assert r['attempt']in executes and executes[r['attempt']]['monotonic_ns']==r['execute_ns']and r['start_ns']<=r['execute_ns']<=r['end_ns']and executes[r['attempt']]['phase']==r['phase']and executes[r['attempt']]['token']==r['token']
  else:assert r['attempt']not in executes
  if r['status']=='COMMIT':assert r['execute_ns']is not None and r.get('error')is None
  else:assert r['error']and b['error']==r['error']
 assert type(report['baselineRows'])is int and type(report['storedRows'])is int and report['storedRows']-report['baselineRows']==sum(r['status']=='COMMIT'for r in attempts),'STRESS_DURABLE_ROW_COUNT'
 from adapters.resource_v4 import PhaseWriter
 frames={r['token']:r for r in report['frames']};assert len(frames)==len(report['frames']),'STRESS_DUPLICATE_FRAME_TOKEN';out=[]
 for r in attempts:assert r['token']in frames and r['phase']==frames[r['token']]['phase']and r['attribution']==PhaseWriter.attribution(frames[r['token']],r),'STRESS_FULL_ATTEMPT_ATTRIBUTION'
 for phase in('apply','nazk'):
  windows=[f for f in frames.values()if f['phase']==phase];assert len(windows)==1 and windows[0]['start_ns']is not None and windows[0]['end_ns']is not None and windows[0]['end_ns']>=windows[0]['start_ns'],'STRESS_PHASE_WINDOW'
  clock_ns(windows[0]['start_ns']);clock_ns(windows[0]['end_ns'])
  f=windows[0];samples=[r for r in attempts if r['token']==f['token']];assert samples,'STRESS_PHASE_NOT_EXERCISED'
  ready=next(e for e in events if e['event']=='READY');assert ready['monotonic_ns']<=f['start_ns']and events[-1]['monotonic_ns']>=max(r['end_ns']for r in attempts),'STRESS_READY_OR_FINISH_WINDOW'
  for r in samples:assert r['attribution']==PhaseWriter.attribution(f,r),'STRESS_ATTRIBUTION'
  success=[r for r in samples if r['status']=='COMMIT'and r['attribution']=='inside'];errors=[r for r in samples if r['status']=='ERROR'and r['attribution']in('inside','overlap')]
  verdict='PASS'if success and not errors else'FAIL'
  ticks=[f['start_ns'],*[r['end_ns']for r in success],f['end_ns']];gaps=[(b-a)/1e9 for a,b in zip(ticks,ticks[1:])]
  out.append({'id':'V332R1.RC1.I.SQL.'+phase,'outcome':verdict,'commitsInside':len(success),'errors':len(errors),'rawAttempts':len(samples),'windowSeconds':(f['end_ns']-f['start_ns'])/1e9,'longestNoSuccessGapSeconds':max(gaps),'firstCommitGapSeconds':gaps[0],'afterLastCommitGapSeconds':gaps[-1],'latency':percentiles([(r['end_ns']-r['start_ns'])/1e9 for r in success])})
 return out
def writers(root,report):
 requests=load(safe(root,report['requests']));outcomes=load(safe(root,report['results']));frames=report['windows'];by={r['requestID']:r for r in requests};assert len(by)==len(requests),'DUPLICATE_HTTP_REQUEST_ID'
 verify_http(root,report['binding'],requests)
 assert not report['errors'],'PRODUCT_WRITER_ERRORS'
 counts={};latencies={};used=[]
 for row in outcomes:
  id=row['id'];phase=id.rsplit('.',1)[1];frame=frames[phase];rs=[by[r]for r in row['requests']];assert rs,'WRITER_NO_ACTUAL_HTTP'
  clock_ns(frame['start_ns']);clock_ns(frame['end_ns'])
  assert frame['start_ns']<frame['end_ns']and frame['owner']==report['binding'],'WRITER_PHASE_BINDING'
  for r in rs:
   a=r['admission'];assert a and a['path']==r['path']and a['phase']==phase and r['phase']==phase,'WRITER_ADMISSION'
   for n in(r['dispatch_ns'],a['at_ns'],r['response_ns'],r['readback_ns']):clock_ns(n)
   role='admin'if any(x in id for x in('.W06.','.W10.','.W11.'))else'officer'
   assert r['role']==a['role']==role and a['actor']=='v330.'+role,'ACTUAL_HTTP_ROLE_ACTOR'
   if role=='officer':assert a['officerID']==33001,'ACTUAL_OFFICER_ID'
   assert frame['start_ns']<=r['dispatch_ns']<=a['at_ns']<=frame['end_ns'],'LATE_WRITER_NOT_PHASE_COVERAGE'
   if not any(x in id for x in('.W10.','.W11.')):
    state=a['phaseState'];assert state and state['alive']is True and r['dispatch_ns']<=state['observed_ns']<=a['at_ns'],'STOCK_PHASE_NOT_ALIVE_AT_ADMISSION'
    if phase=='apply':assert state['cycleID']==frame['cycleID']and state['sourceProcessOwner']==state['expectedProcessOwner']and state['state']=='applying','READER_PHASE_OWNER'
    else:assert state['leaseToken']==state['expectedLeaseToken']==frame['leaseToken']and state['active']is True and state['state']=='running','NAZK_PHASE_LEASE_OWNER'
   elif '.W10.'in id:assert a['phaseState']['cycleID']==frame['cycleID']and a['phaseState']['sourceProcessOwner']==a['phaseState']['expectedProcessOwner'],'APPLY_TRIGGER_CYCLE_BINDING'
   else:assert a['phaseState']['leaseToken']is None and a['phaseState']['active']is False,'MANUAL_NAZK_TRIGGER_WITH_NO_PREVIOUS_WORKER'
   assert r['HTTP']in(200,201,202)and r['readback_ns']>=r['response_ns']>=a['at_ns'],'WRITER_COMMITTED_READBACK'
  count=len(rs);counts[id]={'n_planned':count,'n_dispatched':count,'n_success':count,'n_conflict_expected':0,'n_error':0,'n_unknown':0};used.extend(row['requests'])
  if '.W01.'in id:assert count>= (3 if phase=='apply'else 1),'NOTE_MINIMUM_DISTINCT_WRITES'
  elif '.W04.'in id:assert count==2 and len({r['path']for r in rs})==2,'BULK_TWO_DISTINCT_ROWS'
  else:assert count==1,'FINITE_WRITER_MULTIPLICITY'
  samples=[(r['readback_ns']-r['dispatch_ns'])/1e9 for r in rs];latencies[id]=percentiles(samples);target=3 if '.W03.'in id else 2
  latencies[id].update(informationalP95TargetSeconds=target,informationalP95Outcome=('INSUFFICIENT_SAMPLES'if len(samples)<20 else'PASS'if latencies[id]['p95']<=target else'FAIL'),completionCrossedPhase=[r['readback_ns']>frame['end_ns']for r in rs])
  limit=10 if '.W03.'in id else 30 if any(x in id for x in('.W07.','.W08.'))else 5
  if not any(x in id for x in('.W09.','.W10.','.W11.')):assert max(samples)<=limit,('BLOCKING_LATENCY',id,samples)
  if '.W04.'in id:assert (rs[-1]['readback_ns']-rs[0]['dispatch_ns'])/1e9<=12,'BULK_TOTAL_LATENCY'
  if '.W01.'in id:
   times=[frame['start_ns'],*[r['readback_ns']for r in rs if r['readback_ns']<=frame['end_ns']],frame['end_ns']];assert max(b-a for a,b in zip(times,times[1:]))<=5e9,'CONTINUOUS_NOTE_NO_SUCCESS_GAP'
 assert len(set(used))==len(used),'HTTP_REQUEST_REUSED_BETWEEN_WRITER_IDS'
 unaccounted=[r for r in requests if r['method']in('PATCH','POST')and r['path']!='/api/login'and r['requestID']not in used]
 assert len(unaccounted)==1 and unaccounted[0]['path'].endswith('/manager-tax-id'),'UNPLANNED_PRODUCT_MUTATION'
 prerequisite=load(safe(root,'W07-approved-prerequisite.json'));assert prerequisite['ownerApproved']is True and prerequisite['request']['requestID']==unaccounted[0]['requestID']and prerequisite['request']['HTTP']==200,'APPROVED_PREREQUISITE_BINDING'
 return {'counts':counts,'latencies':latencies,'approvedPrerequisiteMutations':1,'unaccountedMutations':0}
def verify_http(root,binding,requests):
 meta=load(safe(root,'writer-http-ledger.json'));p=safe(root,meta['ledger']);assert meta['binding']==binding and meta['closed']is True and meta['bytes']==p.stat().st_size and meta['sha256']==sha(p),'HTTP_LEDGER_INTEGRITY'
 events=[json.loads(line)for line in p.read_text(encoding='utf8').splitlines()];assert events and len(events)==meta['events']and [r['seq']for r in events]==list(range(1,len(events)+1)),'HTTP_LEDGER_SEQUENCE'
 assert all(type(e['seq'])is int for e in events),'HTTP_INTEGER_SEQUENCE_REQUIRED'
 assert events[-1]['event']=='collector-finish'and events[-1]['record']['binding']==binding and sum(r['event']=='collector-finish'for r in events)==1,'HTTP_LEDGER_TERMINAL'
 for kind in('dispatch','response','readback'):
  rows=[e['record']for e in events if e['event']==kind];expected=[r for r in requests if kind!='readback'or'readback_ns'in r]
  assert Counter(r['requestID']for r in rows)==Counter(r['requestID']for r in expected),('HTTP_LEDGER_EXACT_EVENTS',kind)
  by={r['requestID']:r for r in rows}
  for r in expected:
   actual=by[r['requestID']];assert all(actual[k]==r[k]for k in('path','method','role','dispatch_ns','phase')),'HTTP_LEDGER_REQUEST_BINDING'
   if kind=='response':assert all(actual.get(k)==r.get(k)for k in('HTTP','response_ns','admission','error')),'HTTP_LEDGER_RESPONSE_BINDING'
   if kind=='readback':assert actual['readback_ns']==r['readback_ns'],'HTTP_LEDGER_READBACK_BINDING'
 return {'status':'PASS','requests':len(requests),'events':len(events)}
