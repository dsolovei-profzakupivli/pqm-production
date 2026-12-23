"""NAZK-window observer core, assembled with the accepted factory/mixin hooks."""
from pathlib import Path
from collections import Counter
from contextlib import contextmanager
import functools, hashlib, itertools, json, os, queue, re, sqlite3, sys, threading, time, urllib.parse
FIELDS = {'connection': ['connection', 'python_identity', 'database', 'role', 'portion', 'requested'], 'settings': ['connection', 'values', 'sample_ns'], 'connect_start': ['connection', 'role', 'portion', 'requested'], 'connect_return': ['connection', 'api_enter_ns', 'api_return_ns'], 'connect_error': ['connection', 'api_enter_ns', 'api_return_ns', 'error_type', 'sqlite_errorcode', 'sqlite_errorname'], 'api_start': ['connection', 'call', 'api', 'tag', 'portion', 'operation', 'scope', 'fingerprint', 'verb', 'in_transaction_before', 'batch_count', 'writer_attempt', 'writer_phase_token'], 'api_return': ['connection', 'call', 'api_enter_ns', 'api_return_ns', 'in_transaction', 'total_changes_delta'], 'api_error': ['connection', 'call', 'api_enter_ns', 'api_return_ns', 'in_transaction', 'error_type', 'sqlite_errorcode', 'sqlite_errorname'], 'trace_transition_callback': ['connection', 'transition'], 'context_transition_before_close': ['connection', 'in_transaction'], 'carry_transaction': ['connection', 'begin_callback_ns', 'settings_sample_ns'], 'operation_start': ['operation', 'tag'], 'operation_return': ['operation'], 'operation_error': ['operation', 'error_type', 'sqlite_errorcode', 'sqlite_errorname'], 'http_context': ['operation', 'officer_attempt'], 'http_headers': ['operation', 'status'], 'stage_start': ['connection', 'tag'], 'stage_end': ['connection', 'tag'], 'workload_phase': ['name'], 'window_begin': [], 'observer_end': []}
KINDS = list(FIELDS)
CODES = {k: i for i, k in enumerate(KINDS)}

def sql_shape(sql):
    value = re.sub('/\\*.*?\\*/|--[^\\n]*', ' ', str(sql), flags=re.S)
    value = re.sub("[xX]?'(?:''|[^'])*'", '?', value)
    value = re.sub('"(?:""|[^"])*"', '?', value)
    value = re.sub('\\b\\d+(?:\\.\\d+)?\\b', '?', value)
    value = ' '.join(value.upper().split())
    verb = value.split(' ', 1)[0] if value else 'EMPTY'
    verb = verb if verb in ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'REPLACE', 'BEGIN', 'COMMIT', 'END', 'ROLLBACK', 'SAVEPOINT', 'RELEASE', 'PRAGMA', 'CREATE', 'ALTER', 'DROP', 'WITH') else 'OTHER'
    tag = 'sql.other'
    if 'INDEPENDENT_PROBE' in value:
        tag = 'independent.write'
    elif 'FOREIGN_KEY_CHECK' in value:
        tag = 'registry.fk_check'
    elif 'WAL_CHECKPOINT' in value:
        tag = 'checkpoint.explicit_existing'
    elif 'NAZK_REGISTRY' in value:
        tag = {'SELECT': 'registry.hash_read', 'DELETE': 'registry.delete', 'INSERT': 'registry.bulk_insert', 'REPLACE': 'registry.bulk_insert'}.get(verb, 'registry.other')
    elif any((t in value for t in ('SCHEDULER_JOB_', 'REFERENCE_SYNC_STATE'))):
        tag = 'status.lease.fencing'
    elif 'SUPPLIER_NOTE' in value:
        tag = 'http.note'
    elif any((t in value for t in ('AUTH_USERS', 'AUTH_SESSIONS'))):
        tag = 'http.auth'
    elif any((t in value for t in ('SUPPLIER_GOOGLE_RECEIPTS', 'GOOGLE_READER_'))):
        tag = 'reader.state'
    mutating = verb in ('INSERT', 'UPDATE', 'DELETE', 'REPLACE', 'BEGIN', 'COMMIT', 'END', 'ROLLBACK', 'SAVEPOINT', 'RELEASE', 'CREATE', 'ALTER', 'DROP') or (verb == 'WITH' and any((t in value for t in (' INSERT ', ' UPDATE ', ' DELETE '))))
    settings = verb == 'PRAGMA' and any((k in value for k in ('JOURNAL_MODE', 'BUSY_TIMEOUT', 'WAL_AUTOCHECKPOINT')))
    selected = mutating or settings or tag != 'sql.other'
    return {'fingerprint': hashlib.sha256(value.encode()).hexdigest()[:24], 'verb': verb, 'tag': tag, 'mutating': mutating, 'selected': selected, 'settings': settings, 'begin_immediate': value.startswith('BEGIN IMMEDIATE')}

def error_fields(error):
    return {'error_type': type(error).__name__, 'sqlite_errorcode': getattr(error, 'sqlite_errorcode', None), 'sqlite_errorname': getattr(error, 'sqlite_errorname', None)}

class Faults(list):

    def __init__(self):
        super().__init__()
        self.counts = Counter()

    def append(self, row):
        self.counts[row.get('stage', 'unknown')] += 1
        if len(self) < 64:
            super().append(row)

class Observer:

    def __init__(self, out, *, max_events=2000000, max_bytes=192 * 1024 ** 2, queue_items=131072, sample_seconds=0.5):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=False)
        self.events = self.out / 'sqlite-events.jsonl'
        self.summary = self.out / 'observer.json'
        self.environment_file = self.out / 'environment.jsonl'
        self.q = queue.Queue(maxsize=queue_items)
        self.max_events = max_events
        self.max_bytes = max_bytes
        self.sample_seconds = sample_seconds
        self.loss = Counter()
        self.excluded = Counter()
        self.highwater = 0
        self.seq = itertools.count(1)
        self.connections = itertools.count(1)
        self.calls = itertools.count(1)
        self.operations = itertools.count(1)
        self.counts = Counter()
        self.shape_cache = {}
        self.factory_cache = {}
        self.cursor_cache = {}
        self.connection_refs = {}
        self.restores = []
        self.participants = {}
        self.native_connect = sqlite3.connect
        self.phase = 'setup'
        self.active = False
        self.closed = False
        self.window_start = None
        self.emitted = 0
        self.written = 0
        self.bytes = 0
        self.durable_records = 0
        self.faults = Faults()
        self.local = threading.local()
        self.internal_reads = 0
        self.settings_samples = 0
        self.writer_cpu_ns = 0
        self.sampler_cpu_ns = 0
        self.environment_rows = 0
        self.environment_bytes = 0
        self.environment_max_bytes = 32 * 1024 ** 2
        self.stopped = threading.Event()
        self.wake = threading.Event()
        self.writer_failed = False
        a = time.monotonic_ns()
        wall = time.time_ns()
        b = time.monotonic_ns()
        self.anchor = {'mono_before_ns': a, 'utc_ns': wall, 'mono_after_ns': b, 'uncertainty_ns': b - a, 'pid': os.getpid()}
        with (self.out / 'schema.json').open('x', encoding='utf8') as f:
            json.dump({'schema': 2, 'prefix': ['seq', 'relative_monotonic_ns', 'native_tid', 'kind', 'body'], 'kinds': KINDS, 'fields': FIELDS, 'anchor': self.anchor, 'traceCallbacksAreNotNativeLockBoundaries': True}, f)
            f.flush()
            os.fsync(f.fileno())
        self.writer = threading.Thread(target=self._writer, name='nazk-window-output', daemon=True)
        self.writer.start()
        self.sampler = threading.Thread(target=self._sampler, name='nazk-window-environment', daemon=True)
        self.sampler.start()

    def emit(self, event, **v):
        if self.closed:
            self.loss['late_after_close'] += 1
            return
        if not self.active and event != 'connection':
            self.excluded[event] += 1
            return
        n = next(self.seq)
        self.emitted += 1
        if n > self.max_events:
            self.loss['event_limit'] += 1
            return
        if self.writer_failed:
            self.loss['writer_unavailable'] += 1
            return
        at = v.pop('mono_ns', None) or time.monotonic_ns()
        row = [n, at - self.anchor['mono_before_ns'], threading.get_native_id(), CODES[event], [v.get(k) for k in FIELDS[event]]]
        try:
            self.q.put_nowait(row)
            self.highwater = max(self.highwater, self.q.qsize())
        except queue.Full:
            self.loss['queue_full'] += 1

    def _writer(self):
        began = time.thread_time_ns()
        try:
            with self.events.open('x', encoding='utf8', newline='\n') as f:
                last = time.monotonic()
                while True:
                    try:
                        row = self.q.get(timeout=0.1)
                    except queue.Empty:
                        row = False
                    if row is None:
                        break
                    if row is not False:
                        raw = json.dumps(row, separators=(',', ':'), ensure_ascii=True) + '\n'
                        size = len(raw)
                        if self.bytes + size > self.max_bytes:
                            self.loss['byte_limit'] += 1
                        else:
                            f.write(raw)
                            self.bytes += size
                            self.written += 1
                    if time.monotonic() - last >= 0.5:
                        f.flush()
                        os.fsync(f.fileno())
                        self.durable_records = self.written
                        last = time.monotonic()
                f.flush()
                os.fsync(f.fileno())
                self.durable_records = self.written
        except BaseException as e:
            self.writer_failed = True
            self.loss['writer_error'] += 1
            self.faults.append({'stage': 'writer', 'undurableRecords': self.written - self.durable_records, **error_fields(e)})
        finally:
            self.writer_cpu_ns = time.thread_time_ns() - began

    def _sampler(self):
        began = time.thread_time_ns()
        try:
            with self.environment_file.open('x', encoding='utf8', newline='\n') as f:
                while not self.stopped.is_set() or (self.active and self.environment_rows == 0):
                    if self.active:
                        row = self.environment()
                        raw = json.dumps(row, separators=(',', ':')) + '\n'
                        size = len(raw.encode())
                        if self.environment_bytes + size > self.environment_max_bytes or self.environment_rows >= 5000:
                            self.loss['environment_limit'] += 1
                            break
                        f.write(raw)
                        self.environment_rows += 1
                        self.environment_bytes += size
                        f.flush()
                        os.fsync(f.fileno())
                    self.wake.wait(self.sample_seconds)
                    self.wake.clear()
        except BaseException as e:
            self.loss['environment_error'] += 1
            self.faults.append({'stage': 'environment', **error_fields(e)})
        finally:
            self.sampler_cpu_ns = time.thread_time_ns() - began

    def begin_window(self):
        assert not self.active and self.window_start is None and (not self.closed), 'ONE_NAZK_WINDOW'
        self.window_start = time.monotonic_ns()
        self.active = True
        self.emit('window_begin', mono_ns=self.window_start)
        self.wake.set()

    def phase_changed(self, name):
        self.phase = name
        if name == 'nazk':
            self.begin_window()
        if self.active:
            self.emit('workload_phase', name=name)

    def shape(self, sql):
        if sql in self.shape_cache:
            return self.shape_cache[sql]
        item = sql_shape(sql)
        if len(self.shape_cache) >= 512:
            self.shape_cache.clear()
        self.shape_cache[sql] = item
        return item

    def attach(self, con, database, cid, role, portion, requested):
        con._diag_observer = self
        con._diag_id = cid
        con._diag_role = role
        con._diag_portion = portion
        con._diag_stage = None
        con._diag_context = False
        con._diag_closed = False
        con._diag_snapshot = None
        con._diag_seen = False
        con._diag_carry = None
        raw = str(database)
        memory = raw == ':memory:' or (raw.startswith('file:') and urllib.parse.parse_qs(urllib.parse.urlsplit(raw).query).get('mode') == ['memory'])
        spelling = urllib.parse.unquote(urllib.parse.urlsplit(raw).path) if raw.startswith('file:') else raw
        if os.name == 'nt' and re.match('^/[A-Za-z]:', spelling):
            spelling = spelling[1:]
        path = None if memory or not raw else Path(spelling).resolve()
        db = 'memory-' + str(cid) if memory else hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:16]
        if path is not None:
            self.connection_refs[db] = path
        self.emit('connection', connection=cid, python_identity=id(con), database=db, role=role, portion=portion, requested=requested)
        if getattr(con, '_diag_pre_attach_calls', 0):
            self.faults.append({'stage': 'factory_init_api_not_observed'})
        con.set_trace_callback(getattr(con, '_diag_original_callback', None))

    def settings(self, con):
        if con._diag_snapshot is None:
            values = {}
            for key in ('journal_mode', 'busy_timeout', 'wal_autocheckpoint'):
                try:
                    values[key] = sqlite3.Connection.execute(con, 'PRAGMA ' + key).fetchone()[0]
                    self.internal_reads += 1
                except sqlite3.Error as error:
                    values[key] = {'unavailable': error_fields(error)}
                    self.faults.append({'stage': 'settings', **error_fields(error)})
            values.update(isolation_level=con.isolation_level, autocommit=getattr(con, 'autocommit', 'UNAVAILABLE'), in_transaction=con.in_transaction)
            con._diag_snapshot = (values, time.monotonic_ns())
            self.settings_samples += 1
        if self.active and (not con._diag_seen):
            values, at = con._diag_snapshot
            self.emit('settings', connection=con._diag_id, values=values, sample_ns=at)
            con._diag_seen = True
            if con._diag_carry is not None:
                self.emit('carry_transaction', connection=con._diag_id, begin_callback_ns=con._diag_carry, settings_sample_ns=at)

    def _scope(self):
        scope = getattr(self.local, 'scope', None)
        if scope and self.active and (not scope[3]):
            self.emit('operation_start', operation=scope[0], tag=scope[1], mono_ns=scope[2])
            scope[3] = True
        return scope

    @contextmanager
    def operation(self, tag):
        self.participants[threading.get_native_id()] = threading.current_thread()
        old = getattr(self.local, 'scope', None)
        scope = [next(self.operations), tag, time.monotonic_ns(), False]
        self.local.scope = scope
        self._scope()
        try:
            yield scope[0]
        except BaseException as e:
            self._scope()
            if scope[3]:
                self.emit('operation_error', operation=scope[0], **error_fields(e))
            raise
        else:
            self._scope()
            if scope[3]:
                self.emit('operation_return', operation=scope[0])
        finally:
            self.local.scope = old

    def call(self, con, api, function, args, kwargs, sql=None):
        text = sql.lstrip().upper() if isinstance(sql, str) else ''
        word = text.split(None, 1)[0] if text else ''
        config = word == 'PRAGMA' and '=' in text and any((k in text for k in ('JOURNAL_MODE', 'BUSY_TIMEOUT', 'WAL_AUTOCHECKPOINT')))
        selected = sql is None or word in ('INSERT', 'UPDATE', 'DELETE', 'REPLACE', 'BEGIN', 'COMMIT', 'END', 'ROLLBACK', 'SAVEPOINT', 'RELEASE', 'CREATE', 'ALTER', 'DROP', 'WITH') or config or api.endswith('executescript') or (self.active and con._diag_role == 'registry_refresh' and (word == 'SELECT') and ('NAZK_REGISTRY' in text)) or (self.active and 'FOREIGN_KEY_CHECK' in text)
        if not selected:
            self.excluded['ordinary_read_api'] += 1
            return function(*args, **kwargs)
        if not config:
            self.settings(con)
        started = time.monotonic_ns()
        captured = self.active
        shape = self.shape(sql) if sql is not None else {'tag': api, 'verb': 'API'}
        tag = shape['tag']
        scope = self._scope()
        if api in ('commit', 'context_commit') and con._diag_role in ('registry_refresh', 'reconciliation'):
            tag = ('registry' if con._diag_role == 'registry_refresh' else 'reconciliation') + '.commit'
        base = {'connection': con._diag_id, 'call': next(self.calls), 'api': api, 'tag': tag, 'portion': con._diag_portion, 'operation': scope[0] if scope else None, 'scope': scope[1] if scope else None, 'fingerprint': shape.get('fingerprint'), 'verb': shape.get('verb'), 'in_transaction_before': None, 'batch_count': len(args[1]) if api.endswith('executemany') and len(args) > 1 and (type(args[1]) in (list, tuple)) else None}
        try:
            base['in_transaction_before'] = con.in_transaction
            changes = con.total_changes
        except sqlite3.Error:
            changes = None
        if con._diag_role == 'independent_sql_writer':
            frame = sys._getframe(1)
            for _ in range(12):
                if frame is None:
                    break
                if frame.f_code.co_name == 'write_attempt' and Path(frame.f_code.co_filename).name == 'resource_v4.py':
                    base['writer_attempt'] = frame.f_locals.get('number')
                    base['writer_phase_token'] = frame.f_locals.get('token')
                    break
                frame = frame.f_back
        if captured:
            if con._diag_stage and tag != 'registry.hash_read':
                self.emit('stage_end', connection=con._diag_id, tag=con._diag_stage)
                con._diag_stage = None
            if con._diag_role == 'registry_refresh' and tag == 'registry.hash_read' and (con._diag_stage is None):
                con._diag_stage = 'registry.hash_comparison_between_apis'
                self.emit('stage_start', connection=con._diag_id, tag=con._diag_stage)
            self.emit('api_start', **base, mono_ns=started)
        entered = time.monotonic_ns()
        try:
            result = function(*args, **kwargs)
        except BaseException as e:
            end = time.monotonic_ns()
            if self.active and (not captured):
                self._scope()
                self.settings(con)
                self.emit('api_start', **base, mono_ns=started)
                captured = True
            try:
                tx = con.in_transaction
            except sqlite3.Error:
                tx = None
            if captured:
                self.emit('api_error', connection=con._diag_id, call=base['call'], api_enter_ns=entered, api_return_ns=end, in_transaction=tx, **error_fields(e))
            raise
        else:
            end = time.monotonic_ns()
            if self.active and (not captured):
                self._scope()
                self.settings(con)
                self.emit('api_start', **base, mono_ns=started)
                captured = True
            try:
                tx = con.in_transaction
                delta = con.total_changes - changes if changes is not None else None
            except sqlite3.Error:
                tx = None
                delta = None
            if captured:
                self.emit('api_return', connection=con._diag_id, call=base['call'], api_enter_ns=entered, api_return_ns=end, in_transaction=tx, total_changes_delta=delta)
            if tx is False:
                con._diag_carry = None
            if config:
                con._diag_snapshot = None
                con._diag_seen = False
            return result

    def install(self):
        native = self.native_connect
        observer = self

        def connect(*args, **kwargs):
            observer.participants[threading.get_native_id()] = threading.current_thread()
            base = args[5] if len(args) > 5 else kwargs.get('factory', sqlite3.Connection)
            if not isinstance(base, type) or not issubclass(base, sqlite3.Connection):
                observer.faults.append({'stage': 'unsupported_factory'})
                return native(*args, **kwargs)
            factory = observer.observed_factory(base)
            a = list(args)
            kw = dict(kwargs)
            if len(a) > 5:
                a[5] = factory
            else:
                kw['factory'] = factory
            cid = next(observer.connections)
            role, portion = observer.origin()
            timeout = args[1] if len(args) > 1 else kwargs.get('timeout', 5.0)
            requested = {'timeout': timeout if type(timeout) in (int, float) else None, 'timeoutExplicit': len(args) > 1 or 'timeout' in kwargs, 'factory': base.__name__}
            at = time.monotonic_ns()
            captured = observer.active
            if captured:
                observer.emit('connect_start', connection=cid, role=role, portion=portion, requested=requested, mono_ns=at)
            entered = time.monotonic_ns()
            try:
                con = native(*a, **kw)
            except BaseException as error:
                if observer.active:
                    if not captured:
                        observer.emit('connect_start', connection=cid, role=role, portion=portion, requested=requested, mono_ns=at)
                    observer.emit('connect_error', connection=cid, api_enter_ns=entered, api_return_ns=time.monotonic_ns(), **error_fields(error))
                raise
            if observer.active:
                if not captured:
                    observer.emit('connect_start', connection=cid, role=role, portion=portion, requested=requested, mono_ns=at)
                observer.emit('connect_return', connection=cid, api_enter_ns=entered, api_return_ns=time.monotonic_ns())
            observer.attach(con, args[0] if args else kw['database'], cid, role, portion, requested)
            return con
        sqlite3.connect = connect

    def attach_product(self, server):
        import reference_directories as refs, nazk_v33 as v, scheduler_runtime as sr
        for obj, name, tag in [(refs, 'refresh_nazk', 'registry.refresh'), (refs, '_state_with_lease', 'status.lease'), (refs, '_state', 'status.write'), (v, 'registry_rebuild', 'reconciliation'), (sr, 'claim', 'lease.claim'), (sr, 'renew', 'lease.renew'), (sr, 'finish', 'lease.finish'), (sr, 'release', 'lease.release'), (sr, 'require_current_lease', 'lease.fence')]:
            self.wrap(obj, name, tag)
        self.wrap(server.Handler, 'handle_one_request', 'http.request')
        import urllib.request
        original = urllib.request.urlopen
        observer = self

        @functools.wraps(original)
        def urlopen(request, *args, **kwargs):
            url = getattr(request, 'full_url', request)
            parsed = urllib.parse.urlsplit(str(url))
            if parsed.hostname not in ('127.0.0.1', 'localhost', '::1'):
                return original(request, *args, **kwargs)
            tag = 'http.client.note' if parsed.path.endswith('/note') else 'http.client.auth' if parsed.path == '/api/login' else 'http.client.control'
            with observer.operation(tag) as op:
                attempt = None
                frame = sys._getframe(1)
                for _ in range(8):
                    if frame is None:
                        break
                    if Path(frame.f_code.co_filename).name == 'v330_gate_http_probe.py' and frame.f_code.co_name == 'writer':
                        attempt = frame.f_locals.get('i')
                        break
                    frame = frame.f_back
                observer.emit('http_context', operation=op, officer_attempt=attempt)
                response = original(request, *args, **kwargs)
                observer.emit('http_headers', operation=op, status=getattr(response, 'status', None))
                return response
        urllib.request.urlopen = urlopen
        self.restores.append((urllib.request, 'urlopen', original))

    def close(self):
        if self.closed:
            return
        for obj, name, value in reversed(self.restores):
            setattr(obj, name, value)
        sqlite3.connect = self.native_connect
        self.stopped.set()
        self.wake.set()
        self.sampler.join(5)
        alive = [tid for tid, t in self.participants.items() if t is not threading.current_thread() and t.is_alive()]
        if alive:
            self.faults.append({'stage': 'observed_threads_alive', 'tids': alive})
        self.emit('observer_end')
        self.closed = True
        self.emitted = next(self.seq) - 1
        if self.writer.is_alive():
            try:
                self.q.put(None, timeout=1)
            except queue.Full:
                self.loss['close_queue_full'] += 1
        self.writer.join(15)
        if self.writer_failed:
            while True:
                try:
                    left = self.q.get_nowait()
                except queue.Empty:
                    break
                if left is not None:
                    self.loss['writer_unavailable'] += 1
        if self.writer.is_alive() or self.sampler.is_alive():
            self.faults.append({'stage': 'output_threads_alive'})
        report = {'schema': 2, 'status': 'PASS' if not self.loss and (not self.faults) and (self.written == self.emitted) and (self.window_start is not None) else 'INCOMPLETE', 'emitted': self.emitted, 'written': self.written, 'durableRecords': self.durable_records, 'lossByCause': dict(self.loss), 'faults': list(self.faults), 'faultCounts': dict(self.faults.counts), 'excludedOutsideOrOrdinary': dict(self.excluded), 'maxEvents': self.max_events, 'maxBytes': self.max_bytes, 'eventBytes': self.bytes, 'queueCapacity': self.q.maxsize, 'queueHighWater': self.highwater, 'writerThreadCpuNs': self.writer_cpu_ns, 'samplerThreadCpuNs': self.sampler_cpu_ns, 'observerReadPragmas': self.internal_reads, 'settingsSamples': self.settings_samples, 'windowStartNs': self.window_start, 'windowEndsAfterWorkloadAndCleanup': True, 'anchor': self.anchor, 'environmentRows': self.environment_rows, 'environmentBytes': self.environment_bytes, 'environmentMaxBytes': self.environment_max_bytes, 'noForcedCheckpoint': True, 'producerWaitForDurability': False, 'durabilityWindowSeconds': 0.5, 'nativeLockOwnershipEstablished': False}
        with self.summary.open('x', encoding='utf8') as f:
            json.dump(report, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        return report

    def environment(self):
        row = {'mono_ns': time.monotonic_ns(), 'utc_ns': time.time_ns(), 'pid': os.getpid(), 'phase': self.phase, 'process_cpu_ns': time.process_time_ns(), 'files': {}, 'wal': []}
        paths = {'process_io': Path('/proc/self/io'), 'process_cgroup': Path('/proc/self/cgroup')}
        try:
            line = next((x for x in Path('/proc/self/cgroup').read_text().splitlines() if x.startswith('0::')))
            root = Path('/sys/fs/cgroup') / line[3:].lstrip('/')
            if not (root / 'cpu.stat').is_file():
                root = Path('/sys/fs/cgroup')
            for name in ('cpu.stat', 'cpu.pressure', 'io.stat', 'io.pressure', 'memory.current', 'memory.peak', 'memory.events', 'memory.pressure'):
                paths[name] = root / name
        except (OSError, StopIteration):
            row['cgroup'] = 'UNAVAILABLE'
        for name, path in paths.items():
            try:
                row['files'][name] = path.read_text()[:16384]
            except OSError:
                row['files'][name] = 'UNAVAILABLE'
        for dbid, path in list(self.connection_refs.items()):
            if path is None:
                continue
            sizes = {}
            for suffix in ('', '-wal', '-shm'):
                try:
                    s = Path(str(path) + suffix).stat()
                    sizes[suffix or 'main'] = {'bytes': s.st_size, 'mtime_ns': s.st_mtime_ns}
                except OSError:
                    sizes[suffix or 'main'] = None
            row['wal'].append({'database': dbid, 'sizes': sizes})
        return row

    def origin(self):
        role = 'probe.other'
        portion = None
        frame = sys._getframe(2)
        for _ in range(18):
            if frame is None:
                break
            name = frame.f_code.co_name
            file = Path(frame.f_code.co_filename).name
            if file == 'resource_v4.py' and name in ('write_attempt', 'worker'):
                role = 'independent_sql_writer'
                break
            if file == 'scheduler_runtime.py':
                role = 'status_lease'
            if file == 'reference_directories.py' and name == 'refresh_nazk':
                role = 'registry_refresh'
                break
            if file == 'nazk_v33.py' and name == 'registry_rebuild':
                role = 'reconciliation'
                offset = frame.f_locals.get('offset')
                portion = offset // 50 if type(offset) is int else None
                break
            if file == 'v330_gate_http_probe.py':
                role = 'officer_readback'
                break
            if file == 'server.py' and name in ('_authorize', 'do_PATCH', 'do_POST'):
                role = 'http_handler'
            if file == 'google_reader_cycle.py':
                role = 'reader_apply'
            frame = frame.f_back
        if role == 'probe.other':
            scope = getattr(self.local, 'scope', None)
            tag = scope[1] if scope else ''
            if tag.startswith('registry.'):
                role = 'registry_refresh'
            elif tag.startswith('reconciliation'):
                role = 'reconciliation'
            elif tag.startswith(('lease.', 'status.')):
                role = 'status_lease'
            elif tag == 'http.request':
                role = 'http_handler'
            elif tag == 'independent.write':
                role = 'independent_sql_writer'
        return (role, portion)

    def observed_factory(self, base):
        if base not in self.factory_cache:
            self.factory_cache[base] = type('Observed_' + base.__name__, (ConnectionMixin, base), {})
        return self.factory_cache[base]

    def wrap(self, obj, name, tag):
        original = getattr(obj, name)
        observer = self

        @functools.wraps(original)
        def wrapped(*args, **kwargs):
            with observer.operation(tag):
                return original(*args, **kwargs)
        setattr(obj, name, wrapped)
        self.restores.append((obj, name, original))

def records(out):
    out = Path(out)
    schema = json.loads((out / 'schema.json').read_bytes())
    anchor = schema['anchor']['mono_before_ns']
    assert schema['fields'] == FIELDS and schema['kinds'] == KINDS, 'DIAGNOSTIC_SCHEMA'
    with (out / 'sqlite-events.jsonl').open(encoding='utf8') as f:
        for line in f:
            n, relative, tid, kind, values = json.loads(line)
            event = KINDS[kind]
            assert len(values) == len(FIELDS[event])
            yield {'seq': n, 'mono_ns': anchor + relative, 'tid': tid, 'pid': schema['anchor']['pid'], 'event': event, **dict(zip(FIELDS[event], values))}

def verify(out, *, require_linux_environment=False):
    out = Path(out)
    s = json.loads((out / 'observer.json').read_bytes())
    assert s['status'] == 'PASS' and (not s['lossByCause']) and (not s['faults']), 'DIAGNOSTIC_CAPTURE_INCOMPLETE'
    assert s['emitted'] == s['written'] == s['durableRecords'] and 0 < s['written'] <= s['maxEvents'], 'DIAGNOSTIC_EVENT_COUNTS'
    assert (out / 'sqlite-events.jsonl').stat().st_size == s['eventBytes'] <= s['maxBytes'], 'DIAGNOSTIC_BYTES'
    seen = bytearray(s['emitted'] + 1)
    api = {}
    operations = {}
    connecting = {}
    stages = {}
    transactions = {}
    transaction_ends = 0
    meta = {}
    settings = set()
    api_connections = set()
    tags = set()
    counts = Counter()
    windows = 0
    ends = 0
    for d in records(out):
        n = d['seq']
        assert type(n) is int and 0 < n < len(seen) and (not seen[n]), 'DIAGNOSTIC_SEQUENCE'
        seen[n] = 1
        event = d['event']
        counts[event] += 1
        if event == 'window_begin':
            windows += 1
        elif event == 'observer_end':
            ends += 1
        elif event == 'connection':
            assert d['connection'] not in meta
            meta[d['connection']] = d
        elif event == 'settings':
            assert {'journal_mode', 'busy_timeout', 'isolation_level', 'autocommit'} <= d['values'].keys()
            settings.add(d['connection'])
        elif event == 'api_start':
            assert d['call'] not in api
            api[d['call']] = d
            api_connections.add(d['connection'])
            tags.add(d['tag'])
            if d['in_transaction_before'] is True:
                transactions.setdefault(d['connection'], 'state_at_api_start')
        elif event in ('api_return', 'api_error'):
            assert d['call'] in api, 'MISSING_API_START'
            first = api.pop(d['call'])
            assert first['connection'] == d['connection'] and first['mono_ns'] <= d['api_enter_ns'] <= d['api_return_ns'] <= d['mono_ns'], 'API_PAIR_CLOCK'
            if d['in_transaction'] is True:
                transactions.setdefault(d['connection'], 'state_after_api')
            if d['in_transaction'] is False or (first['api'] == 'close' and event == 'api_return'):
                if d['connection'] in transactions:
                    transactions.pop(d['connection'])
                    transaction_ends += 1
        elif event == 'trace_transition_callback' and d['transition'] == 'BEGIN':
            transactions.setdefault(d['connection'], 'begin_callback_not_native_acquisition')
        elif event == 'carry_transaction':
            transactions.setdefault(d['connection'], 'carry_in_callback')
        elif event == 'context_transition_before_close' and d['in_transaction'] is False:
            if d['connection'] in transactions:
                transactions.pop(d['connection'])
                transaction_ends += 1
        elif event == 'connect_start':
            assert d['connection'] not in connecting
            connecting[d['connection']] = d
        elif event in ('connect_return', 'connect_error'):
            assert d['connection'] in connecting
            first = connecting.pop(d['connection'])
            assert first['mono_ns'] <= d['api_enter_ns'] <= d['api_return_ns'] <= d['mono_ns']
        elif event == 'operation_start':
            assert d['operation'] not in operations
            operations[d['operation']] = d
        elif event in ('operation_return', 'operation_error'):
            assert d['operation'] in operations
            operations.pop(d['operation'])
        elif event == 'stage_start':
            assert d['connection'] not in stages
            stages[d['connection']] = d
        elif event == 'stage_end':
            assert d['connection'] in stages
            stages.pop(d['connection'])
    assert sum(seen) == s['emitted'] and (not api) and (not operations) and (not connecting) and (not stages) and (not transactions) and (windows == ends == 1), 'DIAGNOSTIC_INCOMPLETE_PAIRS'
    assert api_connections <= settings and api_connections <= meta.keys(), 'MISSING_CONNECTION_SETTINGS_OR_METADATA'
    rows = 0
    available = set()
    with (out / 'environment.jsonl').open(encoding='utf8') as f:
        for line in f:
            env = json.loads(line)
            rows += 1
            assert type(env['mono_ns']) is int
            available.update((k for k, v in env['files'].items() if v != 'UNAVAILABLE'))
    assert rows > 0 and rows == s['environmentRows'] and ((out / 'environment.jsonl').stat().st_size == s['environmentBytes'] <= s['environmentMaxBytes']), 'DIAGNOSTIC_ENVIRONMENT'
    if require_linux_environment:
        assert {'cpu.stat', 'io.stat', 'memory.current', 'memory.peak', 'memory.events', 'process_io'} <= available, 'NATIVE_ENVIRONMENT_MISSING'
    return {'status': 'PASS_COMPLETE_DIAGNOSTIC_ONLY', 'events': s['emitted'], 'apiConnections': len(api_connections), 'roles': sorted({meta[c]['role'] for c in api_connections}), 'apiTags': sorted(tags), 'eventKinds': dict(counts), 'apiPairsComplete': True, 'observedTransactionStateEnds': transaction_ends, 'transactionStatesClosed': True, 'nativeLockOwnershipEstablished': False, 'noForcedCheckpoint': True}

class ConnectionMixin:

    def _unattached(self):
        self._diag_pre_attach_calls = getattr(self, '_diag_pre_attach_calls', 0) + 1

    def set_trace_callback(self, callback):
        self._diag_original_callback = callback
        if not hasattr(self, '_diag_observer'):
            return super().set_trace_callback(callback)
        observer = self._diag_observer

        def observed(sql):
            words = sql[:16].split(None, 1)
            word = words[0].upper() if words else ''
            if word == 'BEGIN':
                self._diag_carry = time.monotonic_ns()
            if word in ('BEGIN', 'COMMIT', 'ROLLBACK', 'END') and observer.active:
                observer.emit('trace_transition_callback', connection=self._diag_id, transition=word)
            if callback is not None:
                callback(sql)
        return super().set_trace_callback(observed)

    def execute(self, *args, **kwargs):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().execute(*args, **kwargs)
        return self._diag_observer.call(self, 'execute', super().execute, args, kwargs, args[0] if args else kwargs.get('sql', ''))

    def executemany(self, *args, **kwargs):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().executemany(*args, **kwargs)
        return self._diag_observer.call(self, 'executemany', super().executemany, args, kwargs, args[0] if args else kwargs.get('sql', ''))

    def executescript(self, *args, **kwargs):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().executescript(*args, **kwargs)
        return self._diag_observer.call(self, 'executescript', super().executescript, args, kwargs, args[0] if args else kwargs.get('sql_script', ''))

    def commit(self):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().commit()
        return self._diag_observer.call(self, 'commit', super().commit, (), {})

    def rollback(self):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().rollback()
        return self._diag_observer.call(self, 'rollback', super().rollback, (), {})

    def close(self):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().close()
        if getattr(self, '_diag_context', False):
            try:
                state = self.in_transaction
            except sqlite3.Error:
                state = None
            self._diag_observer.emit('context_transition_before_close', connection=self._diag_id, in_transaction=state)
        result = self._diag_observer.call(self, 'close', super().close, (), {})
        self._diag_closed = True
        return result

    def __exit__(self, *exception):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().__exit__(*exception)
        self._diag_context = True
        try:
            return self._diag_observer.call(self, 'context_rollback' if exception[0] else 'context_commit', super().__exit__, exception, {})
        finally:
            self._diag_context = False

    def cursor(self, *args, **kwargs):
        if not hasattr(self, '_diag_observer'):
            self._unattached()
            return super().cursor(*args, **kwargs)
        base = args[0] if args else kwargs.get('factory', sqlite3.Cursor)
        o = self._diag_observer
        if not isinstance(base, type) or not issubclass(base, sqlite3.Cursor):
            o.faults.append({'stage': 'unsupported_cursor_factory'})
            return super().cursor(*args, **kwargs)
        if base not in o.cursor_cache:
            o.cursor_cache[base] = type('Observed_' + base.__name__, (CursorMixin, base), {})
        if args:
            args = (o.cursor_cache[base], *args[1:])
        else:
            kwargs = {**kwargs, 'factory': o.cursor_cache[base]}
        return super().cursor(*args, **kwargs)

class CursorMixin:

    def execute(self, *args, **kwargs):
        return self.connection._diag_observer.call(self.connection, 'cursor.execute', super().execute, args, kwargs, args[0] if args else kwargs.get('sql', ''))

    def executemany(self, *args, **kwargs):
        return self.connection._diag_observer.call(self.connection, 'cursor.executemany', super().executemany, args, kwargs, args[0] if args else kwargs.get('sql', ''))

    def executescript(self, *args, **kwargs):
        return self.connection._diag_observer.call(self.connection, 'cursor.executescript', super().executescript, args, kwargs, args[0] if args else kwargs.get('sql_script', ''))
