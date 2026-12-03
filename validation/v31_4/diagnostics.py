"""Versioned, opt-in V31.4 observation primitives for future resource runs.

Uses the actual immutable cache roots; never reads obsolete WAL-cache dicts.
No writes to the business DB, forced GC, cache clearing or allocator trimming.
Linux cgroup acceptance still requires its separately approved external sampler.
"""
from collections import Counter
from collections.abc import Mapping
from contextlib import contextmanager
import hashlib,json,sys,time,gc
from types import MappingProxyType
from unittest.mock import patch
import edr_registry_cache as registry
import edr_classification_cache as classification


def key_id(key):return hashlib.sha256(json.dumps(key,sort_keys=True,default=str).encode()).hexdigest() if key else None


def retained(limit=250000):
 with registry.CACHE.condition:
  ready=registry.CACHE.ready;metrics=dict(registry.CACHE.metrics);flight=registry.CACHE.flight
 with classification._condition:scopes=list(classification._ready.values())
 roots=([ready.rows,ready.dk] if ready else [])+[value[1] for value in scopes]
 seen=set();pending=list(roots);size=0;types=Counter();started=time.monotonic_ns()
 while pending and len(seen)<limit:
  obj=pending.pop();ident=id(obj)
  if ident in seen:continue
  seen.add(ident);size+=sys.getsizeof(obj);types[type(obj).__name__]+=1
  if isinstance(obj,MappingProxyType):pending.extend(gc.get_referents(obj))
  elif isinstance(obj,Mapping):pending.extend(obj.keys());pending.extend(obj.values())
  elif isinstance(obj,(list,tuple,set,frozenset)):pending.extend(obj)
 return dict(ready_generations=int(ready is not None),rows=len(ready.rows) if ready else 0,
  classification_scopes=len(scopes),flight=flight is not None,key_id=key_id(ready.key) if ready else None,
  metrics=metrics,roots=dict(bytes=size,objects=len(seen),types=dict(types),truncated=bool(pending),coverage='reachable Python cache containers/scalars; excludes native buffers, allocator overhead and active request-local generations'),
  observer_ns=time.monotonic_ns()-started)


@contextmanager
def observe(emit,request_id=lambda:None):
 """Per-call actual build attribution. Waiters are not misreported as builders."""
 original=registry.CACHE.get;errors=Counter()
 def safe(kind,**data):
  started=time.monotonic_ns()
  try:emit(dict(kind=kind,at_ns=started,request_id=request_id(),**data))
  except Exception:errors['observer_errors']+=1
  finally:errors['observer_ns']+=time.monotonic_ns()-started
 def get(path,setup,loader,**kw):
  builds=0
  with registry.CACHE.condition:before=registry.CACHE.ready
  safe('registry_call_begin',prior_key=key_id(before.key) if before else None)
  def load(c,state,deadline):
   nonlocal builds
   builds+=1;safe('registry_build_begin',attempt=builds,key_id=key_id(state.key))
   try:return loader(c,state,deadline)
   finally:safe('registry_build_end',attempt=builds,key_id=key_id(state.key))
  try:
   result=original(path,setup,load,**kw)
   safe('registry_call_end',success=True,actual_builds=builds,key_id=key_id(result.key),outcome='built' if builds else 'hit' if result is before else 'joined')
   return result
  except BaseException as e:
   safe('registry_call_end',success=False,actual_builds=builds,error=type(e).__name__,outcome='error');raise
 with patch.object(registry.CACHE,'get',get):yield errors
