"""Bounded execution-only SQLite API observations. No SQL values, waits or retries."""
from pathlib import Path
from collections import Counter
from contextlib import contextmanager
import functools,hashlib,itertools,json,os,queue,re,sqlite3,sys,threading,time,urllib.parse

def error_fields(error):
 return {'error_type':type(error).__name__,'sqlite_errorcode':getattr(error,'sqlite_errorcode',None),'sqlite_errorname':getattr(error,'sqlite_errorname',None)}

def sql_shape(sql):
 # Only a digest of literal-free shape is retained, never SQL or bound values.
 value=re.sub(r'/\*.*?\*/|--[^\n]*',' ',str(sql),flags=re.S)
 value=re.sub(r"[xX]?'(?:''|[^'])*'",'?',value)
 value=re.sub(r'"(?:""|[^"])*"','?',value)
 value=re.sub(r'\b\d+(?:\.\d+)?\b','?',value)
 value=' '.join(value.upper().split())
 verb=value.split(' ',1)[0]if value else'EMPTY'
 verb=verb if verb in('SELECT','INSERT','UPDATE','DELETE','REPLACE','BEGIN','COMMIT','END','ROLLBACK','SAVEPOINT','RELEASE','PRAGMA','CREATE','ALTER','DROP','WITH')else'OTHER'
 tag='sql.other'
 if 'INDEPENDENT_PROBE'in value:tag='independent.write'
 elif 'FOREIGN_KEY_CHECK'in value:tag='registry.fk_check'
 elif 'WAL_CHECKPOINT'in value:tag='checkpoint.explicit_existing'
 elif 'NAZK_REGISTRY'in value:
  tag={'SELECT':'registry.hash_read','DELETE':'registry.delete','INSERT':'registry.bulk_insert','REPLACE':'registry.bulk_insert'}.get(verb,'registry.other')
 elif any(t in value for t in('SCHEDULER_JOB_','REFERENCE_SYNC_STATE')):tag='status.lease.fencing'
 elif 'SUPPLIER_NOTE'in value:tag='http.note'
 elif any(t in value for t in('AUTH_USERS','AUTH_SESSIONS')):tag='http.auth'
 elif any(t in value for t in('SUPPLIER_GOOGLE_RECEIPTS','GOOGLE_READER_')):tag='reader.state'
 mutating=verb in('INSERT','UPDATE','DELETE','REPLACE','BEGIN','COMMIT','END','ROLLBACK','SAVEPOINT','RELEASE','CREATE','ALTER','DROP')or(verb=='WITH'and any(t in value for t in(' INSERT ',' UPDATE ',' DELETE ')))
 settings=verb=='PRAGMA'and any(k in value for k in('JOURNAL_MODE','BUSY_TIMEOUT','WAL_AUTOCHECKPOINT'))
 selected=mutating or settings or tag!='sql.other'
 return {'fingerprint':hashlib.sha256(value.encode()).hexdigest()[:24],'verb':verb,'tag':tag,'mutating':mutating,'selected':selected,'settings':settings,'begin_immediate':value.startswith('BEGIN IMMEDIATE')}

class Observer:
 def __init__(self,out,*,max_events=1200000,max_bytes=256*1024**2,queue_items=32768,sample_seconds=.5):
  self.out=Path(out);self.out.mkdir(parents=True,exist_ok=False)
  self.events=self.out/'sqlite-events.jsonl';self.environment_file=self.out/'environment.jsonl';self.summary=self.out/'observer.json'
  self.q=queue.Queue(maxsize=queue_items);self.max_events=max_events;self.max_bytes=max_bytes;self.sample_seconds=sample_seconds
  self.seq=itertools.count(1);self.connections=itertools.count(1);self.calls=itertools.count(1);self.operations=itertools.count(1)
  self.emitted=0;self.dropped=0;self.late=0;self.faults=[];self.written=0;self.bytes=0;self.durable_records=0;self.closed=False;self.stopped=threading.Event();self.local=threading.local()
  self.counts=Counter();self.factory_cache={};self.cursor_cache={};self.shape_cache={};self.connection_refs={};self.restores=[];self.native_connect=sqlite3.connect;self.phase='setup';self.internal_reads=0;self.participants={};self.writer_cpu_ns=0;self.sampler_cpu_ns=0
  a=time.monotonic_ns();wall=time.time_ns();b=time.monotonic_ns();self.anchor={'mono_before_ns':a,'utc_ns':wall,'mono_after_ns':b,'uncertainty_ns':b-a}
  self.environment_max_bytes=32*1024**2;self.environment_bytes=0;self.environment_rows=0
  self.writer=threading.Thread(target=self._writer,name='sqlite-diagnostic-output',daemon=True);self.writer.start()
  self.emit('anchor',anchor=self.anchor)
  self.sampler=threading.Thread(target=self._sampler,name='sqlite-diagnostic-environment',daemon=True);self.sampler.start()
 def emit(self,event,**values):
  if self.closed:self.late+=1;return
  n=next(self.seq);self.emitted+=1
  row={'seq':n,'event':event,'mono_ns':time.monotonic_ns(),'pid':os.getpid(),'tid':threading.get_native_id(),'thread_ident':threading.get_ident(),'phase':self.phase,**values}
  if n>self.max_events:self.dropped+=1;return
  try:self.q.put_nowait(row)
  except queue.Full:self.dropped+=1
 def _writer(self):
  cpu_start=time.thread_time_ns()
  try:
   with self.events.open('x',encoding='utf8',newline='\n')as f:
    last=time.monotonic()
    while True:
     try:row=self.q.get(timeout=.1)
     except queue.Empty:row=False
     if row is None:break
     if row is not False:
      raw=json.dumps(row,separators=(',',':'),sort_keys=True)+'\n';size=len(raw.encode('utf8'))
      if self.bytes+size<=self.max_bytes:f.write(raw);self.bytes+=size;self.written+=1
      else:self.dropped+=1
     now=time.monotonic()
     if now-last>=.5:
      f.flush();os.fsync(f.fileno());self.durable_records=self.written;last=now
    f.flush();os.fsync(f.fileno());self.durable_records=self.written
  except BaseException as e:self.faults.append({'stage':'writer',**error_fields(e)})
  finally:self.writer_cpu_ns=time.thread_time_ns()-cpu_start
 def _sampler(self):
  cpu_start=time.thread_time_ns()
  try:
   with self.environment_file.open('x',encoding='utf8',newline='\n')as f:
    while not self.stopped.is_set():
     row=self.environment();raw=json.dumps(row,separators=(',',':'))+'\n';size=len(raw.encode('utf8'))
     if self.environment_bytes+size>self.environment_max_bytes or self.environment_rows>=5000:
      self.faults.append({'stage':'environment_bound_reached'});break
     f.write(raw);self.environment_bytes+=size;self.environment_rows+=1;f.flush();os.fsync(f.fileno())
     self.stopped.wait(self.sample_seconds)
  except BaseException as e:self.faults.append({'stage':'sampler',**error_fields(e)})
  finally:self.sampler_cpu_ns=time.thread_time_ns()-cpu_start
 def environment(self):
  row={'mono_ns':time.monotonic_ns(),'utc_ns':time.time_ns(),'pid':os.getpid(),'phase':self.phase,'process_cpu_ns':time.process_time_ns(),'files':{},'wal':[]}
  paths={'process_io':Path('/proc/self/io'),'process_cgroup':Path('/proc/self/cgroup')}
  try:
   line=next(x for x in Path('/proc/self/cgroup').read_text().splitlines()if x.startswith('0::'))
   root=Path('/sys/fs/cgroup')/line[3:].lstrip('/')
   # Some containers expose their cgroup as the mount root, not the host path.
   if not(root/'cpu.stat').is_file():root=Path('/sys/fs/cgroup')
   for name in('cpu.stat','cpu.pressure','io.stat','io.pressure','memory.current','memory.peak','memory.events','memory.pressure'):paths[name]=root/name
  except(OSError,StopIteration):row['cgroup']='UNAVAILABLE'
  for name,path in paths.items():
   try:row['files'][name]=path.read_text()[:16384]
   except OSError:row['files'][name]='UNAVAILABLE'
  for dbid,path in list(self.connection_refs.items()):
   if path is None:continue
   sizes={}
   for suffix in('','-wal','-shm'):
    try:s=Path(str(path)+suffix).stat();sizes[suffix or'main']={'bytes':s.st_size,'mtime_ns':s.st_mtime_ns}
    except OSError:sizes[suffix or'main']=None
   row['wal'].append({'database':dbid,'sizes':sizes})
  return row
 @contextmanager
 def operation(self,tag):
  self.participants[threading.get_native_id()]=threading.current_thread()
  old=getattr(self.local,'scope',None);sid=next(self.operations);self.local.scope=(sid,tag);self.emit('operation_start',operation=sid,tag=tag)
  try:yield sid
  except BaseException as e:self.emit('operation_error',operation=sid,tag=tag,**error_fields(e));raise
  else:self.emit('operation_return',operation=sid,tag=tag)
  finally:self.local.scope=old
 def origin(self):
  role='probe.other';portion=None;frame=sys._getframe(2)
  for _ in range(18):
   if frame is None:break
   name=frame.f_code.co_name;file=Path(frame.f_code.co_filename).name
   if file=='resource_v4.py'and name in('write_attempt','worker'):role='independent_sql_writer';break
   if file=='scheduler_runtime.py':role='status_lease'
   if file=='reference_directories.py'and name=='refresh_nazk':role='registry_refresh';break
   if file=='nazk_v33.py'and name=='registry_rebuild':
    role='reconciliation';offset=frame.f_locals.get('offset');portion=offset//50 if type(offset)is int else None;break
   if file=='v330_gate_http_probe.py':role='officer_readback';break
   if file=='server.py'and name in('_authorize','do_PATCH','do_POST'):role='http_handler'
   if file=='google_reader_cycle.py':role='reader_apply'
   frame=frame.f_back
  if role=='probe.other':
   scope=getattr(self.local,'scope',None);tag=scope[1]if scope else''
   if tag.startswith('registry.'):role='registry_refresh'
   elif tag.startswith('reconciliation'):role='reconciliation'
   elif tag.startswith(('lease.','status.')):role='status_lease'
   elif tag=='http.request':role='http_handler'
   elif tag=='independent.write':role='independent_sql_writer'
  return role,portion
 def shape(self,sql):
  key=hash(sql)if isinstance(sql,str)else None
  if key in self.shape_cache:return self.shape_cache[key]
  item=sql_shape(sql)
  if len(self.shape_cache)>=512:self.shape_cache.clear()
  self.shape_cache[key]=item;return item
 def attach(self,con,database,cid,role,portion,requested):
  con._diag_observer=self;con._diag_id=cid;con._diag_role,con._diag_portion=role,portion;con._diag_stage=None;con._diag_closed=False;con._diag_context=False
  raw=str(database);memory=raw==':memory:'or(raw.startswith('file:')and urllib.parse.parse_qs(urllib.parse.urlsplit(raw).query).get('mode')==['memory'])
  spelling=urllib.parse.unquote(urllib.parse.urlsplit(raw).path)if raw.startswith('file:')else raw
  if os.name=='nt'and re.match(r'^/[A-Za-z]:',spelling):spelling=spelling[1:]
  path=None if memory or not raw else Path(spelling).resolve()
  db=('memory-'+str(cid))if memory else('temporary-'+str(cid))if path is None else hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:16]
  if path is not None:self.connection_refs[db]=path
  self.emit('connection',connection=con._diag_id,python_identity=id(con),database=db,role=con._diag_role,portion=con._diag_portion,factory=con.__class__.__mro__[2].__name__,requested=requested)
  if getattr(con,'_diag_pre_attach_calls',0):self.faults.append({'stage':'factory_init_api_not_observed'})
  con.set_trace_callback(getattr(con,'_diag_original_callback',None))
  self.settings(con)
 def settings(self,con):
  values={}
  for key in('journal_mode','busy_timeout','wal_autocheckpoint'):
   try:values[key]=sqlite3.Connection.execute(con,'PRAGMA '+key).fetchone()[0];self.internal_reads+=1
   except sqlite3.Error as e:values[key]={'unavailable':error_fields(e)};self.faults.append({'stage':'settings',**error_fields(e)})
  values.update(isolation_level=con.isolation_level,autocommit=getattr(con,'autocommit','UNAVAILABLE'),in_transaction=con.in_transaction)
  self.emit('settings',connection=con._diag_id,role=con._diag_role,values=values)
 def call(self,con,api,function,args,kwargs,sql=None):
  shape=self.shape(sql)if sql is not None else {'tag':api,'selected':True}
  count_key=(api,shape.get('fingerprint',''))
  if count_key not in self.counts and len(self.counts)>=4096:count_key=(api,'AGGREGATED_OVERFLOW')
  self.counts[count_key]+=1
  selected=shape['selected']or api in('executemany','executescript')
  if not selected:return function(*args,**kwargs)
  cid=con._diag_id;tag=shape['tag'];role=con._diag_role;scope=getattr(self.local,'scope',None)
  if api in('commit','context_commit')and role=='registry_refresh':tag='registry.commit'
  elif api in('commit','context_commit')and role=='reconciliation':tag='reconciliation.commit'
  if con._diag_stage and(tag!='registry.hash_read'or api in('commit','rollback','close')):
   self.emit('stage_end',connection=cid,tag=con._diag_stage,reason='next_observed_api_boundary');con._diag_stage=None
  if role=='registry_refresh'and tag=='registry.hash_read'and con._diag_stage is None:con._diag_stage='registry.hash_between_select_and_next_api';self.emit('stage_start',connection=cid,tag=con._diag_stage)
  number=next(self.calls);base={'call':number,'connection':cid,'role':role,'portion':con._diag_portion,'api':api,'tag':tag,'operation':scope[0]if scope else None,'scope':scope[1]if scope else None,'shape':{k:v for k,v in shape.items()if k not in('selected','settings')}}
  try:base['in_transaction_before']=con.in_transaction
  except sqlite3.Error:base['in_transaction_before']=None
  if api.endswith('executemany'):base['batch_count']=len(args[1])if len(args)>1 and type(args[1])in(list,tuple)else None
  if role=='independent_sql_writer':
   frame=sys._getframe(1)
   for _ in range(12):
    if frame is None:break
    if frame.f_code.co_name=='write_attempt'and Path(frame.f_code.co_filename).name=='resource_v4.py':
     base['writer_attempt']=frame.f_locals.get('number');base['writer_phase_token']=frame.f_locals.get('token');break
    frame=frame.f_back
  try:changes=con.total_changes
  except sqlite3.Error:changes=None
  self.emit('api_start',**base);entered=time.monotonic_ns()
  try:result=function(*args,**kwargs)
  except BaseException as e:self.emit('api_error',**base,api_enter_ns=entered,api_return_ns=time.monotonic_ns(),**error_fields(e));raise
  else:
   returned=time.monotonic_ns()
   try:transaction=con.in_transaction
   except sqlite3.Error:transaction=None
   try:changed=con.total_changes-changes if changes is not None else None
   except sqlite3.Error:changed=None
   self.emit('api_return',**base,api_enter_ns=entered,api_return_ns=returned,in_transaction=transaction,total_changes_delta=changed)
   if shape.get('settings')and transaction is False:self.settings(con)
   return result
 def observed_factory(self,base):
  if base not in self.factory_cache:self.factory_cache[base]=type('Observed_'+base.__name__,(ConnectionMixin,base),{})
  return self.factory_cache[base]
 def install(self):
  native=self.native_connect;observer=self
  def connect(*args,**kwargs):
   observer.participants[threading.get_native_id()]=threading.current_thread()
   base=args[5]if len(args)>5 else kwargs.get('factory',sqlite3.Connection)
   if not isinstance(base,type)or not issubclass(base,sqlite3.Connection):
    observer.faults.append({'stage':'unsupported_factory'});return native(*args,**kwargs)
   factory=observer.observed_factory(base);a=list(args);kw=dict(kwargs)
   if len(a)>5:a[5]=factory
   else:kw['factory']=factory
   cid=next(observer.connections);role,portion=observer.origin();timeout=args[1]if len(args)>1 else kwargs.get('timeout',5.)
   requested={'timeout':timeout if type(timeout)in(int,float)else None,'timeoutExplicit':len(args)>1 or'timeout'in kwargs,'factory':base.__name__}
   observer.emit('connect_start',connection=cid,role=role,portion=portion,requested=requested);started=time.monotonic_ns()
   try:con=native(*a,**kw)
   except BaseException as error:observer.emit('connect_error',connection=cid,api_enter_ns=started,api_return_ns=time.monotonic_ns(),**error_fields(error));raise
   observer.emit('connect_return',connection=cid,api_enter_ns=started,api_return_ns=time.monotonic_ns())
   observer.attach(con,args[0]if args else kw['database'],cid,role,portion,requested);return con
  sqlite3.connect=connect;self.installed_connect=connect
 def wrap(self,obj,name,tag):
  original=getattr(obj,name);observer=self
  @functools.wraps(original)
  def wrapped(*args,**kwargs):
   with observer.operation(tag):return original(*args,**kwargs)
  setattr(obj,name,wrapped);self.restores.append((obj,name,original))
 def attach_product(self,server):
  import reference_directories as refs,nazk_v33 as v,scheduler_runtime as sr
  for obj,name,tag in[(refs,'refresh_nazk','registry.refresh'),(refs,'_state_with_lease','status.lease'),(refs,'_state','status.write'),(v,'registry_rebuild','reconciliation'),(sr,'claim','lease.claim'),(sr,'renew','lease.renew'),(sr,'finish','lease.finish'),(sr,'release','lease.release'),(sr,'require_current_lease','lease.fence')]:self.wrap(obj,name,tag)
  self.wrap(server.Handler,'handle_one_request','http.request')
  import urllib.request
  original=urllib.request.urlopen;observer=self
  @functools.wraps(original)
  def urlopen(request,*args,**kwargs):
   url=getattr(request,'full_url',request);parsed=urllib.parse.urlsplit(str(url))
   if parsed.hostname not in('127.0.0.1','localhost','::1'):return original(request,*args,**kwargs)
   path=parsed.path;tag='officer.note'if path.endswith('/note')else'http.auth'if path=='/api/login'else'http.control'
   operation=next(observer.operations);attempt=None;frame=sys._getframe(1)
   for _ in range(8):
    if frame is None:break
    if Path(frame.f_code.co_filename).name=='v330_gate_http_probe.py'and frame.f_code.co_name=='writer':attempt=frame.f_locals.get('i');break
    frame=frame.f_back
   observer.emit('http_client_start',operation=operation,tag=tag,officer_attempt=attempt)
   try:response=original(request,*args,**kwargs)
   except BaseException as error:observer.emit('http_client_error',operation=operation,tag=tag,**error_fields(error));raise
   observer.emit('http_client_headers_return',operation=operation,tag=tag,status=getattr(response,'status',None),officer_attempt=attempt);return response
  urllib.request.urlopen=urlopen;self.restores.append((urllib.request,'urlopen',original))
 def close(self):
  if self.closed:return
  for obj,name,value in reversed(self.restores):setattr(obj,name,value)
  sqlite3.connect=self.native_connect
  self.stopped.set();self.sampler.join(5)
  alive=[tid for tid,t in list(self.participants.items())if t is not threading.current_thread()and t.is_alive()]
  if alive:self.faults.append({'stage':'observed_thread_still_alive_at_close','tids':alive})
  self.emit('observer_end');self.closed=True;self.emitted=next(self.seq)-1
  # Only final cleanup waits for I/O; no writer waits for diagnostic durability.
  if self.writer.is_alive():
   try:self.q.put(None,timeout=1)
   except queue.Full:self.faults.append({'stage':'observer_close_queue_full'})
  self.writer.join(15)
  if self.writer.is_alive()or self.sampler.is_alive():self.faults.append({'stage':'observer_thread_not_joined'})
  report={'schema':1,'status':'PASS'if not self.dropped and not self.faults and self.written==self.emitted else'INCOMPLETE','emitted':self.emitted,'written':self.written,'dropped':self.dropped,'late':self.late,'faults':self.faults,'durableRecords':self.durable_records,'eventBytes':self.bytes,'maxEvents':self.max_events,'maxBytes':self.max_bytes,'queueCapacity':self.q.maxsize,'writerThreadCpuNs':self.writer_cpu_ns,'samplerThreadCpuNs':self.sampler_cpu_ns,'environmentBytes':self.environment_bytes,'environmentMaxBytes':self.environment_max_bytes,'environmentRows':self.environment_rows,'anchor':self.anchor,'observerReadPragmas':self.internal_reads,'statementCounts':[{'api':k[0],'fingerprint':k[1],'count':v}for k,v in self.counts.items()],'noForcedCheckpoint':True,'producerWaitForDurability':False,'lockOwnership':'SQLite public API bounds only; no VFS lock owner proof','contextCommitTiming':'Context API can include factory close; context_transition_before_close is an additional bound, not exact fsync duration','readQueries':'Unselected reads counted/fingerprinted, not individually logged; no values or expanded trace SQL collected','durabilityWindowSeconds':.5}
  self.summary.write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
  return report

class ConnectionMixin:
 def _unattached(self):
  self._diag_pre_attach_calls=getattr(self,'_diag_pre_attach_calls',0)+1
 def set_trace_callback(self,callback):
  if not hasattr(self,'_diag_observer'):self._diag_original_callback=callback;return super().set_trace_callback(callback)
  observer=self._diag_observer
  def observed(sql):
   words=sql.split(None,1);word=words[0].upper()if words else''
   if word in('BEGIN','COMMIT','ROLLBACK','END'):
    observer.emit('trace_transition_callback',connection=self._diag_id,transition=word,not_lock_acquisition_or_commit_return=True)
   if callback is not None:callback(sql)
  return super().set_trace_callback(observed)
 def execute(self,*args,**kwargs):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().execute(*args,**kwargs)
  return self._diag_observer.call(self,'execute',super().execute,args,kwargs,args[0]if args else kwargs.get('sql',''))
 def executemany(self,*args,**kwargs):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().executemany(*args,**kwargs)
  return self._diag_observer.call(self,'executemany',super().executemany,args,kwargs,args[0]if args else kwargs.get('sql',''))
 def executescript(self,*args,**kwargs):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().executescript(*args,**kwargs)
  return self._diag_observer.call(self,'executescript',super().executescript,args,kwargs,args[0]if args else kwargs.get('sql_script',''))
 def commit(self):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().commit()
  return self._diag_observer.call(self,'commit',super().commit,(),{})
 def rollback(self):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().rollback()
  return self._diag_observer.call(self,'rollback',super().rollback,(),{})
 def close(self):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().close()
  if getattr(self,'_diag_context',False):
   try:state=self.in_transaction
   except sqlite3.Error:state=None
   self._diag_observer.emit('context_transition_before_close',connection=self._diag_id,in_transaction=state)
  result=self._diag_observer.call(self,'close',super().close,(),{});self._diag_closed=True;return result
 def __exit__(self,*exception):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().__exit__(*exception)
  self._diag_context=True
  try:return self._diag_observer.call(self,'context_rollback'if exception[0]else'context_commit',super().__exit__,exception,{})
  finally:self._diag_context=False
 def cursor(self,*args,**kwargs):
  if not hasattr(self,'_diag_observer'):self._unattached();return super().cursor(*args,**kwargs)
  base=args[0]if args else kwargs.get('factory',sqlite3.Cursor);o=self._diag_observer
  if not isinstance(base,type)or not issubclass(base,sqlite3.Cursor):o.faults.append({'stage':'unsupported_cursor_factory'});return super().cursor(*args,**kwargs)
  if base not in o.cursor_cache:o.cursor_cache[base]=type('Observed_'+base.__name__,(CursorMixin,base),{})
  if args:args=(o.cursor_cache[base],*args[1:])
  else:kwargs={**kwargs,'factory':o.cursor_cache[base]}
  return super().cursor(*args,**kwargs)

class CursorMixin:
 def execute(self,*args,**kwargs):return self.connection._diag_observer.call(self.connection,'cursor.execute',super().execute,args,kwargs,args[0]if args else kwargs.get('sql',''))
 def executemany(self,*args,**kwargs):return self.connection._diag_observer.call(self.connection,'cursor.executemany',super().executemany,args,kwargs,args[0]if args else kwargs.get('sql',''))

def verify(out,*,require_linux_environment=False):
 """Streaming completeness check, independent of workload PASS/FAIL."""
 out=Path(out);summary=json.loads((out/'observer.json').read_bytes())
 assert summary['status']=='PASS'and summary['dropped']==0 and not summary['faults'],'OBSERVER_INCOMPLETE'
 assert 0<summary['emitted']<=summary['maxEvents']and summary['written']==summary['emitted']==summary['durableRecords'],'OBSERVER_EVENT_COUNTS'
 assert(out/'sqlite-events.jsonl').stat().st_size==summary['eventBytes']<=summary['maxBytes'],'OBSERVER_BYTE_BOUND'
 seen=bytearray(summary['emitted']+1);pending={};connecting={};operations={};http={};stages={};connections=set();settings=set();roles=set();counts=Counter();tags=set();last_end=False
 with(out/'sqlite-events.jsonl').open(encoding='utf8')as f:
  for line in f:
   d=json.loads(line);n=d['seq'];assert type(n)is int and 1<=n<len(seen)and not seen[n],'OBSERVER_SEQUENCE_LOSS_OR_DUPLICATE';seen[n]=1
   counts[d['event']]+=1
   event=d['event']
   if event=='connect_start':assert d['connection']not in connecting;connecting[d['connection']]=d
   elif event in('connect_return','connect_error'):
    assert d['connection']in connecting,'MISSING_CONNECT_START';first=connecting.pop(d['connection']);assert first['mono_ns']<=d['api_enter_ns']<=d['api_return_ns']<=d['mono_ns']
   elif event=='operation_start':assert d['operation']not in operations;operations[d['operation']]=d
   elif event in('operation_return','operation_error'):assert d['operation']in operations,'MISSING_OPERATION_START';operations.pop(d['operation'])
   elif event=='http_client_start':assert d['operation']not in http;http[d['operation']]=d
   elif event in('http_client_headers_return','http_client_error'):assert d['operation']in http,'MISSING_HTTP_START';http.pop(d['operation'])
   elif event=='stage_start':assert d['connection']not in stages;stages[d['connection']]=d
   elif event=='stage_end':assert d['connection']in stages,'MISSING_STAGE_START';stages.pop(d['connection'])
   if d['event']=='connection':connections.add(d['connection']);roles.add(d['role'])
   if d['event']=='settings':settings.add(d['connection']);assert all(k in d['values']for k in('journal_mode','busy_timeout','isolation_level','autocommit'))
   if d['event']=='api_start':
    assert d['call']not in pending;pending[d['call']]=d;tags.add(d['tag'])
   elif d['event']in('api_return','api_error'):
    assert d['call']in pending,'OBSERVER_MISSING_API_START';start=pending.pop(d['call']);assert start['connection']==d['connection']and start['api']==d['api']
    assert start['mono_ns']<=d['api_enter_ns']<=d['api_return_ns']<=d['mono_ns'],'OBSERVER_CLOCK_ORDER'
   if d['event']=='observer_end':last_end=True
 assert sum(seen)==summary['emitted']and not pending and not connecting and not operations and not http and not stages and last_end,'OBSERVER_MISSING_EVENTS'
 assert connections and settings==connections,'OBSERVER_MISSING_CONNECTION_SETTINGS'
 envrows=0;available=set()
 with(out/'environment.jsonl').open(encoding='utf8')as f:
  for line in f:
   d=json.loads(line);assert type(d['mono_ns'])is int and type(d['utc_ns'])is int;envrows+=1;available.update(k for k,v in d['files'].items()if v!='UNAVAILABLE')
 assert envrows>0,'MISSING_ENVIRONMENT_OBSERVATIONS'
 assert envrows==summary['environmentRows']and(out/'environment.jsonl').stat().st_size==summary['environmentBytes']<=summary['environmentMaxBytes'],'ENVIRONMENT_BOUNDS'
 if require_linux_environment:assert {'cpu.stat','io.stat','memory.current','memory.peak','memory.events','process_io'}<=available,'MISSING_NATIVE_ENVIRONMENT_OBSERVATIONS'
 return {'status':'PASS','events':summary['emitted'],'connections':len(connections),'roles':sorted(roles),'apiTags':sorted(tags),'eventKinds':dict(counts),'environmentSamples':envrows,'apiPairsComplete':True,'nativeLockOwnershipEstablished':False,'noForcedCheckpoint':True}
