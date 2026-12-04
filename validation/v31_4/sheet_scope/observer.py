"""Bounded test-only observations; no GC, tracing heap or strong bundle refs."""
import ctypes,gc,os,platform,sys,threading,time,weakref
class Info(ctypes.Structure):
    _fields_=[(k,ctypes.c_size_t) for k in ('arena','ordblks','smblks','hblks','hblkhd','usmblks','fsmblks','uordblks','fordblks','keepcost')]
_mallinfo=None
if platform.system()=='Linux':
    try:
        _libc=ctypes.CDLL(None);_mallinfo=_libc.mallinfo2;_mallinfo.restype=Info
    except (AttributeError,OSError):pass

class Observer:
    def __init__(self,core):
        self.c=core;self.lock=threading.Lock();self.refs={};self.ns=0;self.overflow=False
        import edr_registry_cache
        self.cache=edr_registry_cache.CACHE
        original=self.cache.get
        def observed(*args,**kwargs):
            result=original(*args,**kwargs);self.track(result);return result
        self.cache.get=observed
        if self.cache.ready is not None:self.track(self.cache.ready)
    def track(self,value):
        begin=time.perf_counter_ns()
        with self.lock:
            if not any(ref() is value for ref in self.refs.values()):
                if len(self.refs)>=128:self.overflow=True
                else:self.refs[len(self.refs)]=weakref.ref(value)
            self.ns+=time.perf_counter_ns()-begin
    @staticmethod
    def allocator():
        if platform.system()!='Linux':return {'status':'BLOCKED_NON_LINUX'}
        if _mallinfo is None:return {'status':'UNAVAILABLE'}
        value=_mallinfo()
        return {'status':'MEASURED',**{k:getattr(value,k) for k,_ in Info._fields_}}
    def snapshot(self,session):
        begin=time.perf_counter_ns()
        with self.lock:
            alive=sum(ref() is not None for ref in self.refs.values())
            refs=dict(observed=len(self.refs),alive=alive,dead=len(self.refs)-alive,overflow=self.overflow)
        # Bundle references are intentionally not saved in output or on observer.
        ready=self.cache.ready
        current={'id':id(ready),'rows':len(ready.rows)} if ready is not None else None
        del ready
        result=dict(pid=os.getpid(),time_ns=time.monotonic_ns(),allocated_blocks=sys.getallocatedblocks(),
            gc_count=gc.get_count(),gc_stats=gc.get_stats(),threads=threading.active_count(),
            bundles=refs,current_bundle=current,cache_flight=self.cache.flight is not None,cache_metrics=dict(self.cache.metrics),
            retained=session.retained(),allocator=self.allocator(),slot_active=session.gate.active is not None)
        result['observer_elapsed_ns']=time.perf_counter_ns()-begin
        result['observer_cache_hook_ns']=self.ns
        result['limits']='No deep heap/native attribution; dead Bundle does not prove all descendant values freed.'
        return result
