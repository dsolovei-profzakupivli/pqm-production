"""Bounded, coherent single-flight generations for the EDR register.

No schema installation, WAL fingerprint, source writes or background workers.
"""
from dataclasses import dataclass
from types import MappingProxyType
from collections.abc import Mapping
import threading
import time
import edr_cache_contract as contract


def freeze(value):
    if isinstance(value, Mapping):return MappingProxyType({k:freeze(v) for k,v in value.items()})
    if isinstance(value,(list,tuple)):return tuple(freeze(v) for v in value)
    if isinstance(value,(set,frozenset)):return frozenset(value)
    return value


def thaw(value):
    if isinstance(value, Mapping):return {k:thaw(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [thaw(v) for v in value]
    if isinstance(value,(set,frozenset)):return sorted(value)
    return value


@dataclass(frozen=True)
class Bundle:
    key:tuple
    rows:tuple
    dk:Mapping


class SingleFlight:
    """One owner including retries; waiters never perform SQL under this lock."""
    def __init__(self):
        self.condition=threading.Condition();self.ready=None;self.flight=None
        self.generation=0;self.failed=None
        self.metrics=dict(hits=0,misses=0,builds=0,waits=0,discards=0,errors=0)

    def clear(self):
        with self.condition:
            if self.flight is not None:raise RuntimeError('Cannot clear an active generation')
            self.ready=None;self.failed=None

    def get(self,path,setup,loader,*,budget=60,attempts=3):
        deadline=time.monotonic()+budget;waited=None
        while True:
            if time.monotonic()>=deadline:raise contract.Unavailable('Перевищено час очікування реєстру ЄДР. Повторіть запит.')
            with self.condition:observed_generation,observed_ready=self.generation,self.ready
            state=contract.current(path,setup,deadline)
            with self.condition:
                if waited is not None and self.failed and self.failed[0]==waited:
                    raise contract.Unavailable(self.failed[1])
                # A reader paused after its DB observation must not rebuild a
                # generation that another owner has already published. Re-read
                # the durable key outside the lock after any flight transition.
                if self.generation!=observed_generation or self.ready is not observed_ready:
                    continue
                if self.ready is not None and self.ready.key==state.key:
                    self.metrics['hits']+=1;return self.ready
                if self.flight is not None:
                    waited=self.flight;self.metrics['waits']+=1
                    self.condition.wait(max(0,deadline-time.monotonic()));continue
                self.generation+=1;owner=self.generation;self.flight=owner
                self.metrics['misses']+=1
                break
        try:
            for _ in range(attempts):
                if time.monotonic()>=deadline:break
                try:
                    with contract.snapshot(path,setup,deadline) as (con,before):
                        with self.condition:self.metrics['builds']+=1
                        rows,dk=loader(con,before,deadline)
                        bundle=Bundle(before.key,freeze(rows),freeze(dk))
                except contract.Superseded:
                    with self.condition:self.metrics['discards']+=1
                    continue
                after=contract.current(path,setup,deadline)
                if time.monotonic()>=deadline:break
                if after.key!=bundle.key:
                    with self.condition:self.metrics['discards']+=1
                    continue
                with self.condition:
                    self.ready=bundle;self.failed=None
                return bundle
            raise contract.Superseded('Реєстр ЄДР змінюється. Повторіть запит.')
        except Exception as exc:
            with self.condition:
                self.metrics['errors']+=1;self.failed=(owner,str(exc))
            raise
        finally:
            with self.condition:
                self.flight=None;self.condition.notify_all()


DK_SQL="""SELECT supplier_code,dk_code FROM (
 SELECT rc.supplier_code,f.dk_code FROM registry_contracts rc
 JOIN frameworks f ON f.id=rc.framework_id WHERE COALESCE(f.dk_code,'')<>''
 UNION SELECT s.supplier_code,f.dk_code FROM submissions s
 JOIN frameworks f ON f.id=s.framework_id WHERE COALESCE(f.dk_code,'')<>'')"""


def load(con,state,deadline):
    import edr_monitoring_projection
    result=edr_monitoring_projection.build(con,cache_context=(state,deadline))
    # Retain only public registry rows. Source ledgers/profiles are temporary.
    rows=result['rows'];del result
    dk={}
    for row in con.execute(DK_SQL):dk.setdefault(str(row[0] or ''),set()).add(str(row[1] or ''))
    return rows,dk


CACHE=SingleFlight()


def get(path,setup=None):return CACHE.get(path,setup,load)
