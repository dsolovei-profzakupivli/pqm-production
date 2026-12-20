"""Pinned resource probe with phase-triggered real SQL writes and a durable ledger.

Readiness is outside Apply; dispatch/completion record the actual client window.
Neither the product nor its HTTP dispatcher waits for a successful writer sample.
"""
from pathlib import Path
import ast,functools,hashlib,json,os,queue,sqlite3,sys,threading,time


class Journal:
    def __init__(self,path):
        self.path=Path(path);self.items=queue.Queue();self.error=None;self.closed=False
        self.file=self.path.open('x',encoding='utf-8',newline='\n')
        self.thread=threading.Thread(target=self.run,name='v330-write-ledger',daemon=True);self.thread.start()
    def run(self):
        while True:
            item=self.items.get()
            try:
                if item is None:return
                row,ack=item
                if self.error is None:
                    try:self.file.write(json.dumps(row,sort_keys=True)+'\n');self.file.flush();os.fsync(self.file.fileno())
                    except BaseException as exc:self.error=repr(exc)
                if ack is not None:ack.set()
            finally:self.items.task_done()
    def put(self,row,ack=None):
        assert not self.closed,'WRITE_LEDGER_CLOSED';self.items.put((row,ack))
    def close(self):
        if not self.closed:
            self.items.put(None);self.thread.join(10)
            assert not self.thread.is_alive(),'WRITE_LEDGER_FLUSH_TIMEOUT'
            self.file.close();self.closed=True
        assert self.error is None,'WRITE_LEDGER_IO:'+str(self.error)


class PhaseWriter:
    SQL='INSERT INTO independent_probe VALUES(?)'
    APPLY_PATH='/api/supplier-edr-sync'
    def __init__(self,output,connect,metrics,*,clock=time.monotonic_ns,wall_clock=time.time):
        self.path=Path(output).with_suffix('.writer.jsonl');self.connect=connect;self.metrics=metrics
        self.clock=clock;self.wall_clock=wall_clock;self.lock=threading.RLock();self.events=[];self.frames=[];self.records=[]
        self.sequence=0;self.generation=0;self.attempt=0;self.current=None;self.apply=None
        self.ready=threading.Event();self.commands=queue.Queue();self.worker_thread=None;self.stop=None;self.worker_error=None;self.done=False
        self.journal=Journal(self.path);self.phase_changed('setup')
    def emit(self,event,at=None,**fields):
        with self.lock:
            self.sequence+=1;row={'seq':self.sequence,'event':event,'monotonic_ns':self.clock()if at is None else at,'pid':os.getpid(),**fields}
            self.events.append(row);self.journal.put(row);return row
    def phase_changed(self,name):
        now=self.clock()
        with self.lock:
            if self.current is not None and self.current['end_ns']is None and self.current['phase']!='apply':self.current['end_ns']=now
            self.generation+=1
            frame={'phase':name,'token':self.generation,'start_ns':None if name=='apply'else now,'end_ns':None}
            self.frames.append(frame);self.current=frame
            if name=='apply':self.apply=frame
            self.emit('phase',now,phase=name,token=frame['token'])
    def wait_ready(self):
        assert self.ready.wait(2),'INDEPENDENT_WRITER_NOT_READY'
        assert self.worker_error is None,'INDEPENDENT_WRITER_STARTUP:'+str(self.worker_error)
        assert self.journal.error is None,'WRITE_LEDGER_READY_IO'
    def begin_apply(self):
        # No disk/collector wait here: queueing the first real attempt is nonblocking.
        now=self.clock()
        with self.lock:
            frame=self.apply;assert frame is not None and frame['start_ns']is None,'ONE_APPLY_DISPATCH'
            frame['start_ns']=now;frame['startSeq']=self.emit('dispatch',now,phase='apply',token=frame['token'])['seq']
            self.commands.put(frame)
    def end_apply(self):
        # The timestamp is taken before any observer/collector bookkeeping.
        now=self.clock()
        with self.lock:
            frame=self.apply;assert frame is not None and frame['start_ns']is not None and frame['end_ns']is None,'ONE_APPLY_COMPLETION'
            frame['end_ns']=now;frame['endSeq']=self.emit('window-end',now,phase='apply',token=frame['token'])['seq']
    def http_dispatch(self,function):
        @functools.wraps(function)
        def wrapped(path,*args,**kwargs):
            if path==self.APPLY_PATH:self.begin_apply()
            return function(path,*args,**kwargs)
        return wrapped
    def finish_wait(self,function):
        @functools.wraps(function)
        def wrapped(*args,**kwargs):
            active=self.apply is not None and self.apply['start_ns']is not None and self.apply['end_ns']is None
            try:return function(*args,**kwargs)
            finally:
                if active:self.end_apply()
        return wrapped
    def apply_seconds(self):
        with self.lock:
            f=self.apply;assert f is not None and f['start_ns']is not None and f['end_ns']is not None,'APPLY_WINDOW_NOT_COMPLETE'
            return(f['end_ns']-f['start_ns'])/1_000_000_000
    def worker(self,stop):
        self.worker_thread=threading.current_thread();self.stop=stop;con=None
        try:
            con=self.connect();ack=threading.Event()
            row={'event':'READY','pid':os.getpid(),'thread':threading.get_ident(),'connection':id(con),'monotonic_ns':self.clock()}
            # Durable READY acknowledgement is before measured Apply.
            with self.lock:
                self.sequence+=1;row['seq']=self.sequence;self.events.append(row);self.journal.put(row,ack)
            assert ack.wait(2)and self.journal.error is None,'WRITE_LEDGER_READY_NOT_DURABLE'
            self.ready.set()
            while not stop.is_set():
                try:frame=self.commands.get(timeout=.025);trigger='phase-start'
                except queue.Empty:
                    with self.lock:frame=self.current
                    trigger='background-25ms'
                if stop.is_set():break
                self.write_attempt(con,frame,trigger)
        except BaseException as exc:
            self.worker_error=repr(exc);self.ready.set()
            self.emit('worker-error',error=repr(exc))
        finally:
            if con is not None:con.close()
    def write_attempt(self,con,frame,trigger):
        with self.lock:
            self.attempt+=1;number=self.attempt;phase,token=frame['phase'],frame['token']
        began=self.clock();record={'attempt':number,'phase':phase,'token':token,'trigger':trigger,'start_ns':began,'execute_ns':None,'end_ns':None,'status':'STARTED','error':None}
        record['startSeq']=self.emit('attempt-start',began,attempt=number,phase=phase,token=token,trigger=trigger)['seq']
        try:
            con.execute(self.SQL,(self.wall_clock(),));record['execute_ns']=self.clock()
            self.emit('execute',record['execute_ns'],attempt=number,phase=phase,token=token,sql=self.SQL)
            con.commit();record.update(end_ns=self.clock(),status='COMMIT')
            record['endSeq']=self.emit('commit',record['end_ns'],attempt=number,phase=phase,token=token)['seq']
        except sqlite3.OperationalError as exc:
            record.update(end_ns=self.clock(),status='ERROR',error=str(exc));con.rollback()
            record['endSeq']=self.emit('error',record['end_ns'],attempt=number,phase=phase,token=token,error=str(exc))['seq']
        finally:
            with self.lock:self.records.append(record)
    @staticmethod
    def attribution(frame,record):
        lo,hi=frame['start_ns'],frame['end_ns'];a,b=record['start_ns'],record['end_ns']
        if lo is None:return'early'
        if b is None:return'incomplete'
        if frame['phase']=='apply'and hi is None:return'incomplete'
        if all(k in frame for k in('startSeq','endSeq'))and all(k in record for k in('startSeq','endSeq')):
            if record['endSeq']<frame['startSeq']:return'early'
            if record['startSeq']>frame['endSeq']:return'late'
            if record['startSeq']<frame['startSeq']or record['endSeq']>frame['endSeq']:return'overlap'
        if b<lo:return'early'
        if hi is not None and a>hi:return'late'
        if a<lo or(hi is not None and b>hi):return'overlap'
        return'inside'
    def refresh_metrics(self):
        with self.lock:
            for v in self.metrics.values():v['writes'][:]=[];v['errors'][:]=[]
            frames={f['token']:f for f in self.frames}
            for r in self.records:
                f=frames[r['token']];where=self.attribution(f,r);r['attribution']=where
                if r['status']=='COMMIT'and where=='inside':self.metrics[r['phase']]['writes'].append((r['end_ns']-r['start_ns'])/1_000_000_000)
                if r['status']=='ERROR'and where in('inside','overlap'):self.metrics[r['phase']]['errors'].append(r['error'])
    def finish(self,stop):
        if self.done:return
        stop.set()
        if self.worker_thread is not None:self.worker_thread.join(10);assert not self.worker_thread.is_alive(),'INDEPENDENT_WRITER_STOP_TIMEOUT'
        self.refresh_metrics();self.emit('collector-finish');self.journal.close();self.done=True
        assert self.worker_error is None,'INDEPENDENT_WRITER_ERROR:'+str(self.worker_error)
    def report(self):
        with self.lock:
            return{'status':'PASS'if self.done and self.ready.is_set()and self.worker_error is None and self.journal.error is None else'FAIL','ledger':self.path.name,'ledgerSHA256':hashlib.sha256(self.path.read_bytes()).hexdigest()if self.journal.closed else None,'readiness':self.ready.is_set(),'workerError':self.worker_error,'frames':self.frames,'attempts':self.records,'applyWindow':self.apply,'applySamples':sum(r['phase']=='apply'and r['status']=='COMMIT'and r.get('attribution')=='inside'for r in self.records),'windowIncludesCollectorWait':False,'cadenceSeconds':.025,'samplePolicy':'real execute+commit with start/end inside the captured phase window','LinuxResourceAcceptance':'requires actual Linux CI; local models are not acceptance'}


def measured_source(source):
    """Change observer plumbing only; retain every original product assertion/call."""
    tree=ast.parse(source);original_asserts=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Assert)]
    original_requests=[ast.dump(n,include_attributes=False)for n in ast.walk(tree)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='req']
    class Transform(ast.NodeTransformer):
        def visit_FunctionDef(self,node):
            if node.name=='writer':
                node.body=ast.parse('return measurement.worker(stop)').body;return node
            if node.name=='req':node.decorator_list.append(ast.parse('measurement.http_dispatch',mode='eval').body)
            if node.name=='wait':node.decorator_list.append(ast.parse('measurement.finish_wait',mode='eval').body)
            return node
        def visit_Assign(self,node):
            out=[node]
            if len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                name=node.targets[0].id
                if name=='connect':out+=ast.parse('measurement=_PhaseWriter(OUT,lambda:connect(S.DB_PATH,timeout=2),metrics)').body
                elif name=='at':
                    assert ast.unparse(node.value)=='time.perf_counter() - start','EXACT_APPLY_TIMER'
                    node.value=ast.parse('measurement.apply_seconds()',mode='eval').body
                elif name=='summary':out=ast.parse('measurement.finish(stop)').body+out
            elif len(node.targets)==1 and isinstance(node.targets[0],ast.Subscript)and isinstance(node.targets[0].value,ast.Name)and node.targets[0].value.id=='phase':
                assert isinstance(node.value,ast.Constant)and isinstance(node.value.value,str)
                out+=ast.parse('measurement.phase_changed('+repr(node.value.value)+')').body
            return out
        def visit_For(self,node):
            if isinstance(node.target,ast.Name)and node.target.id=='target'and ast.unparse(node.iter)=='(writer, monitor)':return[node,*ast.parse('measurement.wait_ready()').body]
            return self.generic_visit(node)
        def visit_Assert(self,node):
            if ast.unparse(node.test)=="not metrics['apply']['errors']":return[*ast.parse('measurement.refresh_metrics()').body,node]
            return node
        def visit_Expr(self,node):
            if isinstance(node.value,ast.Call)and ast.unparse(node.value.func)=='OUT.write_text':
                return[*ast.parse("try:\n measurement.finish(stop)\nexcept Exception as observer_error:\n result['measurementError']=repr(observer_error)\n if result.get('status')=='PASS':result['status']='ERROR'\nresult['phaseWriter']=measurement.report()\n").body,node]
            return node
    changed=ast.fix_missing_locations(Transform().visit(tree))
    assert [ast.dump(n,include_attributes=False)for n in ast.walk(changed)if isinstance(n,ast.Assert)]==original_asserts,'ORIGINAL_ASSERTIONS_EXACT'
    assert [ast.dump(n,include_attributes=False)for n in ast.walk(changed)if isinstance(n,ast.Call)and isinstance(n.func,ast.Name)and n.func.id=='req']==original_requests,'ORIGINAL_PRODUCT_HTTP_CALLS_EXACT'
    return changed


def main():
    root=Path(__file__).resolve().parents[1];wrapper=root/'validation/v330_gate_resources.py'
    raw=wrapper.read_text(encoding='utf-8');marker="exec(compile(updated,str(old),'exec'),{'__name__':'__main__','__file__':str(old)})"
    assert raw.count(marker)==1,'EXACT_ACCEPTED_RESOURCE_WRAPPER'
    def execute(updated,old):
        ns={'__name__':'__main__','__file__':str(old),'_PhaseWriter':PhaseWriter}
        try:exec(compile(measured_source(updated),str(old),'exec'),ns)
        finally:
            observer=ns.get('measurement')
            if observer is not None and not observer.done:
                primary=sys.exc_info()[1]
                try:observer.finish(ns['stop'])
                except BaseException:
                    if primary is None:raise
    ns={'__name__':'approved_resource_observer','__file__':str(wrapper),'_measurement_execute':execute}
    exec(compile(raw.replace(marker,'_measurement_execute(updated,old)'),str(wrapper),'exec'),ns)


if __name__=='__main__':main()
