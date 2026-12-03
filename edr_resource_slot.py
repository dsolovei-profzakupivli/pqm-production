"""Single-process Sandbox coordination. No DB, Google, queues or background timers.

Completed responses are bounded, compressed retry receipts, NOT new review
snapshots. Missing receipts never re-execute an operation. Keys expire closed
and carry the process epoch, so retries after restart cannot read Google again.
"""
import functools
import hashlib
import json
import os
import re
import secrets
import threading
import time
import zlib

BUSY = 'Триває формування результатів синхронізації. Дочекайтеся завершення поточної операції'
UNAVAILABLE = ('Збережена відповідь цієї операції вже недоступна. Автоматичне повторення не виконується. '
               'Для Preview за потреби явно сформуйте новий результат та перегляньте його; '
               'Apply повторно заради експорту не запускайте.')


class Rejected(Exception):
    def __init__(self, message, code='edr_resource_busy', status=409):
        self.message, self.code, self.status = message, code, status
        super().__init__(message)


class Lease:
    def __init__(self, gate, record=None):
        self.gate, self.record = gate, record
        self.detached = False
        self.released = False

    def release(self):
        with self.gate.lock:
            if not self.released:
                if self.record is not None and self.record['state'] == 'running':
                    self.record['state'] = 'unavailable'
                self.released = True
                self.gate.active = None


class Coordinator:
    def __init__(self, clock=time.time, ttl=1800, cache_bytes=8*1024*1024, max_records=256):
        self.clock, self.ttl = clock, ttl
        self.cache_bytes, self.max_records = cache_bytes, max_records
        self.epoch = secrets.token_hex(16)
        self.pid = os.getpid()
        self.lock = threading.Lock()
        self.active = None
        self.records = {}

    def key(self):
        return f'{self.epoch}:{int(self.clock())}:{secrets.token_hex(16)}'

    def acquire(self, owner=None, key=None, operation=None, payload=None):
        if os.getpid() != self.pid:
            raise Rejected('Модель серверних процесів змінилася; локальний слот не можна використовувати '
                           'після fork. Операцію заблоковано.', 'edr_process_model', 503)
        with self.lock:
            now = self.clock()
            record = None
            if owner is not None:
                match = re.fullmatch(r'([0-9a-f]{32}):(\d{10}):([0-9a-f]{32})', str(key or ''))
                if not match or match[1] != self.epoch:
                    raise Rejected('Ключ операції відсутній або належить попередньому запуску сервера. '
                                   'Оновіть стан сторінки; новий Preview запускається лише вручну.', 'edr_operation_key')
                stamp = int(match[2])
                if stamp < now-self.ttl or stamp > now+60:
                    raise Rejected(UNAVAILABLE, 'edr_operation_expired')
                self.records = {k:v for k,v in self.records.items() if v['expires'] > now}
                identity = key
                digest = hashlib.sha256(json.dumps([operation, payload], sort_keys=True,
                                       ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
                record = self.records.get(identity)
                if record and record['owner'] != owner:
                    raise Rejected(UNAVAILABLE, 'edr_operation_owner', 404)
                if record and record['digest'] != digest:
                    raise Rejected('Ключ уже використаний для іншої операції або іншого відбору.', 'edr_operation_mismatch')
                if record and record['state'] == 'apply_started':
                    raise Rejected('Цей запит Apply уже прийнято. Перевірте фактичний результат синхронізації; '
                                   'автоматичний повтор Apply не виконується.', 'edr_apply_already_started')
                if record and record['state'] != 'running' and not record.get('response'):
                    raise Rejected(UNAVAILABLE, 'edr_operation_unavailable')
            # Nonblocking: no queued waiters and no unrelated application lock.
            if self.active is not None:
                raise Rejected(BUSY)
            if owner is not None and record is None:
                if len(self.records) >= self.max_records:
                    raise Rejected('Забагато операцій за останні 30 хвилин. Повторіть пізніше.', 'edr_operation_capacity')
                record = {'owner':owner, 'digest':digest, 'expires':stamp+self.ttl+60, 'state':'running'}
                self.records[identity] = record
            lease = Lease(self, record)
            self.active = lease
            return lease

    def save(self, lease, raw, status, headers, snapshot=None):
        return self.save_chunks(lease, (memoryview(raw)[i:i+65536]
                                for i in range(0, len(raw), 65536)), status, headers, snapshot)

    def save_chunks(self, lease, chunks, status, headers, snapshot=None):
        """Count exact response bytes and cache at most the existing quota.

        If compressed data exceeds the quota, continue counting only. The caller
        may encode the SAME result again for the first send; never rerun work.
        """
        record = lease.record
        compressor = zlib.compressobj(level=1)
        parts, size, raw_size = [], 0, 0
        available = record is not None and record['state'] == 'running'
        for chunk in chunks:
            raw_size += len(chunk)
            if available:
                part = compressor.compress(chunk); size += len(part)
                if size > self.cache_bytes:
                    available = False; parts.clear(); compressor = None
                elif part:
                    parts.append(part)
        if available:
            part = compressor.flush(); size += len(part); parts.append(part)
            available = size <= self.cache_bytes
        if not available:
            if record is not None and record['state'] == 'running':
                record['state'] = 'unavailable'
            return raw_size, None
        compressed = b''.join(parts)
        with self.lock:
            for old in self.records.values():
                if sum(len(r.get('response', b'')) for r in self.records.values()) + size <= self.cache_bytes:
                    break
                old.pop('response', None)
            record.update(state='completed', response=compressed, status=status,
                          headers=headers, snapshot=snapshot, raw_size=raw_size)
        return raw_size, compressed


GATE = Coordinator()


def coordinated_worker(function):
    @functools.wraps(function)
    def run(*args, resource_lease=None, **kwargs):
        if not function.__globals__.get('SANDBOX_MODE', False):
            return function(*args, **kwargs)
        # Direct synthetic/internal callers also coordinate; HTTP transfers its
        # already-held lease without a gap before the actual worker starts.
        lease = resource_lease or GATE.acquire()
        try:
            return function(*args, **kwargs)
        finally:
            lease.release()
    return run
