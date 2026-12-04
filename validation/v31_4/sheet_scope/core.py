"""Synthetic scoped-source experiment; native V31.4 policy/SQL remain unchanged.

No production entrypoint, disk run store, persistent source index or new cache.
Only input fixture files and output evidence use disk. Sheet scope is explicit.
"""
from __future__ import annotations
import ast, contextlib, ctypes, gzip, hashlib, inspect, io, json, os
from pathlib import Path
import sys,time,threading
from unittest.mock import patch
ROOT=Path(os.environ.get('PQM_SCOPE_OUTPUT',str(Path(__file__).resolve().parents[4]/'scope-evidence')))
sys.dont_write_bytecode=True

def text(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),default=str)
def digest(value):return hashlib.sha256(text(value).encode()).hexdigest()

def bootstrap(work):
    work.mkdir(parents=True,exist_ok=True);os.environ['PQM_V311_TEMP']=str(work)
    runtime=Path(os.environ.get('PQM_SCOPE_RUNTIME',str(Path(__file__).resolve().parents[3])))
    os.environ['PQM_LOG_DIR']=str(ROOT/'logs')
    sys.path[:0]=[str(runtime),str(runtime/'validation/v31_1')]
    import fixtures
    global base,server,engine,review,comparison,slot,identity,classification,manual
    base=fixtures;server=base.server;engine=base.sync
    import edr_review_exports as review
    import edr_sync_comparison as comparison
    import edr_resource_slot as slot
    import edr_sync_identity as identity
    import supplier_classification as classification
    import supplier_manual_classification as manual
    server.SANDBOX_MODE=True;server.SUPPLIER_EDR_SHEET_ID='synthetic-scope-only'

class Monitor:
    """OS HWM is authoritative; sampling alone misses allocations holding the GIL."""
    def __init__(self):self.events=[];self.stack=[];self.high={};self.stop=threading.Event()
    @staticmethod
    def sample():
        if os.name=='nt':
            class Counters(ctypes.Structure):
                _fields_=[('cb',ctypes.c_ulong),('faults',ctypes.c_ulong)]+[(x,ctypes.c_size_t) for x in
                    ('peak','rss','ppool','pool','pnonpool','nonpool','pagefile','ppagefile','private')]
            x=Counters();x.cb=ctypes.sizeof(x)
            handle=ctypes.windll.kernel32.GetCurrentProcess;handle.restype=ctypes.c_void_p
            read=ctypes.windll.psapi.GetProcessMemoryInfo;read.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong]
            if not read(handle(),ctypes.byref(x),x.cb):raise ctypes.WinError()
            return {'rss':x.rss,'private':x.private,'hwm':x.peak}
        out={}
        for line in Path('/proc/self/status').read_text().splitlines():
            if line.startswith(('VmRSS:','VmHWM:')):out[line.split(':')[0]]=int(line.split()[1])*1024
        return {'rss':out['VmRSS'],'hwm':out['VmHWM']}
    def watch(self):
        while not self.stop.wait(.02):
            value=self.sample()['rss']
            for key in tuple(self.stack):self.high[key]=max(value,self.high.get(key,0))
    def __enter__(self):self.thread=threading.Thread(target=self.watch,daemon=True);self.thread.start();return self
    def __exit__(self,*args):self.stop.set();self.thread.join()
    @contextlib.contextmanager
    def phase(self,name):
        self.stack.append(name);before=self.sample();begin=time.perf_counter()
        try:yield
        finally:
            after=self.sample();self.events.append(dict(phase=name,seconds=time.perf_counter()-begin,
                before=before,after=after,sampled_peak=max(before['rss'],after['rss'],self.high.get(name,0))))
            self.stack.pop()

class Book:
    """External Google substitute: files are test inputs, never a PQM run store."""
    def __init__(self,path,fop=7637,legal=7747,scenario='A',unmatched=8):
        self.path=Path(path);self.path.mkdir(parents=True,exist_ok=True)
        self.counts={'ФОП':fop,'ЮО':legal};self.scenario=scenario;self.unmatched=unmatched
        self.overrides={};self.extra_rows={};self.trace=[]
    def code(self,sheet,index):
        if sheet=='ФОП':
            if index==0:return '0012345678'
            if index==1:return 'МС123456'
            return str(3100000000+index)
        return '00123456' if index==0 else str(21000000+index)
    def is_unmatched(self,sheet,index):return index>=self.counts[sheet]-min(self.unmatched,self.counts[sheet]//10)
    def note(self,sheet,index,cycle=None):
        prefix=f'Синтетичні дані {sheet} {index}'+('' if cycle is None else f' цикл {cycle}')
        return prefix.ljust(1500,'x')
    def values(self,sheet,index,cycle):
        conflict=self.scenario=='conflicts'
        return base.row(self.code(sheet,index),name='КОНФЛІКТНА ПОВНА' if conflict else f'НОВА ПОВНА НАЗВА {cycle}',
            short='НОВА КОРОТКА',checked='2026-11-30T08:51:48+02:00' if conflict else f'2026-12-{cycle:02d}T08:51:48+02:00',
            note=self.note(sheet,index,cycle if conflict else None))
    def generate(self,cycle):
        for sheet,count in self.counts.items():
            for kind,col in [('full',0),('ids',1)]:
                target=self.path/(('fop' if sheet=='ФОП' else 'legal')+'-'+kind+'.json')
                with target.open('wb') as output:
                    prefix={'properties':{'timeZone':'Europe/Kyiv'},'sheets':[{'properties':{'title':sheet},'data':[]}]}
                    output.write((json.dumps(prefix,ensure_ascii=False)[:-4]+f'{{"startRow":0,"startColumn":{col},"rowData":[').encode())
                    for n in range(count+1+len(self.extra_rows.get(sheet,[]))):
                        if n:output.write(b',')
                        raw=list(engine.HEADERS) if n==0 else self.values(sheet,n-1,cycle) if n<=count else self.extra_rows[sheet][n-count-1]
                        raw=self.overrides.get((sheet,n),raw)
                        if kind=='ids':raw=[raw[1] if len(raw)>1 else '']
                        cells=[{'effectiveValue':{'numberValue':v} if type(v) in (int,float) else {'stringValue':str(v)},'formattedValue':str(v)} for v in raw]
                        output.write(json.dumps({'values':cells},ensure_ascii=False).encode())
                    output.write(b']}]}]}')
    def opener(self,request,timeout):
        from urllib.parse import parse_qs,urlparse
        parsed=urlparse(request.full_url);ranges=parse_qs(parsed.query).get('ranges',[])
        if parsed.netloc!='sheets.googleapis.com' or 'synthetic-scope-only' not in parsed.path or len(ranges)!=1:
            raise AssertionError('Only exact synthetic requests allowed')
        name=ranges[0];sheet=next((s for s in engine.SHEETS if name.startswith("'"+s+"'!")),None)
        if sheet is None:raise AssertionError('Unrecognized fixture sheet')
        region=name.split('!',1)[1]
        if region not in {'A:O','B:B'}:raise AssertionError('No foreign A:O or arbitrary range fallback')
        kind='full' if region=='A:O' else 'ids'
        path=self.path/(('fop' if sheet=='ФОП' else 'legal')+'-'+kind+'.json')
        self.trace.append(dict(sheet=sheet,range=region,bytes=path.stat().st_size))
        return path.open('rb')

def fixture(book,warm=15603):
    con=base.reset()
    for table in ('supplier_manual_classification_events','supplier_manual_classifications','supplier_edr_sync_log'):
        con.execute('DELETE FROM '+table)
    known=0
    for sheet,count in book.counts.items():
        for i in range(count):
            if book.is_unmatched(sheet,i):continue
            code=book.code(sheet,i);known+=1
            base.supplier(con,code,active=True,name='ПОТОЧНА ПОВНА НАЗВА',checked='2026-11-30T08:51:48+02:00')
            con.execute('UPDATE supplier_edr_profiles SET short_name=?,edr_notes=? WHERE supplier_code=?',
                ('' if book.scenario=='conflicts' else 'ПОТОЧНА КОРОТКА',book.note(sheet,i),code))
            raw={'tenderers':[{'identifier':{'id':code,'scheme':'UA-IPN' if sheet=='ФОП' else 'UA-EDR'},
                'address':{'countryName':'Україна'},'legalForm':'individual_entrepreneur' if sheet=='ФОП' else 'legal_entity'}]}
            con.execute('UPDATE submissions SET raw_json=? WHERE supplier_code=?',(text(raw),code))
            if i in (3,4,5,6):
                typ='unknown' if i==3 else ('legal_entity' if sheet=='ФОП' else 'individual_entrepreneur') if i==4 else 'branch' if i==5 else 'legal_entity'
                residency='unknown' if i==3 else 'nonresident' if i==6 else 'UA'
                con.execute('INSERT INTO supplier_manual_classifications VALUES(?,?,?,?,1,1,?,1,?,?,?)',
                    (code,typ,residency,manual.derive_group(typ,residency),'fixture','Тестова УО SANDBOX','fixture','{}'))
    for i in range(warm-known):base.supplier(con,str(90000000+i),active=True,name='ЛИШЕ PQM',checked='2026-11-30T08:51:48+02:00')
    con.commit()
    from edr_cache_contract import MIGRATION
    MIGRATION.install(con)
    result=server.list_edr_monitoring({'page':['1'],'size':['100']})
    if result['total']!=warm:raise RuntimeError('Warm population mismatch')
    types=classification.build_index(con,qualification_statuses=('active','unsuccessful'));manuals=manual.build_index(con)
    mismatches=[];unknown=[];other=[]
    for sheet,count in book.counts.items():
        for i in range(count):
            code=book.code(sheet,i);effective=manual.apply_effective(classification.resolve(types,code),manuals.get(code))
            if effective['effective_subject_type']=='unknown':unknown.append(code)
            if effective['effective_subject_type'] not in {'unknown','individual_entrepreneur','legal_entity'}:other.append(code)
            if effective.get('target_sheet') not in (None,sheet):mismatches.append(code)
    source_ids={book.code(sheet,i) for sheet,count in book.counts.items() for i in range(count)}
    target_ids={str(r[0]) for r in con.execute('SELECT supplier_code FROM supplier_edr_profiles')}
    observed_matched=len(source_ids & target_ids)
    if observed_matched!=known:raise AssertionError('Fixture source/target reconciliation failed')
    return con,dict(source_rows=sum(book.counts.values()),source_unique_ids=len(source_ids),
        source_counts=book.counts,matched=known,unmatched=sum(book.counts.values())-known,warm=warm,
        pqm_only=warm-known,unknown=unknown,other_types=other,routing_mismatches=mismatches)

def id_reader():
    """Exact native text/format decoder; restrict only requested range and column."""
    fn=ast.parse(inspect.getsource(server._google_edr_sheet_values)).body[0];changed=0
    for node in ast.walk(fn):
        if isinstance(node,ast.Dict):
            for i,k in enumerate(node.keys):
                if isinstance(k,ast.Constant) and k.value=='ranges':
                    node.values[i]=ast.parse('f"\'{sheet_name}\'!B:B"',mode='eval').body;changed+=1
        if isinstance(node,ast.Compare) and isinstance(node.left,ast.Call) and isinstance(node.left.func,ast.Attribute) and node.left.func.attr=='get':
            if node.left.args and isinstance(node.left.args[0],ast.Constant) and node.left.args[0].value=='startColumn':node.comparators=[ast.Constant(1)]
    assert changed==1
    scope=dict(server.__dict__);scope['SANDBOX_MODE']=False
    exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'<native-B-column-adapter>','exec'),scope)
    function=scope.pop(fn.name);return function

def isolated_reader(book,ids=False):
    """Native decoder with private transport globals; no process-wide patch."""
    import types,urllib.parse,urllib.request,urllib.error
    if ids:function=id_reader()
    else:
        native=server._google_edr_sheet_values
        function=types.FunctionType(native.__code__,dict(server.__dict__),native.__name__,native.__defaults__)
    function.__globals__.update(SANDBOX_MODE=False,google_edr_effective_enabled=lambda:True,
        _google_access_token=lambda:'synthetic-no-token',urllib=types.SimpleNamespace(
            parse=urllib.parse,error=urllib.error,request=types.SimpleNamespace(Request=urllib.request.Request,urlopen=book.opener)))
    return function

def load_source(book,scope):
    if scope not in ('all',*engine.SHEETS):raise PermissionError('Invalid source scope')
    reader=isolated_reader(book)
    if scope=='all':
        snapshot=engine.source_snapshot({s:reader(s) for s in engine.SHEETS},spreadsheet_id=server.SUPPLIER_EDR_SHEET_ID)
        rows=snapshot['rows'];foreign=None
    else:
        values=reader(scope)
        other=next(s for s in engine.SHEETS if s!=scope)
        snapshot=engine.source_snapshot({s:values if s==scope else [list(engine.HEADERS)] for s in engine.SHEETS},spreadsheet_id=server.SUPPLIER_EDR_SHEET_ID)
        foreign=isolated_reader(book,ids=True)(other)
        if not foreign or foreign[0]!=[engine.HEADERS[1]]:raise ValueError('Foreign ID column header mismatch')
        rows=snapshot['rows']
        snapshot['source_fingerprint']=digest(dict(contract='experimental-sheet-scope-v1',sheet=scope,
            selected_content=snapshot['source_fingerprint'],foreign_sheet=other,foreign_ids=foreign,
            coverage={'selected':'A:O','foreign':'B:B'}))
    occurrences={}
    for row in rows:
        code=engine.literal_supplier_code(row.get('supplier_code'))
        if code:occurrences.setdefault(code,[]).append((row['source_sheet'],row['source_row']))
    if foreign is not None:
        for n,row in enumerate(foreign[1:],2):
            code=engine.literal_supplier_code(row[0] if row else '')
            if code:occurrences.setdefault(code,[]).append((other,n))
    order={s:i for i,s in enumerate(engine.SHEETS)}
    duplicates={k:sorted(v,key=lambda pos:(order[pos[0]],pos[1])) for k,v in occurrences.items() if len(v)>1}
    return snapshot,duplicates

def scoped_planner(duplicates):
    fn=ast.parse(inspect.getsource(engine.build_preview)).body[0];changed=0
    for node in fn.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='duplicate_codes' for t in node.targets):
            node.value=ast.parse('{code: _scope_duplicates[code] for code in codes if code in _scope_duplicates}',mode='eval').body;changed+=1
    assert changed==1
    namespace=dict(engine.__dict__);namespace['_scope_duplicates']=duplicates
    exec(compile(ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[])),'<native-global-duplicate-input>','exec'),namespace)
    return namespace.pop(fn.name)

def callback_functions(con):
    return identity.callbacks(con,dict(sync_manager=server.sync_current_supplier_manager,
        enrich_manager=server.enrich_current_supplier_manager,establish_manager=server.establish_current_supplier_manager,
        reestablish_manager=server.reestablish_current_supplier_manager,
        refresh_manager_controls=server.refresh_current_submission_nazk_controls,
        reconcile_manager_nazk=server.make_edr_apply_nazk_reconciler()))

class Session:
    """Facade over the native process-wide slot, snapshots and worker result state."""
    def __init__(self,book,actor='fixture',role='admin'):
        self.book=book;self.actor=actor;self.role=role;self.gate=slot.GATE
        self.snapshots=review.SNAPSHOTS;self.events=[]
    @property
    def last(self):
        state=server.SUPPLIER_EDR_SYNC_STATE
        return {'scope':state.get('_experimental_scope'),'supplier_results':state.get('last_supplier_results',[]),
                'summary':state.get('last_result_summary',{})}
    @last.setter
    def last(self,value):
        server.SUPPLIER_EDR_SYNC_STATE.update(_experimental_scope=value['scope'],
            last_supplier_results=value['supplier_results'],last_result_summary=value['summary'])
    def owner(self,scope):return (self.actor,'synthetic-session',scope)
    @contextlib.contextmanager
    def operation(self,scope,key,kind,payload):
        if self.role!='admin':raise PermissionError('Admin required')
        if scope not in ('all',*engine.SHEETS):raise PermissionError('Unknown synchronization scope')
        lease=self.gate.acquire((self.actor,'synthetic-session'),key,kind,{'scope':scope,**payload})
        try:yield lease
        finally:lease.release()
    def replay(self,lease):
        record=lease.record
        if record and record['state']=='completed':
            import edr_json_stream
            raw=b''.join(edr_json_stream.decompress(record['response'],record['raw_size']))
            return json.loads(raw)
        return None
    def save(self,lease,result):
        import edr_json_stream
        self.gate.save_chunks(lease,edr_json_stream.encode(result,ensure_ascii=False),200,{})
    @contextlib.contextmanager
    def audit_failure(self,scope,key,stamp):
        try:yield
        except Exception as error:
            with server.db() as con:
                marker='scope-experiment:'+key
                if not con.execute("SELECT 1 FROM supplier_edr_sync_log WHERE trigger=? AND status='completed'",(marker,)).fetchone():
                    con.execute('INSERT INTO supplier_edr_sync_log(started_at,finished_at,status,actor,trigger,error,details_json) VALUES(?,?,?,?,?,?,?)',
                        (stamp,stamp,'failed',self.actor,marker,str(error),text({'scope':scope,'failed':True})))
            raise
    def preview(self,scope,key=None,observe=None):
        key=key or self.gate.key()
        with self.operation(scope,key,'preview',{}) as lease:
            if lease.record['state']=='completed':
                import edr_json_stream
                for _ in edr_json_stream.decompress(lease.record['response'],lease.record['raw_size']):pass
                return dict(lease.record['compact_result'])
            source,dupes=load_source(self.book,scope)
            native=engine.build_preview if scope=='all' else scoped_planner(dupes)
            def capture(con,snapshot,**kw):
                result=native(con,snapshot,**kw)
                if observe:observe(result)
                return result
            # Native server response shaping/metrics/cards, without a policy fork.
            box=[source];del source
            with patch.object(server,'supplier_edr_source_snapshot',new=lambda:box.pop()),patch.object(engine,'build_preview',new=capture):
                response=server.supplier_edr_sync_preview()
            token=self.snapshots.put(response['suppliers'],self.owner(scope),'preview')
            response['snapshot_id']=token;response['experimental_scope']=scope
            response['duplicate_locations']=dupes
            result={'scope':scope,'source_fingerprint':response['source_fingerprint'],'state_digest':response['state_digest'],
                'snapshot_id':token,'summary':response['summary'],'key':key}
            self.save(lease,response)
            # Replay returns the same compact operation binding to the native
            # immutable snapshot; no new fetch/plan. Do not retain full response.
            lease.record['compact_result']=result
            return result
    def preview_replay(self,scope,key):
        # Reuse Coordinator's owner/payload checks; avoid decoding a huge HTTP
        # body only to retrieve its already-recorded binding.
        return self.preview(scope,key)
    def apply(self,scope,preview,key=None,stamp='2026-12-04T12:00:00+02:00',observe=None,fault=None):
        if preview['scope']!=scope:raise PermissionError('Preview scope mismatch')
        key=key or self.gate.key()
        payload={k:preview[k] for k in ('source_fingerprint','state_digest','snapshot_id')}
        with self.operation(scope,key,'apply',payload) as lease,self.audit_failure(scope,key,stamp):
            cached=self.replay(lease)
            if cached is not None:return cached
            source,duplicates=load_source(self.book,scope)
            if source['source_fingerprint']!=preview['source_fingerprint']:raise RuntimeError('Source changed after scoped Preview')
            source_fp=source['source_fingerprint']
            fn=engine.build_preview if scope=='all' else scoped_planner(duplicates)
            with server.db() as con:
                con.execute('BEGIN IMMEDIATE')
                marker='scope-experiment:'+key
                if con.execute('SELECT 1 FROM supplier_edr_sync_log WHERE trigger=?',(marker,)).fetchone():raise RuntimeError('Already committed operation')
                if fault:fault(con)
                with patch.object(engine,'build_preview',new=fn):
                    outcome=engine.apply(con,source,source['source_fingerprint'],confirmed=True,actor=self.actor,synced_at=stamp,
                        sandbox_mode=True,expected_state_digest=preview['state_digest'],**callback_functions(con))
                del source
                cards=review.decorate(outcome.pop('supplier_results'),actual=True,owned=True)
                con.execute('INSERT INTO supplier_edr_sync_log(started_at,finished_at,status,actor,trigger,source_fingerprint,details_json) VALUES(?,?,?,?,?,?,?)',
                    (stamp,stamp,'completed',self.actor,marker,source_fp,text({'scope':scope,**outcome})))
                if observe:observe(cards,outcome,con)
            # Commit precedes actual publication, exactly as the native worker.
            self.last={'scope':scope,'supplier_results':cards,'summary':outcome}
            try:token=self.snapshots.put(cards,self.owner(scope),'actual');export_error=None
            except review.SnapshotUnavailable as error:token=None;export_error=str(error)
            result={'scope':scope,'snapshot_id':token,'key':key,'summary':outcome,'export_error':export_error}
            self.save(lease,result);return result
    def export(self,scope,token,mode,path=None):
        if self.role!='admin':raise PermissionError('Admin required')
        with self.operation(scope,self.gate.key(),'xlsx',{'token':token,'mode':mode}) as lease:
            cards=self.snapshots.for_export(token,self.owner(scope),mode)
            if not cards:return {'empty':True,'suppliers':0,'bytes':0}
            raw=server.supplier_edr_preview_xlsx({'mode':mode,'suppliers':cards})
            if path:Path(path).write_bytes(raw)
            return {'empty':False,'suppliers':len(cards),'bytes':len(raw)}
    def retained(self):
        return {'snapshot_count':len(self.snapshots._items),'snapshot_bytes':sum(len(v[3]) for v in self.snapshots._items.values()),
                'receipt_count':len(self.gate.records),'receipt_bytes':sum(len(v.get('response',b'')) for v in self.gate.records.values()),
                'last_result_suppliers':len(self.last.get('supplier_results',[]))}
