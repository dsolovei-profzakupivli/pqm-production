"""Fixture-only lifecycle receipts, produced after real dispatch/worker cleanup."""
from collections import OrderedDict
from contextlib import contextmanager
import contextvars
import json
import threading
import time
import uuid
from unittest.mock import patch


class Completions:
    def __init__(self, output, identity, capacity=2048):
        self.output, self.identity, self.capacity = output, identity, capacity
        self.lock = threading.RLock()
        self.records = OrderedDict()
        self.current = contextvars.ContextVar('completion_request', default=None)
        self.leases = {}
        self.active_requests = 0
        self.active_workers = 0
        self.sequence = 0
        (output/'request-completions.jsonl').write_text('', encoding='utf-8')

    def _emit(self, kind, record):
        self.sequence += 1
        value = dict(kind=kind, identity_id=self.identity, sequence=self.sequence,
                     at_ns=time.monotonic_ns(), completion=dict(record))
        with (self.output/'request-completions.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(value)+'\n')

    def receipt(self, rid):
        with self.lock:
            return dict(self.records[rid]) if rid in self.records else None

    def activity(self):
        with self.lock:
            return dict(requests=self.active_requests, workers=self.active_workers)

    @contextmanager
    def request(self, handler):
        rid = handler.headers.get('X-PQM-Test-Request')
        if not rid:
            yield
            return
        with self.lock:
            if rid in self.records:
                raise ValueError('reused fixture request ID')
            while len(self.records) >= self.capacity:
                old = next((k for k,v in self.records.items() if v['request_end_ns'] is not None
                            and (not v['worker_expected'] or v['worker_end_ns'] is not None)), None)
                if old is None:raise ValueError('completion capacity exhausted by active requests')
                del self.records[old]
            record = dict(identity_id=self.identity, request_id=rid, path=handler.path.split('?')[0],
                          operation_key=handler.headers.get('Idempotency-Key'),
                          request_started_ns=time.monotonic_ns(), request_end_ns=None,
                          lease_id=None, lease_acquired_ns=None, lease_released_ns=None,
                          worker_expected=False, worker_started_ns=None, worker_end_ns=None)
            self.records[rid] = record
            self.active_requests += 1
        token = self.current.set(rid)
        try:yield
        finally:
            with self.lock:
                record['request_end_ns'] = time.monotonic_ns()
                self.active_requests -= 1
                self._emit('server_request_complete', record)
            self.current.reset(token)

    def worker(self, target):
        rid = self.current.get()
        with self.lock:self.records[rid]['worker_expected'] = True
        def run(*args, **kwargs):
            with self.lock:
                record = self.records[rid]
                record['worker_started_ns'] = time.monotonic_ns()
                self.active_workers += 1
            try:return target(*args, **kwargs)
            finally:
                with self.lock:
                    record['worker_end_ns'] = time.monotonic_ns()
                    self.active_workers -= 1
                    self._emit('worker_complete', record)
        return run

    @contextmanager
    def observe_leases(self, gate, lease_class):
        acquire, release = gate.acquire, lease_class.release
        def acquired(*args, **kwargs):
            lease = acquire(*args, **kwargs)
            rid = self.current.get()
            if rid:
                with self.lock:
                    r = self.records[rid]
                    r['lease_id'] = uuid.uuid4().hex
                    r['lease_acquired_ns'] = time.monotonic_ns()
                    self.leases[id(lease)] = rid
            return lease
        def released(lease):
            was = lease.released
            result = release(lease)
            if not was and lease.released:
                with self.lock:
                    rid = self.leases.pop(id(lease), None)
                    if rid:self.records[rid]['lease_released_ns'] = time.monotonic_ns()
            return result
        with patch.object(gate, 'acquire', acquired), patch.object(lease_class, 'release', released):
            yield
