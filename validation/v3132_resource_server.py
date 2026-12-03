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
from validation.v3131_instrumentation import measured as instrument


from validation import v3132_evidence as evidence


def cgroup():
    return evidence.sample(evidence.CONTEXT,'server')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--smoke',action='store_true');parser.add_argument('--group',choices=['A','B','C_conflicts','C_actual'],required=True)
    parser.add_argument('--diagnostics',action='store_true');parser.add_argument('--census',action='store_true')
    args=parser.parse_args()
    if args.census and not args.diagnostics:parser.error('--census requires --diagnostics')
    if args.smoke:os.environ['PQM_RESOURCE_SMOKE']='1'
    elif os.environ.get('PQM_RESOURCE_SMOKE'):
        raise RuntimeError('Smoke environment forbidden without explicit --smoke')
    output=Path(os.environ['PQM_RESOURCE_OUTPUT']);output.mkdir(parents=True,exist_ok=True)
    if args.smoke:
        (output/'smoke-process.json').write_text(json.dumps(evidence.process(os.getpid(),smoke=True)))
    context=evidence.load_context(output)
    if context['scenario']!=args.group or (context['mode']=='smoke')!=args.smoke:
        raise ValueError('fixture identity/scenario mismatch')
    temp=(output/'synthetic-data') if args.smoke else Path('/tmp/pqm-v3132-synthetic')
    temp.mkdir(exist_ok=True)
    os.environ['PQM_V311_TEMP']=str(temp)
    from validation import test_v313_exports as base
    import auth_access
    import edr_resource_slot as slot
    from validation.v3132_phases import phases
    from validation.v3132_diagnostics import diagnostic_context
    server,review=base.server,base.review
    con=base.reset();auth_access.migrate(con)
    con.execute("INSERT INTO authorized_officers(id,full_name,role,active,created_at,updated_at) VALUES(2,'Друга синтетична УО','УО',1,'fixture','fixture')")
    con.execute("INSERT INTO auth_users(username,password_hash,role,officer_id,active,created_at,updated_at,created_by) SELECT 'resource.officer.2',password_hash,'officer',2,1,'fixture','fixture','fixture' FROM auth_users WHERE username='fixture'")
    source_rows=[]
    warm_count,preview_count=(60,50) if args.smoke else (15603,15227)
    conflict_count = (4 if args.smoke else 332) if args.group=='B' else preview_count if args.group=='C_conflicts' else 0
    business_count = (12 if args.smoke else 1192) if args.group=='B' else preview_count
    partial_count = conflict_count//2 if args.group=='B' else 0
    checked='2026-11-30T08:51:48+02:00'
    for i in range(warm_count):
        code=str(20000000+i)
        note=('Синтетична примітка '+str(i)+': ').ljust(1500,'x')
        base.supplier(con,code,active=True,name='ПОТОЧНА ПОВНА НАЗВА',checked=checked)
        short='' if i<partial_count or args.group=='C_conflicts' else 'ПОТОЧНА КОРОТКА'
        con.execute('UPDATE supplier_edr_profiles SET short_name=?,edr_notes=? WHERE supplier_code=?',(short,note,code))
        if i<preview_count:
            conflict=i<conflict_count
            changed=(i<partial_count or conflict_count<=i<conflict_count+business_count-partial_count) if args.group=='B' else args.group!='C_conflicts'
            name='КОНФЛІКТНА ПОВНА' if conflict else 'НОВА ПОВНА НАЗВА' if changed else 'ПОТОЧНА ПОВНА НАЗВА'
            source_rows.append(base.row(code,name=name,short='ПОТОЧНА КОРОТКА',
                checked='2026-12-01T08:51:48+02:00' if changed and not conflict else checked,note=note))
    con.commit();con.close()
    # Native reader and normalization are exercised; only the remote transport
    # is replaced by local synthetic Google Grid files. No real OAuth or network.
    import edr_json_stream
    from urllib.parse import urlparse,parse_qs
    grid_files={}
    for tab,rows in [('ЮО',[list(base.sync.HEADERS),*source_rows]),('ФОП',[list(base.sync.HEADERS)])]:
        grid={'properties':{'timeZone':'Europe/Kyiv'},'sheets':[{'properties':{'title':tab},
            'data':[{'startRow':0,'startColumn':0,'rowData':[{'values':[
                {'effectiveValue':{'stringValue':str(value)},'formattedValue':str(value)} for value in row]} for row in rows]}]}]}
        path=temp/('grid-legal.json' if tab=='ЮО' else 'grid-person.json')
        with path.open('wb') as handle:
            for part in edr_json_stream.encode(grid,ensure_ascii=False):handle.write(part)
        grid_files[tab]=path
        del grid,rows
    del source_rows;gc.collect()
    control={'hold':False,'fail_next':False,'source_reads':0,'heavy_active':0,'heavy_max':0}
    finish=threading.Event();finish.set();counter_lock=threading.Lock()
    native_source=server.supplier_edr_source_snapshot
    def source_snapshot():
        control['source_reads']+=1
        return native_source()
    def google_open(request,timeout):
        url=urlparse(request.full_url)
        if url.netloc!='sheets.googleapis.com' or '/synthetic-grid' not in url.path:
            raise AssertionError('Only synthetic Google transport is allowed')
        query=parse_qs(url.query);ranges=query.get('ranges',[])
        tab=next((tab for tab in grid_files if ranges==[f"'{tab}'!A:O"]),None)
        if tab is None:raise AssertionError('Unknown fixture range')
        return grid_files[tab].open('rb')
    original_preview=server.supplier_edr_sync_preview
    original_xlsx=server.supplier_edr_preview_xlsx
    original_worker=server.supplier_edr_sync_worker
    def measured(function):
        return instrument(function, control, finish, counter_lock)
    for cookie,user in [('resource-admin','fixture'),('resource-officer','sandbox.officer'),('resource-officer-2','resource.officer.2')]:
        server.AUTH_SESSIONS[cookie]={'username':user,'expires_at':time.time()+7200,
            'last_seen':time.time(),'last_seen_persisted':time.time()}
    class FixtureHandler(server.Handler):
        def end_headers(self):
            self.send_header('X-PQM-Test-Evidence',evidence.http_header())
            self.send_header('X-PQM-Test-Request',self.headers.get('X-PQM-Test-Request',''))
            super().end_headers()
        def _fixture(self):
            path=self.path.split('?')[0]
            if not path.startswith('/__fixture/'):return False
            # Reachable only inside isolated Docker network / host-bound port.
            if path=='/__fixture/diagnostic':
                if diagnostics is None:raise ValueError('diagnostics not enabled')
                query=parse_qs(self.path.partition('?')[2]);label=query.get('label',[''])[0]
                if not __import__('re').fullmatch('[a-zA-Z0-9_]{1,80}',label):raise ValueError('invalid diagnostic label')
                match=__import__('re').fullmatch('((?:cycle|actual)_[1-9][0-9]*)_(parallel|quiet)',label)
                if not match:raise ValueError('checkpoint requires a cycle/phase label')
                quiet=match[2]=='quiet';background=query.get('background',[''])[0]
                if background!=('0' if quiet else '1'):raise ValueError('checkpoint background mode mismatch')
                owners=query.get('owners',[''])[0].split(',')
                if not owners or any(not __import__('re').fullmatch('[0-9a-f]{32}',rid) for rid in owners):raise ValueError('checkpoint requires actual operation owners')
                for rid in owners:
                    record=lifecycle.receipt(rid)
                    if not record or record['request_end_ns'] is None or (record['worker_expected'] and record['worker_end_ns'] is None):raise ValueError('checkpoint before administrative completion')
                self.send_json(diagnostics.checkpoint(label,quiet=quiet,cycle_id=match[1],operation_request_ids=owners,background_enabled=not quiet))
            elif path=='/__fixture/completion':
                rid=parse_qs(self.path.partition('?')[2]).get('request_id',[''])[0]
                self.send_json({'identity_id':context['id'],'completion':lifecycle.receipt(rid),'activity':lifecycle.activity()})
            elif path=='/__fixture/state':
                self.send_json({'identity_id':context['id'],'memory':cgroup(),'control':control,'busy':slot.GATE.active is not None,
                    'epoch':slot.GATE.epoch,'state':{k:v for k,v in server.SUPPLIER_EDR_SYNC_STATE.items() if k in {'running','stage','last_result','error','processed'}},
                    'snapshot_bytes':sum(len(v[3]) for v in review.SNAPSHOTS._items.values()),
                    'receipt_bytes':sum(len(v.get('response',b'')) for v in slot.GATE.records.values())})
            elif path=='/__fixture/seal':
                if slot.GATE.active is not None or server.SUPPLIER_EDR_SYNC_STATE.get('running'):
                    raise ValueError('Cannot seal an active workload')
                stop.set();thread.join(2)
                if thread.is_alive() or sampling['error'] is not None or not sampling['stopped']:
                    raise ValueError('Internal sampler did not complete successfully')
                sealed={'internal_sampler_stopped':sampling['stopped'],'internal_sampler_error':sampling['error'],'internal_samples':sampling['count'],'identity_id':context['id'],'sealed_ns':time.monotonic_ns(),'busy':False,'memory':cgroup()}
                (output/'server-sealed.json').write_text(json.dumps(sealed))
                self.send_json(sealed)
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
            else:self.send_json({'error':'unknown synthetic control'},404)
            return True
        def do_GET(self):
            if not self._fixture():super().do_GET()
    with patch.object(server,'SANDBOX_MODE',True),patch.object(server,'SAFE_MODE',True), \
         patch.object(server,'AUTH_ENABLED',True),patch.object(server,'google_edr_effective_enabled',return_value=True), \
         patch.object(server,'sandbox_runtime',SimpleNamespace(attest_internal_target=lambda path,**kw:path,
             SANDBOX_EDR_SPREADSHEET_ID='synthetic-grid',google_open=google_open),create=True), \
         patch.object(server,'SUPPLIER_EDR_SHEET_ID','synthetic-grid'), \
         patch.object(server,'_google_access_token',return_value='synthetic-only'), \
         patch.object(server,'supplier_edr_source_snapshot',new=source_snapshot), \
         patch.object(server,'supplier_edr_sync_preview',new=measured(original_preview)), \
         patch.object(server,'supplier_edr_preview_xlsx',new=measured(original_xlsx)), \
         patch.object(server,'supplier_edr_sync_worker',new=measured(original_worker)), \
         phases(server,base.sync,review,output,cgroup) as lifecycle, \
         diagnostic_context(args.diagnostics,output,context['id'],cgroup,server,review,slot.GATE,lifecycle,census=args.census) as diagnostics:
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
        sampling={'error':None,'count':0,'stopped':False}
        def sample():
            try:
                with (output/'cgroup-samples.jsonl').open('w',encoding='utf-8') as stream:
                    while not stop.is_set():
                        stream.write(json.dumps(cgroup())+'\n');stream.flush();sampling['count']+=1;stop.wait(.05)
            except Exception as exc:
                sampling['error']=repr(exc)
                raise
            finally:
                sampling['stopped']=stop.is_set() and sampling['error'] is None
        thread=threading.Thread(target=sample,daemon=True);thread.start()
        (output/'server-ready.json').write_text(json.dumps({'identity_id':context['id'],'epoch':slot.GATE.epoch,'pid':os.getpid(),'warm_suppliers':warm_count,'preview_suppliers':preview_count,'memory':initial,'auth_cookie':server.AUTH_COOKIE,'diagnostics_enabled':args.diagnostics,'smoke_only':args.smoke,'group':args.group,'source_mode':'native_grid','expected_conflicts':conflict_count,'expected_business':business_count}),encoding='utf-8')
        try:ThreadingHTTPServer(('127.0.0.1' if args.smoke else '0.0.0.0',18081),FixtureHandler).serve_forever()
        finally:stop.set();thread.join(2)


if __name__=='__main__':main()
