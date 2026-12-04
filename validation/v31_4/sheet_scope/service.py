"""Isolated experimental HTTP envelope; never a PQM product entrypoint."""
import argparse,contextlib,json,os,re,threading,time,uuid
from pathlib import Path
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse,parse_qs
import core as c
import evidence as proof
from observer import Observer

def runtime_identity(smoke):
    import hashlib
    pins=json.loads(Path(__file__).with_name('runtime-pins.json').read_text(encoding='utf8'))
    runtime=Path(os.environ.get('PQM_SCOPE_RUNTIME',str(Path(__file__).resolve().parents[3])))
    key='accepted_windows_sha256' if smoke and os.name=='nt' else 'sha256'
    for row in pins['files']:
        if hashlib.sha256((runtime/row['path']).read_bytes()).hexdigest()!=row[key]:raise RuntimeError('Pinned runtime mismatch: '+row['path'])
    return {'files':len(pins['files']),'base_commit':pins['base_commit'],'base_tree':pins['base_tree'],'mode':key}

CONFIGS={'global':['all'],'fop':['ФОП'],'legal':['ЮО'],'fop-legal':['ФОП','ЮО'],'legal-fop':['ЮО','ФОП']}

class Ledger:
    def __init__(self,path):self.path=path;self.lock=threading.Lock();self.pending={};self.seen=set();self.active_ordinary=0
    def begin(self,key,path):
        if not re.fullmatch('[0-9a-f]{32}',key):raise ValueError('Request ID required')
        with self.lock:
            if key in self.seen or len(self.seen)>=8192 or len(self.pending)>=512:raise ValueError('Request ledger duplicate/capacity')
            item=dict(request_id=key,path=path,begin_ns=time.monotonic_ns(),event=threading.Event())
            self.seen.add(key);self.pending[key]=item
            if not path.startswith('/api/__scope/'):self.active_ordinary+=1
    def end(self,key,status,released):
        with self.lock:
            item=self.pending[key];item.update(end_ns=time.monotonic_ns(),status=status,cleanup_complete=True,lease_released=released)
            if not item['path'].startswith('/api/__scope/'):self.active_ordinary-=1
            with self.path.open('a',encoding='utf8') as output:output.write(c.text({k:v for k,v in item.items() if k!='event'})+'\n')
            item['event'].set()
    def annotate(self,request_id,**values):
        with self.lock:self.pending[request_id].update(values)
    def done(self,key):
        with self.lock:item=self.pending.get(key)
        if item is None or not item['event'].wait(30):raise TimeoutError('Specific request cleanup missing')
        with self.lock:self.pending.pop(key,None)
        return {k:v for k,v in item.items() if k!='event'}

def serve(args):
    out=c.ROOT;out.mkdir(parents=True,exist_ok=True)
    forbidden=[k for k,v in os.environ.items() if v and (k.startswith('PQM_GOOGLE_') or k in {'RENDER_SERVICE_ID','DATABASE_URL','GOOGLE_APPLICATION_CREDENTIALS','PQM_USERS_JSON','PQM_SUPPLIER_REGISTRY_TOKEN'})]
    if forbidden:raise RuntimeError('Inherited non-fixture configuration is forbidden: '+','.join(sorted(forbidden)))
    identity=runtime_identity(args.smoke)
    work=Path(os.environ.get('PQM_SCOPE_WORK','/work'));c.bootstrap(work)
    book=c.Book(work/'fixture',fop=10 if args.smoke else 7637,legal=12 if args.smoke else 7747,scenario=args.scenario,unmatched=1 if args.smoke else 8)
    con,counts=c.fixture(book,warm=40 if args.smoke else 15603)
    from edr_cache_contract import MIGRATION,PLAN
    revision=MIGRATION.check(con)
    schema={'native_check':True,'trigger_count':PLAN['trigger_count'],'object_manifest_sha256':c.digest(PLAN['object_manifest']),'epoch':revision[2]}
    proof.write_rows(out/'database-initial.jsonl.gz',proof.db_rows(con));con.close()
    # The native test fixture deliberately imports with PQM_SANDBOX=0. Provide
    # an explicit *synthetic target* guard, never a pass-through Render guard.
    import sqlite3,types
    expected=(Path(c.base.DATA.name)/'pqm_sandbox.sqlite3').resolve()
    if not expected.is_relative_to(work.resolve()):raise RuntimeError('Fixture escaped owned work root')
    def synthetic_target(db_path,**kwargs):
        target=Path(db_path)
        if os.environ.get('RENDER_SERVICE_ID') or target.is_symlink() or target.resolve()!=expected:raise RuntimeError('Not the owned synthetic fixture')
        with contextlib.closing(sqlite3.connect(expected.as_uri()+'?mode=ro',uri=True)) as check:
            if check.execute('SELECT environment,service_id FROM sandbox_deployment_identity').fetchall()!=[('sandbox','local-synthetic-fixture')]:raise RuntimeError('Fixture identity mismatch')
        return expected
    c.server.sandbox_runtime=types.SimpleNamespace(attest_internal_target=synthetic_target,edr_google_enabled=lambda:False)
    synthetic_target(c.server.DB_PATH)
    (out/'fixture-target.json').write_text(c.text({'db':str(expected),'kind':'LOCAL_SYNTHETIC_ONLY','Render_guard_not_exercised':True}),encoding='utf8')
    base_session=c.Session(book);observer=Observer(c);ledger=Ledger(out/'requests.jsonl');cycle=0
    allowed=CONFIGS[args.configuration]
    ready={'configuration':args.configuration,'scenario':args.scenario,'fixture':counts,'pid':os.getpid(),
        'python':os.sys.version,'sqlite':c.server.sqlite3.sqlite_version,'runtime_identity':identity,'schema':schema,'baseline_only':args.configuration=='global'}
    (out/'ready.json').write_text(c.text(ready),encoding='utf8')

    class HTTPFacade(c.Session):
        def __init__(self,handler):
            super().__init__(book,actor=handler.auth_user,role=handler.auth_role)
            self.handler=handler;self.native_owner=handler.edr_export_owner(required=True)
        def owner(self,scope):return (*self.native_owner,scope)
        @contextlib.contextmanager
        def operation(self,scope,key,kind,payload):
            if self.role!='admin' or scope not in allowed:raise PermissionError('Scope/admin mismatch')
            lease=self.gate.acquire(self.native_owner,key,kind,{'scope':scope,**payload})
            self.handler.pending_leases.append(lease)
            yield lease
        def save(self,lease,result):
            super().save(lease,result)
            self.handler._response_owner=result

    class Handler(c.server.Handler):
        def end_headers(self):
            if getattr(self,'rid',None):self.send_header('X-Experiment-Request',self.rid)
            super().end_headers()
        def send_response(self,code,message=None):self.response_status=code;return super().send_response(code,message)
        def wrap(self,method):
            path=urlparse(self.path).path
            if path=='/api/__scope/done':return method()
            self.rid=self.headers.get('X-Experiment-Request','');self.pending_leases=[];self.response_status=None
            try:ledger.begin(self.rid,path);self.request_registered=True
            except ValueError as error:return self.send_json({'error':str(error)},400)
            try:return method()
            finally:
                self.__dict__.pop('_response_owner',None)
                for lease in self.pending_leases:lease.release()
                released=all(lease.released for lease in self.pending_leases)
                self.pending_leases.clear();self.request_cleanup_released=released
        def finish(self):
            try:super().finish()
            finally:
                if getattr(self,'request_registered',False):ledger.end(self.rid,self.response_status,getattr(self,'request_cleanup_released',False))
        def do_GET(self):return self.wrap(super().do_GET)
        def do_POST(self):return self.wrap(super().do_POST)
        def admin(self):
            if self.auth_role!='admin':self.send_json({'error':'Admin required'},403);return False
            return True
        def session(self):
            return HTTPFacade(self)
        def _do_GET(self):
            path=urlparse(self.path).path
            if not path.startswith('/api/__scope/'):return super()._do_GET()
            if not self.admin():return
            if path.endswith('/done'):
                try:return self.send_json(ledger.done(parse_qs(urlparse(self.path).query)['request'][0]))
                except (KeyError,TimeoutError) as e:return self.send_json({'error':str(e)},504)
            if path.endswith('/ready'):return self.send_json(ready)
            if path.endswith('/key'):return self.send_json({'key':base_session.gate.key()})
            if path.endswith('/metrics'):
                value=observer.snapshot(base_session)
                with ledger.lock:
                    value['active_ordinary']=ledger.active_ordinary
                    value['request_ledger_seen']=len(ledger.seen)
                    value['request_ledger_pending']=len(ledger.pending)
                return self.send_json(value)
            return self.send_json({'error':'Unknown control'},404)
        def _do_POST(self):
            nonlocal cycle
            path=urlparse(self.path).path
            if path=='/api/login':return super()._do_POST()
            if not path.startswith('/api/__scope/'):return self.send_json({'error':'Experiment POST only'},404)
            if not self.admin():return
            self.connection.settimeout(60) # preserve native bounded HTTP delivery
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=4096:return self.send_json({'error':'Body size'},413)
            body=json.loads(self.rfile.read(size));kind=path.rsplit('/',1)[-1]
            if kind=='prepare':
                self.pending_leases.append(base_session.gate.acquire())
                next_cycle=body.get('cycle')
                if type(next_cycle)!=int or next_cycle!=cycle+1:return self.send_json({'error':'Cycle order/busy'},409)
                book.generate(next_cycle);cycle=next_cycle
                return self.send_json({'cycle':cycle,'source_bytes':sum(p.stat().st_size for p in book.path.glob('*.json'))})
            if kind=='checkpoint':
                self.pending_leases.append(base_session.gate.acquire())
                with c.server.db() as con:
                    fk=con.execute('PRAGMA foreign_key_check').fetchall()
                    if fk:raise RuntimeError('Foreign key failure')
                    metadata=proof.write_rows(out/f'cycle{cycle}-database.jsonl.gz',proof.db_rows(con))
                    audit=[dict(r) for r in con.execute('SELECT id,status,actor,trigger,source_fingerprint,details_json FROM supplier_edr_sync_log ORDER BY id')]
                return self.send_json({'cycle':cycle,'database':metadata,'audit':audit,'trace':book.trace,'retained':base_session.retained()})
            scope=body.get('scope');key=self.headers.get('Idempotency-Key');prefix=body.get('prefix','')
            if scope not in allowed or not re.fullmatch(r'(?:cycle[1-5]|control)-(?:all|fop|legal)',prefix):return self.send_json({'error':'Scope/prefix'},400)
            try:session=self.session()
            except c.review.SnapshotUnavailable as error:return self.send_json({'error':str(error)},404)
            ledger.annotate(self.rid,kind=kind,scope=scope,prefix=prefix,key=key,cycle=cycle)
            try:
                if kind=='preview':
                    def observe(preview):
                        meta=proof.write_rows(out/(prefix+'-plans.jsonl.gz'),preview['items'])
                        ledger.annotate(self.rid,plan_callback=meta,plan_completed_ns=time.monotonic_ns())
                        (out/(prefix+'-summary.json')).write_text(c.text(preview['summary']),encoding='utf8')
                    result=session.preview(scope,key=key,observe=observe)
                    with session.snapshots._lock:
                        item=session.snapshots._items.get(result['snapshot_id'])
                        if not item or item[0]<=session.snapshots.clock() or item[1]!=session.owner(scope) or item[2]!='preview':
                            raise c.slot.Rejected('Preview snapshot unavailable','edr_snapshot_unavailable',404)
                    record=session.gate.records[key]
                    self.send_response(200);self.send_header('Content-Type','application/json')
                    self.send_header('X-Experiment-Binding',c.text(result).encode('utf8').hex())
                    self.send_header('Content-Length',str(record['raw_size']));self.end_headers()
                    import edr_json_stream
                    for chunk in edr_json_stream.decompress(record['response'],record['raw_size']):self.wfile.write(chunk)
                    return
                if kind=='apply':
                    applied_new=[False]
                    def observe(cards,summary,con):
                        applied_new[0]=True
                        meta=proof.write_rows(out/(prefix+'-actual.jsonl.gz'),cards)
                        ledger.annotate(self.rid,actual_callback=meta,actual_completed_ns=time.monotonic_ns())
                    result=session.apply(scope,body['preview'],key=key,stamp=f'2026-12-04T12:00:{cycle:02d}+02:00',observe=observe)
                    if result.get('export_error'):raise RuntimeError(result['export_error'])
                    if applied_new[0]:c.server.SUPPLIER_EDR_SYNC_STATE.update(_export_owner=self.edr_export_owner(),_export_snapshot_id=result['snapshot_id'])
                    return self.send_json(result)
                if kind=='xlsx':
                    mode=body['mode']
                    with session.operation(scope,key,'xlsx',{'token':body['token'],'mode':mode}):
                        cards=session.snapshots.for_export(body['token'],session.owner(scope),mode)
                        if not cards:return self.send_json({'empty':True,'suppliers':0})
                        raw=c.server.supplier_edr_preview_xlsx({'mode':mode,'suppliers':cards})
                        self.send_response(200);self.send_header('Content-Type','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
                        self.send_header('X-Experiment-Suppliers',str(len(cards)))
                        self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
                return self.send_json({'error':'Unknown operation'},404)
            except c.slot.Rejected as error:return self.send_json({'error':error.message,'code':error.code},error.status)
            except (ValueError,PermissionError,RuntimeError) as error:return self.send_json({'error':str(error)},409)
    server=ThreadingHTTPServer(('0.0.0.0' if not args.smoke else '127.0.0.1',args.port),Handler)
    server.daemon_threads=True
    import signal
    signal.signal(signal.SIGTERM,lambda *_:threading.Thread(target=server.shutdown,daemon=True).start())
    server.serve_forever();server.server_close()

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--configuration',choices=list(CONFIGS),required=True)
    p.add_argument('--scenario',choices=['A','conflicts','actual'],required=True);p.add_argument('--smoke',action='store_true');p.add_argument('--port',type=int,default=8080)
    serve(p.parse_args())
