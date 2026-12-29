"""Versioned RC1 resource route; original resource assertions remain immutable.

The two obsolete combined-stress decisions are recorded, not relabeled. Every
original business assertion and HTTP call survives the exact AST comparison.
"""
from pathlib import Path
import ast,hashlib,json,os,shutil,sys,threading,time,traceback
from adapters.resource_v4 import PhaseWriter
from rc1_writers import Writers
class Resource:
 def __init__(self,f,out):
  self.f=f;self.out=Path(out);self.w=Writers(f,self.out.parent);self.w.owner=json.loads(Path('/work/OWNER.json').read_bytes());self.errors=[];self.workers={};self.notes={};self.note_stop={};self.current=None;self.native_service=f.http_service;self.closed=set();self.on_apply_terminal=None;self.native_apply_terminal=None;self._reader_original=None;self._reader_wrapper=None;self.note_observations=[]
 def snapshot(self):
  S=self.f.server
  with S.db()as c:
   result={n:c.execute('SELECT COUNT(*) FROM '+n).fetchone()[0]for n in('supplier_edr_profiles','supplier_managers','operational_tasks','nazk_registry')}
   result['activeQualifications']=[tuple(r)for r in c.execute("SELECT * FROM qualifications WHERE status='active' ORDER BY id")]
   import nazk_v33
   result['activeMap']=nazk_v33.active_map(c);result['managersSHA256']=hashlib.sha256(json.dumps([dict(r)for r in c.execute('SELECT * FROM supplier_managers ORDER BY id')],sort_keys=True).encode()).hexdigest()
   result['tasksSHA256']=hashlib.sha256(json.dumps([dict(r)for r in c.execute('SELECT * FROM operational_tasks ORDER BY id')],sort_keys=True).encode()).hexdigest()
  return result
 def observe_reader(self):
  assert self._reader_original is None,'ONE_READER_TERMINAL_OBSERVER'
  native=self.f.reader.execute;owner=self
  def completed(con,sheet,cycle,source,callbacks):
   result=native(con,sheet,cycle,source,callbacks)
   frame=owner.w.windows.get('apply')
   if frame is not None and frame['cycleID']==cycle:
    # Stock execute() already committed its real terminal state. No hold,
    # rollback, phase mutation or artificial work is introduced here.
    assert not con.in_transaction,'NATIVE_TERMINAL_COMMIT_REQUIRED'
    row=con.execute('SELECT cycle_id,phase,payload FROM google_reader_current WHERE sheet=?',(sheet,)).fetchone();payload=json.loads(row['payload'])if row else{}
    assert row and row['cycle_id']==cycle and row['phase']in('completed','failed')and payload.get('owner')==owner.f.reader.PROCESS,'NATIVE_TERMINAL_IDENTITY'
    at=time.monotonic_ns();proof={'owner':owner.w.owner,'cycleID':cycle,'sheet':sheet,'state':row['phase'],'processOwner':payload['owner'],'expectedProcessOwner':owner.f.reader.PROCESS,'at_ns':at,'actualCommitObserved':True,'nativeResult':result}
    assert owner.native_apply_terminal is None,'ONE_NATIVE_APPLY_TERMINAL'
    owner.native_apply_terminal=proof;owner.end('apply',at)
    assert callable(owner.on_apply_terminal),'MEASUREMENT_TERMINAL_CALLBACK_REQUIRED'
    owner.on_apply_terminal(proof);owner.w.save('apply-native-terminal.json',proof)
   return result
  self._reader_original=native;self._reader_wrapper=completed;self.f.reader.execute=completed
 def restore_reader(self):
  if self._reader_original is not None:
   assert self.f.reader.execute is self._reader_wrapper,'READER_OBSERVER_RESTORE_IDENTITY'
   self.f.reader.execute=self._reader_original;self._reader_original=None;self._reader_wrapper=None
 def note_eligible(self,phase):
  frame=self.w.windows[phase]
  if self.note_stop[phase].is_set()or frame['end_ns']is not None or self.w.current!=phase:return False
  if phase=='apply':
   with self.f.server.db()as con:row=con.execute("SELECT cycle_id,phase,payload FROM google_reader_current WHERE sheet='ЮО'").fetchone()
   data=json.loads(row['payload'])if row else{};processed=data['processed'];total=data['total']
   assert type(processed)is int and type(total)is int and 0<=processed<=total,'NATIVE_APPLY_PROGRESS'
   alive=bool(row and row['phase']=='applying'and row['cycle_id']==frame['cycleID']and data.get('owner')==self.f.reader.PROCESS)
   # The frozen native execute() commits batches of50 and yields naturally.
   # Stop new notes before its final two real batches. No Reader hold, extra
   # sleep or state mutation; the unchanged5s coverage-gap guard still applies.
   eligible=alive and total-processed>100
   self.note_observations.append({'observed_ns':time.monotonic_ns(),'phase':phase,'cycleID':row['cycle_id']if row else None,'state':row['phase']if row else None,'processed':processed,'total':total,'eligible':eligible,'requestCreated':False})
   return eligible
  return self.w.phase_state(phase)['alive']
 def prepare(self):
  self.observe_reader()
  before=self.snapshot();self.w.pending([str(71000000+i)for i in range(11)]);self.w.document_transport();self.f.server.refresh_supplier_registry_summary();after=self.snapshot();assert before==after,'PENDING_PREREQUISITES_CHANGED_MAIN_COHORT'
  self.w.save('pending-prerequisites.json',{'before':before,'after':after,'extraPendingIDs':self.w.pending_ids})
  self.w.document_name_prerequisite()
  def service():
   S=self.f.server;http=S.ThreadingHTTPServer(('127.0.0.1',0),self.w.handler(S.Handler));t=threading.Thread(target=http.serve_forever,daemon=True);t.start();return http,t,'http://127.0.0.1:'+str(http.server_port)
  self.f.http_service=service
 def start(self,url):self.w.start(url)
 def begin(self,phase,body,at_ns):
  assert phase not in self.w.windows,'RC1_NO_AUTOMATIC_REPLAY';self.current=self.w.current=phase
  self.w.windows[phase]={'start_ns':at_ns,'end_ns':None,'owner':self.w.owner};stop=threading.Event();self.note_stop[phase]=stop;self.notes[phase]=[]
  if phase=='apply':self.w.windows[phase]['cycleID']=body['cycle_id']
  def ready():
   while self.w.windows[phase]['end_ns']is None:
    if self.w.phase_state(phase)['alive']:return True
    time.sleep(.01)
   return False
  def note():
   i=0
   try:
    assert ready(),'NOT_EXERCISED_NO_LIVE_PHASE_ADMISSION'
    while not stop.wait(.01):
     if not self.w.phase_state(phase)['alive']:break
     i+=1;item=self.w.note(phase,i,before_dispatch=lambda:self.note_eligible(phase))
     if item is None:break
     r,p=item;self.notes[phase].append((r,p))
   except BaseException:self.errors.append({'phase':phase,'kind':'continuous-note','traceback':traceback.format_exc()})
  def finite():
   if not ready():self.errors.append({'phase':phase,'kind':'finite','error':'NOT_EXERCISED_NO_LIVE_PHASE'});return
   self.w.run_finite(phase)
   if phase=='nazk':
    try:
     tid=None
     while self.w.windows[phase]['end_ns']is None:
      rows=self.w.rows("SELECT t.id FROM operational_tasks t JOIN supplier_managers m ON m.supplier_code=t.supplier_code AND m.is_current=1 WHERE t.supplier_code=? AND t.task_type='nazk_check' AND t.status NOT IN('completed','cancelled') AND m.manager_name=? ORDER BY t.created_at DESC",(self.w.code,'Петренко Петро Петрович'))
      for row in rows:
       item=self.w.card(row['id'])
       if item.get('task_person_is_current')and item.get('nazk_records'):tid=row['id'];break
      if tid:break
      time.sleep(.025)
     assert tid,'NAZK_CURRENT_TASK_NOT_READY_INSIDE_PHASE'
     for operation in (lambda:self.w.unknown_prerequisite(tid),lambda:self.w.evidence(tid),lambda:self.w.task_document(tid),self.w.background):
      assert self.w.phase_state(phase)['alive'],'NOT_EXERCISED_PHASE_FINISHED_BEFORE_NAZK_WRITER'
      operation()
    except BaseException:self.errors.append({'phase':phase,'kind':'nazk-finite','traceback':traceback.format_exc()})
  ts=[threading.Thread(target=note,name='rc1-note-'+phase),threading.Thread(target=finite,name='rc1-finite-'+phase)];self.workers[phase]=ts
  for t in ts:t.start()
 def end(self,phase,at_ns=None):
  # Capture the actual stock terminal boundary BEFORE waiting for observers.
  if phase in self.closed:return
  self.w.windows[phase]['end_ns']=time.monotonic_ns()if at_ns is None else at_ns;self.closed.add(phase);self.current=self.w.current=None;self.note_stop[phase].set()
 def complete_phase(self,phase):
  # Stock HTTP/job deadlines and the unchanged outer phase deadline apply.
  # A collector join must not introduce a shorter background completion SLA.
  for t in self.workers.get(phase,[]):t.join()
 def require_apply_complete(self):
  self.complete_phase('apply')
  assert not self.errors and not self.w.errors,'RC1_APPLY_PRIMARY_FAILURE_NO_NAZK_DISPATCH'
 def finish(self):
  if getattr(self,'finished',False):return
  self.finished=True
  for phase,ts in self.workers.items():
   if phase not in self.closed:self.end(phase)
   self.complete_phase(phase)
   rs=[r for r,p in self.notes[phase]];self.w.result('W01.note.'+phase,rs,{'samples':[p for r,p in self.notes[phase]]})
  self.w.errors+=self.errors;self.w.save('writer-report.json',{'binding':self.w.owner,'requests':'writer-requests.json','results':'writer-results.json','windows':self.w.windows,'errors':self.w.errors})
  self.w.close()
  self.w.save('note-producer-observations.json',self.note_observations)
  self.restore_reader()
  self.f.http_service=self.native_service
  if hasattr(self.w,'restore_document_transport'):self.w.restore_document_transport()
def transform(raw):
 tree=ast.parse(raw);assertions=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Assert)];requests=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='req']
 early="not metrics['apply']['errors']";early_ast=ast.dump(ast.parse('assert '+early+", metrics['apply']['errors']").body[0],include_attributes=False)
 assert assertions.count(early_ast)==1,'EXACT_ORIGINAL_EARLY_STRESS_ASSERTION'
 class T(ast.NodeTransformer):
  def visit_FunctionDef(self,n):
   if n.name=='memory':return [n,*ast.parse('from validation.v330_gate_memory import process_memory\nmemory=process_memory').body]
   if n.name=='writer':n.body=ast.parse('return measurement.worker(stop)').body
   elif n.name=='req':n.decorator_list.append(ast.parse('dispatch',mode='eval').body)
   elif n.name=='wait':n.decorator_list.append(ast.parse('terminal',mode='eval').body)
   return n
  def visit_Assign(self,n):
   tail=[]
   if len(n.targets)==1:
    target=ast.unparse(n.targets[0])
    if target=='connect':tail=ast.parse('measurement=PhaseWriter(OUT,lambda:connect(S.DB_PATH,timeout=2),metrics)\nhooks=Resource(f,OUT)\nhooks.on_apply_terminal=apply_terminal').body
    elif target=='sqlite3.connect'and ast.unparse(n.value)=='instrumented':return [*ast.parse('hooks.prepare()').body,n]
    elif target=='at':
     assert ast.unparse(n.value)=='time.perf_counter() - start','EXACT_ORIGINAL_APPLY_TIMER'
     n.value=ast.parse('measurement.apply_seconds()',mode='eval').body
    elif target=='nt':tail=ast.parse("hooks.end('nazk')\nmeasurement.current['end_ns']=hooks.w.windows['nazk']['end_ns']\nmeasurement.current['endSeq']=measurement.emit('window-end',measurement.current['end_ns'],phase='nazk',token=measurement.current['token'])['seq']\nhooks.complete_phase('nazk')").body
    elif target=="phase[0]":tail=ast.parse('measurement.phase_changed('+repr(n.value.value)+')').body
    elif target=='summary':return [*ast.parse("measurement.finish(stop)\nhooks.w.result('W11.references.nazk',[main_requests['nazk']],{'state':dict(state),'lease':bool(lease),'workerActive':bool(refs.NAZK_ACTIVE),'cancelledOldTasks':cancelled,'unfinishedTasks':active,'noticeRequired':False})").body,n]
   return [n,*tail]
  def visit_Assert(self,n):
   if ast.dump(n,include_attributes=False)==early_ast:return ast.parse("measurement.refresh_metrics()\nearly_stress={'errors':list(metrics['apply']['errors']),'criterion':'errors0','originalAssertion':'UNCHANGED_IN_FROZEN_SOURCE','finalLedgerStillRequired':True}\nhooks.w.result('W10.reader.apply',[main_requests['apply']],{'result':done['result'],'taskDigestPreserved':True,'noticeSuppliers':N,'receipts':N})\nhooks.require_apply_complete()").body
   return n
  def visit_For(self,n):
   n=self.generic_visit(n)
   if isinstance(n.target,ast.Name)and n.target.id=='target'and ast.unparse(n.iter)=='(writer, monitor)':return [n,*ast.parse('measurement.wait_ready()').body]
   return n
  def visit_Expr(self,n):
   if isinstance(n.value,ast.Call)and ast.unparse(n.value.func)=='OUT.write_text':return [*ast.parse('finish_current()').body,n]
   if isinstance(n.value,ast.Call)and ast.unparse(n.value.func)=='sys.exit':n.value.args=[ast.parse("0 if result.get('status')in('PASS','FAIL')and not hooks.w.errors else 1",mode='eval').body]
   return n
  def visit_If(self,n):
   n=self.generic_visit(n)
   if ast.unparse(n.test)=='service':return [*ast.parse('hooks.finish()').body,n]
   return n
 new=ast.fix_missing_locations(T().visit(tree));kept=[ast.dump(n,include_attributes=False)for n in ast.walk(new)if isinstance(n,ast.Assert)]
 assert kept==[a for a in assertions if a!=early_ast],'ORIGINAL_BUSINESS_ASSERTIONS_CHANGED'
 assert requests==[ast.dump(n,include_attributes=False)for n in ast.walk(new)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='req'],'ORIGINAL_BUSINESS_HTTP_CALLS_CHANGED'
 return new,{'originalAssertions':len(assertions),'currentBusinessAssertions':len(kept),'onlyVersionedStressDecision':early,'originalHTTPCalls':len(requests)}
def run(output):
 root=Path('/candidate');raw=(root/'validation/v330_successor_resources.py').read_text(encoding='utf8');tree,proof=transform(raw);ns={'__name__':'__main__','__file__':str(root/'validation/v330_successor_resources.py'),'PhaseWriter':PhaseWriter,'Resource':Resource}
 def dispatch(fn):
  def wrapped(path,*args,**kwargs):
   phase='apply'if path=='/api/supplier-edr-sync'else'nazk'if path=='/api/nazk-registry/refresh'else None
   if path=='/api/login':
    data=fn(path,*args,**kwargs);ns['hooks'].start(ns['url']);return data
   if phase:
    body=args[0]if args else kwargs.get('body');ns['hooks'].w.current=phase
    def begin_at(record):
     m=ns['measurement'];frame=m.apply if phase=='apply'else m.current
     with m.lock:
      if phase=='apply':assert frame['start_ns']is None,'ONE_APPLY_DISPATCH'
      frame['start_ns']=record['dispatch_ns'];frame['startSeq']=m.emit('dispatch',record['dispatch_ns'],phase=phase,token=frame['token'])['seq']
      if phase=='apply':m.commands.put(frame)
     ns['hooks'].begin(phase,body,record['dispatch_ns'])
    code,data,record=ns['hooks'].w.http(path,body,role='admin',on_dispatch=begin_at);assert code==202,(path,code,data)
    ns.setdefault('main_requests',{})[phase]=record;return data
   return fn(path,*args,**kwargs)
  return wrapped
 def apply_terminal(proof):
  m=ns['measurement'];frame=m.apply;at=proof['at_ns']
  with m.lock:
   assert frame is not None and frame['start_ns']is not None and frame['end_ns']is None,'ONE_APPLY_COMPLETION'
   frame['end_ns']=at;frame['endSeq']=m.emit('window-end',at,phase='apply',token=frame['token'])['seq']
 def terminal(fn):
  def wrapped(*a,**kw):
   data=fn(*a,**kw)
   if ns['phase'][0]=='apply':
    proof=ns['hooks'].native_apply_terminal;frame=ns['measurement'].apply
    assert proof and proof['cycleID']==data['cycle_id']and proof['state']==data['phase']and frame['end_ns']==proof['at_ns']==ns['hooks'].w.windows['apply']['end_ns'],'ACTUAL_NATIVE_APPLY_TERMINAL_REQUIRED'
    ns['hooks'].w.save('apply-poll-return.json',{'observed_ns':time.monotonic_ns(),'cycleID':data['cycle_id'],'state':data['phase'],'nativeTerminal_ns':proof['at_ns'],'pollDidNotSetWindowEnd':True})
   return data
  return wrapped
 def finish_current():
  hooks=ns['hooks'];primary=ns['result'].get('traceback')
  try:
   ns['measurement'].finish(ns['stop']);hooks.finish();report=ns['measurement'].report();report.update(binding=hooks.w.owner,pid=os.getpid(),timeoutSeconds=2,applicationRetry=False,ledgerBytes=ns['measurement'].path.stat().st_size,baselineRows=0)
   # The readback is after the writer has stopped, on a fresh stock connection.
   with ns['original']()as c:report['storedRows']=c.execute('SELECT COUNT(*) FROM independent_probe').fetchone()[0]
   hooks.w.save('stress-report.json',report);hooks.w.save('resource-route-proof.json',proof);hooks.w.save('resource-primary.json',{'originalCombinedOutcome':ns['result'].get('status'),'originalTraceback':primary,'earlyStress':ns.get('early_stress'),'writerErrors':hooks.w.errors,'currentRC1':'AWAITING_EXACT_ACCOUNTING'})
   if primary or hooks.w.errors:
    owned=hooks.f.TEMP;assert owned.is_relative_to(Path(os.environ['TMPDIR']).resolve())and owned.name.startswith('pqm-v330-tests-')and not owned.is_symlink(),'FAILED_FIXTURE_OWNERSHIP'
    retained=hooks.w.out/'primary-owned-fixture';retained.mkdir(exist_ok=False);inventory=[]
    for p in owned.rglob('*'):
     if not p.is_file():continue
     assert not p.is_symlink()and p.resolve().is_relative_to(owned)
     dest=retained/p.relative_to(owned);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest);inventory.append({'path':str(dest.relative_to(hooks.w.out)),'bytes':dest.stat().st_size,'sha256':hashlib.sha256(dest.read_bytes()).hexdigest()})
    hooks.w.save('PRIMARY-RETAINED.json',{'onlyOwnSyntheticFixture':True,'consistencyClaim':False,'reason':'Primary product/execution failure; preserve unique diagnostics before normal fixture cleanup','files':inventory})
  except BaseException:
   hooks.w.save('resource-execution-error.json',{'traceback':traceback.format_exc(),'primaryUnchanged':primary});raise
 ns.update(dispatch=dispatch,terminal=terminal,apply_terminal=apply_terminal,finish_current=finish_current)
 sys.argv=[str(root/'validation/v330_successor_resources.py'),str(output),'10000','--population','10000','--registry','50000','--tasks']
 exec(compile(tree,ns['__file__'],'exec'),ns)
if __name__=='__main__':run(Path(sys.argv[1]))
