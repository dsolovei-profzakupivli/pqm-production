"""Two bounded classification scopes, independent from the UI registry rows."""
import threading
import time
import edr_cache_contract as contract
from edr_registry_cache import freeze,thaw

_condition=threading.Condition()
_ready={}
_flight=None
_metrics=dict(hits=0,builds=0,discards=0,waits=0)
_SCOPES=(None,('active','unsuccessful'))


def clear():
    with _condition:
        if _flight is not None:raise RuntimeError('Classification build still active')
        _ready.clear()


def get(con,state,deadline,statuses,builder,engine,*,wait=True):
    global _flight
    scope=tuple(sorted(set(statuses))) if statuses is not None else None
    if scope not in _SCOPES:return builder(con,qualification_statuses=statuses)
    key=state.class_key(scope,engine)
    while True:
        local=False
        with _condition:
            cached=_ready.get(scope)
            if cached and cached[0]==key:
                _metrics['hits']+=1;return thaw(cached[1])
            if _flight is None:
                _flight=key;break
            if not wait:
                local=True
            remaining=deadline-time.monotonic()
            if remaining<=0:raise contract.Unavailable('Classification cache wait exceeded')
            if not local:
                _metrics['waits']+=1;_condition.wait(remaining)
        if local:return builder(con,qualification_statuses=statuses)
    try:
        _metrics['builds']+=1
        result=builder(con,qualification_statuses=statuses)
        after=contract.current(state.identity[0],deadline=deadline)
        if after.class_key(scope,engine)!=key:
            _metrics['discards']+=1
            raise contract.Superseded('Classification changed during projection')
        with _condition:_ready[scope]=(key,freeze(result))
        return result
    finally:
        with _condition:_flight=None;_condition.notify_all()
