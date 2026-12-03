"""Opt-in fixture telemetry. No GC/trim/cache clearing or production imports at startup."""
from collections import Counter
from contextlib import ExitStack, contextmanager
import ctypes
import gc
import json
import os
import re
import sys
import threading
import time
import uuid
from unittest.mock import patch


def root_size(roots, limit=250000):
    """Reachable Python storage, deduplicated; explicit lower bound if truncated."""
    seen=set(); pending=list(roots); size=0; counts=Counter()
    while pending and len(seen)<limit:
        obj=pending.pop(); identity=id(obj)
        if identity in seen:continue
        seen.add(identity); size+=sys.getsizeof(obj); counts[type(obj).__name__]+=1
        if isinstance(obj,dict):pending.extend(obj.keys()); pending.extend(obj.values())
        elif isinstance(obj,(list,tuple,set,frozenset)):pending.extend(obj)
    return dict(bytes=size, objects=len(seen), types=dict(counts), truncated=bool(pending),
                coverage='reachable builtin containers/scalars; excludes native buffers/allocator overhead')


def libc_allocator():
    if not sys.platform.startswith('linux'):return {'available':False,'reason':'requires Linux glibc mallinfo2'}
    class Info(ctypes.Structure):
        _fields_=[(key,ctypes.c_size_t) for key in ('arena','ordblks','smblks','hblks','hblkhd',
                                                 'usmblks','fsmblks','uordblks','fordblks','keepcost')]
    try:
        fn=ctypes.CDLL(None).mallinfo2;fn.restype=Info;fn.argtypes=[];value=fn()
        return {'available':True,**{key:getattr(value,key) for key,_ in Info._fields_},
                'coverage':'libc heap only; pymalloc pools are not classified as live Python objects'}
    except (AttributeError,OSError) as exc:return {'available':False,'reason':str(exc)}


class Diagnostics:
    def __init__(self, output, identity, memory, server, review, gate, lifecycle, census=False):
        self.output,self.identity,self.memory=output,identity,memory
        self.server,self.review,self.gate,self.lifecycle=server,review,gate,lifecycle
        self.census=census;self.lock=threading.RLock();self.local=threading.local()
        self.counts=Counter();self.active=Counter();self.maximum=Counter();self.seq=0
        (output/'diagnostics.jsonl').write_text('',encoding='utf-8')

    def event(self, kind, **values):
        start=time.monotonic_ns()
        with self.lock:
            self.seq+=1
            item=dict(identity_id=self.identity,kind=kind,at_ns=start,sequence=self.seq,request_id=self.lifecycle.current.get(),thread=threading.get_ident(),**values)
            with (self.output/'diagnostics.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(item)+'\n')
            self.counts['observer_log_ns']+=time.monotonic_ns()-start
        return item

    def _activity(self):
        if hasattr(self.lifecycle,'lock'):
            with self.lifecycle.lock:
                return self.lifecycle.activity(),time.monotonic_ns()
        return self.lifecycle.activity(),time.monotonic_ns()

    def checkpoint(self, label, quiet=False, *, cycle_id=None, operation_request_ids=None, background_enabled=None):
        started=time.monotonic_ns();before=self.memory();before['measurement_id']=uuid.uuid4().hex;activity,activity_at=self._activity()
        if quiet and (activity['requests'] or activity['workers']):raise ValueError('quiet checkpoint has active requests')
        store=self.review.SNAPSHOTS
        with store._lock:
            snapshots=dict(count=len(store._items),bytes=sum(len(x[3]) for x in store._items.values()),
                           entries=[dict(token=k,bytes=len(v[3]),expires=v[0],kind=v[2]) for k,v in store._items.items()])
        with self.gate.lock:
            receipts=dict(count=len(self.gate.records),bytes=sum(len(x.get('response',b'')) for x in self.gate.records.values()),
                          states=dict(Counter(x['state'] for x in self.gate.records.values())))
        roots=[self.server.EDR_MONITORING_CACHE['rows'],self.server.SUPPLIER_EDR_SYNC_STATE.get('last_supplier_results',[])]
        detail=dict(activity=activity,snapshots=snapshots,replay=receipts,cache_rows=len(roots[0]),
                    last_apply_cards=len(roots[1]),gc_stats=gc.get_stats(),gc_count=gc.get_count(),
                    allocated_blocks=sys.getallocatedblocks(),libc=libc_allocator(),counts=dict(self.counts),
                    active_builds=dict(self.active),max_builds=dict(self.maximum))
        if quiet and self.census:
            # Diagnostic only: temporary census itself allocates. Compare before/after.
            detail['roots']=root_size(roots)
            objects=gc.get_objects();summary=Counter();containers=Counter();shallow=0
            for obj in objects:
                name=str(type(obj).__module__)+'.'+str(type(obj).__qualname__);summary[name]+=1
                if type(obj) in (list,dict,tuple,set) and len(obj)>=1000:
                    containers[name]+=1;shallow+=sys.getsizeof(obj)
            del objects
            detail['tracked_census']=dict(types=dict(summary),large_containers=dict(containers),
                large_container_shallow_bytes=shallow,coverage='GC-tracked only; excludes untracked strings/bytes/dicts')
            if sys.platform.startswith('linux') and hasattr(sys,'_debugmallocstats'):
                path=self.output/('pymalloc-'+label+'.txt')
                with path.open('wb') as f:
                    saved=os.dup(2)
                    try:os.dup2(f.fileno(),2);sys._debugmallocstats()
                    finally:os.dup2(saved,2);os.close(saved)
                detail['pymalloc_report']=path.name
                raw=path.read_text(encoding='utf-8')
                detail['pymalloc_counters']={m[0].strip():int(m[1].replace(',','')) for m in re.findall(r'^([^=]+)=\s*([0-9,]+)\s*$',raw,re.M)}
        detail['gc_stats_after']=gc.get_stats();detail['allocated_blocks_after']=sys.getallocatedblocks()
        detail['libc_after']=libc_allocator()
        after=self.memory();after['measurement_id']=uuid.uuid4().hex;activity_after,activity_after_at=self._activity()
        if quiet and any(activity_after.values()):raise ValueError('quiet checkpoint ended with active requests')
        return self.event('checkpoint',label=label,quiet=quiet,before=before,after=after,checkpoint_id=uuid.uuid4().hex,
                          cycle_id=cycle_id,operation_request_ids=operation_request_ids,background_enabled=background_enabled,
                          checkpoint_started_ns=started,activity_at_ns=activity_at,activity_after=activity_after,activity_after_at_ns=activity_after_at,
                          observer_duration_ns=time.monotonic_ns()-started,**detail)

    @contextmanager
    def instrument(self):
        import edr_monitoring_projection as projection
        original_build=projection.build;original_rows=self.server._edr_monitoring_rows
        original_revision=self.server._edr_monitoring_revision;original_db=self.server.db
        original_lock=self.server.EDR_MONITORING_CACHE_LOCK
        def revision():
            try:result=original_revision()
            except BaseException:
                ctx=getattr(self.local,'cache',None)
                if ctx is not None:ctx['revision_error']=True
                raise
            ctx=getattr(self.local,'cache',None)
            if ctx is not None:ctx['revisions'].append(result)
            return result
        owner=self
        class ObservedLock:
            def __enter__(self):
                start=time.monotonic_ns();original_lock.acquire()
                ctx=getattr(owner.local,'cache',None)
                if ctx is not None:
                    ctx['wait_ns']=time.monotonic_ns()-start
                    ctx['cached_revision']=owner.server.EDR_MONITORING_CACHE['fingerprint']
                    ctx['cached_rows_id']=id(owner.server.EDR_MONITORING_CACHE['rows']);ctx['locked']=True
                    ctx['cache_match']=bool(ctx['revisions'] and ctx['cached_revision'] is not None and ctx['cached_revision']==ctx['revisions'][0])
                return self
            def __exit__(self,*args):
                ctx=getattr(owner.local,'cache',None)
                if ctx is not None:ctx['published_rows_id']=id(owner.server.EDR_MONITORING_CACHE['rows'])
                original_lock.release()
        def build(*args,**kwargs):
            kind='sync' if kwargs.get('sync_only') else 'registry'
            start=time.monotonic_ns()
            with self.lock:
                self.counts[kind+'_builds']+=1;self.active[kind]+=1;self.active['total']+=1
                self.maximum['total']=max(self.maximum['total'],self.active['total'])
                self.maximum[kind]=max(self.maximum[kind],self.active[kind])
            ctx=getattr(self.local,'cache',None)
            if ctx is not None:ctx['builds']+=1
            self.event('projection_begin',projection=kind)
            try:
                result=original_build(*args,**kwargs)
                self.event('projection_result',projection=kind,rows=len(result['rows']),
                           profiles=len(result['profiles']),ledger_codes=len(result['ledger']))
                if ctx is not None:ctx['build_success']+=1
                return result
            except BaseException:
                if ctx is not None:ctx['build_error']=True
                raise
            finally:
                with self.lock:self.active[kind]-=1;self.active['total']-=1
                self.event('projection_end',projection=kind,duration_ns=time.monotonic_ns()-start)
        def rows():
            ctx=dict(builds=0,build_success=0,revisions=[],wait_ns=0,cached_revision=None,
                     locked=False,cache_match=False,revision_error=False,build_error=False,
                     cache_before_call_id=id(self.server.EDR_MONITORING_CACHE['rows']))
            self.local.cache=ctx;success=False;result=None;error=None
            try:
                result=original_rows();success=True
                return result
            except BaseException as exc:
                error=type(exc).__name__
                raise
            finally:
                self.local.cache=None
                try:
                    miss=ctx['locked'] and not ctx['cache_match']
                    hit=success and not ctx['builds'] and ctx['locked'] and ctx['cache_match'] and id(result)==ctx['cached_rows_id']
                    outcome=('hit' if hit else 'miss' if success and miss else
                             'revision_error' if ctx['revision_error'] else 'build_error' if ctx['build_error'] else
                             'other_success' if success else 'other_error')
                    with self.lock:
                        if hit:self.counts['cache_hit']+=1
                        if miss:self.counts['cache_miss']+=1
                        if not success:self.counts['cache_'+outcome]+=1
                    wanted=ctx['revisions'][0] if ctx['revisions'] else None;old=ctx['cached_revision']
                    reason=('revision_unavailable' if wanted is None else 'not_reached' if not ctx['locked'] else
                            'cold' if old is None else 'same_revision' if old==wanted else
                            '+'.join(k for i,k in enumerate(('db','wal')) if old[i]!=wanted[i]))
                    self.event('cache_result',result=outcome,success=success,error=error,cache_hit=hit,cache_miss=miss,
                               reason=reason,used_concurrent_publication=bool(hit and ctx['cache_before_call_id']!=ctx['cached_rows_id']),
                               returned_rows_id=id(result) if success else None,**ctx)
                except Exception:
                    # Observation failure must never replace an original product exception/result.
                    with self.lock:self.counts['cache_observer_errors']+=1
        def db():
            con=original_db();writes=set()
            def trace(statement):
                observed_start=time.monotonic_ns()
                try:
                    found=re.match(r'\s*(?:INSERT(?: OR \w+)? INTO|UPDATE|DELETE FROM|REPLACE INTO)\s+["`\[]?(\w+)',statement,re.I)
                    if found:
                        writes.add(found[1]);self.event('db_write_attempt',table=found[1])
                    elif statement.strip().upper() in {'COMMIT','ROLLBACK'} and writes:
                        self.event('db_transaction_statement',statement=statement.strip().upper(),tables=sorted(writes));writes.clear()
                finally:
                    with self.lock:
                        self.counts['observer_sql_trace_calls']+=1
                        self.counts['observer_sql_trace_ns']+=time.monotonic_ns()-observed_start
            con.set_trace_callback(trace)
            return con
        with ExitStack() as stack:
            for obj,name,value in [(projection,'build',build),(self.server,'_edr_monitoring_rows',rows),
                                   (self.server,'_edr_monitoring_revision',revision),
                                   (self.server,'EDR_MONITORING_CACHE_LOCK',ObservedLock()),(self.server,'db',db)]:
                stack.enter_context(patch.object(obj,name,value))
            yield self


def diagnostic_context(enabled, *args, **kwargs):
    from contextlib import nullcontext
    return Diagnostics(*args, **kwargs).instrument() if enabled else nullcontext(None)
