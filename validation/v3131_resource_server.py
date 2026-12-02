"""CONTAINER TEST FIXTURE ONLY. Native HTTP handlers; synthetic DB and Google.

Never imported by PQM runtime. No real server.main(), schedulers or Google.
Fixture controls exist only in this separately launched isolated test process.
"""
import gc
import argparse
import json
import os
from pathlib import Path
import sys
import threading
import time
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))


def cgroup():
    if os.environ.get('PQM_RESOURCE_SMOKE') == '1':
        from validation.v313_resources import memory
        measured=memory()
        return {'time':time.time(),'current':None,'peak':None,'max':None,
                'swap_current':None,'swap_max':None,'events':{},'stat':{},
                'VmRSS':measured['rss'],'VmHWM':measured['os_peak_rss'],
                'scope':'SMOKE ONLY; no Linux cgroup measurement'}
    root=Path('/sys/fs/cgroup')
    def number(name):return int((root/name).read_text().strip())
    def pairs(name):return {k:int(v) for k,v in (line.split() for line in (root/name).read_text().splitlines())}
    status={k:int(v.split()[0])*1024 for k,v in (line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if line.startswith(('VmRSS:','VmHWM:')))}
    return {'time':time.time(),'current':number('memory.current'),'peak':number('memory.peak'),
            'max':number('memory.max'),'swap_current':number('memory.swap.current'),
            'swap_max':number('memory.swap.max'),'events':pairs('memory.events'),
            'stat':pairs('memory.stat'),**status}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args()
    if args.smoke:os.environ['PQM_RESOURCE_SMOKE']='1'
    elif os.environ.get('PQM_RESOURCE_SMOKE'):
        raise RuntimeError('Smoke environment forbidden without explicit --smoke')
    output=Path(os.environ['PQM_RESOURCE_OUTPUT']);output.mkdir(parents=True,exist_ok=True)
    temp=(output/'synthetic-data') if args.smoke else Path('/tmp/pqm-v3131-synthetic')
    temp.mkdir(exist_ok=True)
    os.environ['PQM_V311_TEMP']=str(temp)
    from validation import test_v313_exports as base
    import auth_access
    import edr_resource_slot as slot
    server,review=base.server,base.review
    con=base.reset();auth_access.migrate(con)
    con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at) VALUES(2,'Друга синтетична УО','УО',1,'fixture','fixture')")
    con.execute("INSERT INTO auth_users(username,password_hash,role,officer_id,active,created_at,updated_at,created_by) SELECT 'resource.officer.2',password_hash,'officer',2,1,'fixture','fixture','fixture' FROM auth_users WHERE username='fixture'")
    source_rows=[]
    warm_count,preview_count=(60,50) if args.smoke else (15603,15227)
    for i in range(warm_count):
        code=str(20000000+i)
        base.supplier(con,code,active=True,name='ПОТОЧНА ПОВНА НАЗВА')
        if i<preview_count:
            # Four field changes, with a sizeable realistic explanatory text.
            source_rows.append(base.row(code,name='НОВА ПОВНА НАЗВА',short='НОВА КОРОТКА',
                checked='2026-11-30T08:51:48+02:00',note=('Синтетична примітка '+str(i)+': ').ljust(1500,'x')))
    con.commit();con.close()
    source=base.snapshot(*source_rows)
    source_file=temp/'source.json'
    with source_file.open('w',encoding='utf-8') as stream:json.dump(source,stream,ensure_ascii=False)
    del source,source_rows;gc.collect()
    control={'hold':False,'fail_next':False,'source_reads':0,'heavy_active':0,'heavy_max':0}
    finish=threading.Event();finish.set();counter_lock=threading.Lock()
    def source_snapshot():
        control['source_reads']+=1
        with source_file.open(encoding='utf-8') as stream:return json.load(stream)
    original_preview=server.supplier_edr_sync_preview
    original_xlsx=server.supplier_edr_preview_xlsx
    original_worker=server.supplier_edr_sync_worker
    def measured(function):
        def run(*args,**kwargs):
            with counter_lock:
                control['heavy_active']+=1
                control['heavy_max']=max(control['heavy_max'],control['heavy_active'])
            try:
                if control['hold']:
                    if not finish.wait(300):raise TimeoutError('Synthetic held operation timeout')
                if control['fail_next']:
                    control['fail_next']=False;raise ValueError('Синтетична контрольована помилка')
                return function(*args,**kwargs)
            finally:
                with counter_lock:control['heavy_active']-=1
        return run
    for cookie,user in [('resource-admin','fixture'),('resource-officer','sandbox.officer'),('resource-officer-2','resource.officer.2')]:
        server.AUTH_SESSIONS[cookie]={'username':user,'expires_at':time.time()+7200,
            'last_seen':time.time(),'last_seen_persisted':time.time()}
    class FixtureHandler(server.Handler):
        def _fixture(self):
            path=self.path.split('?')[0]
            if not path.startswith('/__fixture/'):return False
            # Reachable only inside isolated Docker network / host-bound port.
            if path=='/__fixture/state':
                self.send_json({'memory':cgroup(),'control':control,'busy':slot.GATE.active is not None,
                    'epoch':slot.GATE.epoch,'state':{k:v for k,v in server.SUPPLIER_EDR_SYNC_STATE.items() if k in {'running','stage','last_result','error','processed'}},
                    'snapshot_bytes':sum(len(v[3]) for v in review.SNAPSHOTS._items.values()),
                    'receipt_bytes':sum(len(v.get('response',b'')) for v in slot.GATE.records.values())})
            elif path=='/__fixture/hold':
                control['hold']=True;finish.clear();self.send_json({'ok':True})
            elif path=='/__fixture/release':
                control['hold']=False;finish.set();self.send_json({'ok':True})
            elif path=='/__fixture/fail':
                control['fail_next']=True;self.send_json({'ok':True})
            elif path=='/__fixture/conflict':
                # Isolated synthetic DB ONLY, after the large native Apply.
                # Make the conflicts XLSX nonempty without reducing the size
                # of the preceding 5 full 15,227-supplier planned exports.
                with server.db() as connection:
                    connection.execute("UPDATE supplier_edr_profiles SET edr_checked_at='2026-11-30',full_name='Синтетичний конфлікт',short_name='' WHERE supplier_code='20000000'")
                self.send_json({'ok':True})
            elif path in {'/__fixture/heap','/__fixture/heap-counts'}:
                before=cgroup()
                # Diagnostics AFTER normal five cycles; not a product fix.
                counts={name:0 for name in ('Workbook','Worksheet','Cell')}
                for obj in gc.get_objects():
                    name=type(obj).__name__
                    if name in counts:counts[name]+=1
                if path=='/__fixture/heap-counts':
                    self.send_json({'before':before,'objects':counts,'gc_or_trim_performed':False})
                    return True
                collected=gc.collect();after_gc=cgroup()
                after_counts={name:0 for name in counts}
                for obj in gc.get_objects():
                    name=type(obj).__name__
                    if name in after_counts:after_counts[name]+=1
                import ctypes
                trim=None if args.smoke else ctypes.CDLL(None).malloc_trim(0)
                self.send_json({'before':before,'objects_before_gc':counts,'gc_collected':collected,
                                'objects_after_gc':after_counts,'after_gc':after_gc,
                                'malloc_trim_result':trim,'after_trim':cgroup()})
            else:self.send_json({'error':'unknown synthetic control'},404)
            return True
        def do_GET(self):
            if not self._fixture():super().do_GET()
    with patch.object(server,'SANDBOX_MODE',True),patch.object(server,'SAFE_MODE',True), \
         patch.object(server,'AUTH_ENABLED',True),patch.object(server,'google_edr_effective_enabled',return_value=True), \
         patch.object(server,'sandbox_runtime',SimpleNamespace(attest_internal_target=lambda path,**kw:path),create=True), \
         patch.object(server,'supplier_edr_source_snapshot',side_effect=source_snapshot), \
         patch.object(server,'supplier_edr_sync_preview',side_effect=measured(original_preview)), \
         patch.object(server,'supplier_edr_preview_xlsx',side_effect=measured(original_xlsx)), \
         patch.object(server,'supplier_edr_sync_worker',side_effect=measured(original_worker)):
        warm=server.list_edr_monitoring({})
        assert warm['total']==warm_count,warm['total']
        initial=cgroup()
        if not args.smoke:
            # Kernel counters may align to pages. Never accept an effective
            # ceiling ABOVE the approved 2,000,000,000-byte budget.
            page=os.sysconf('SC_PAGE_SIZE')
            assert 2000000000-page < initial['max'] <= 2000000000 and initial['swap_max']==0,initial
        assert initial['events'].get('oom',0)==0 and initial['events'].get('oom_kill',0)==0,initial
        stop=threading.Event()
        def sample():
            with (output/'cgroup-samples.jsonl').open('w',encoding='utf-8') as stream:
                while not stop.is_set():
                    stream.write(json.dumps(cgroup())+'\n');stream.flush();stop.wait(.05)
        thread=threading.Thread(target=sample,daemon=True);thread.start()
        (output/'server-ready.json').write_text(json.dumps({'pid':os.getpid(),'warm_suppliers':warm_count,'preview_suppliers':preview_count,'memory':initial,'auth_cookie':server.AUTH_COOKIE,'smoke_only':args.smoke}),encoding='utf-8')
        try:ThreadingHTTPServer(('127.0.0.1' if args.smoke else '0.0.0.0',18081),FixtureHandler).serve_forever()
        finally:stop.set();thread.join(2)


if __name__=='__main__':main()
