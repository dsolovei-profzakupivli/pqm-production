"""Host-side load generator: its large response buffers are OUTSIDE 2GB server cgroup."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import statistics
import threading
import time
import urllib.error
import urllib.request
import uuid
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation import v3132_evidence as evidence


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--origin',default='http://127.0.0.1:18081');parser.add_argument('--output',required=True,type=Path);parser.add_argument('--smoke',action='store_true');parser.add_argument('--group',choices=['A','B','C_conflicts','C_actual'],required=True)
    parser.add_argument('--diagnostics',action='store_true');parser.add_argument('--diagnostic-cycles',type=int,default=20)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    if args.diagnostics and not 1<=args.diagnostic_cycles<=20:parser.error('diagnostic cycles must be 1..20')
    cycles=args.diagnostic_cycles if args.diagnostics else 5
    last_call=threading.local()
    pause_condition=threading.Condition();ordinary_running=[0];paused=[False]
    identity=json.loads((args.output/'resource-context.json').read_text())
    client_clock=evidence.process(__import__('os').getpid(),self_process=True,smoke=args.smoke)
    assert client_clock['time_ns']==identity['time_ns'] and client_clock['boot_id']==identity['boot_id']
    origin=args.origin;events=[];ordinary=[];stop=threading.Event();errors=[];phase=['initial']
    def completion(request_id,worker=False):
        deadline=time.monotonic()+30
        while True:
            req=urllib.request.Request(origin+'/__fixture/completion?request_id='+request_id,
                headers={'X-PQM-Test-Request':uuid.uuid4().hex})
            with urllib.request.urlopen(req,timeout=10) as response:
                provenance=json.loads(base64.urlsafe_b64decode(response.headers['X-PQM-Test-Evidence']))
                assert provenance['identity_id']==identity['id']
                result=json.loads(response.read())
            assert result['identity_id']==identity['id']
            record=result['completion']
            if record and record['request_end_ns'] is not None and (not worker or record['worker_end_ns'] is not None):
                return {'record':record,'observed_ns':time.monotonic_ns(),'provenance':provenance}
            if time.monotonic()>deadline:raise AssertionError('server completion timeout: '+request_id)
            time.sleep(.01)
    def request(path,payload=None,key=None,officer=False):
        if args.diagnostics and payload is not None and path.startswith('/api/supplier-edr-sync') and (args.output/'diagnostic-stop.json').exists():
            raise RuntimeError('diagnostic safety stop; no next heavy operation')
        if args.diagnostics and not args.smoke and payload is not None and path.startswith('/api/supplier-edr-sync'):
            from validation.v3132_diagnostic_contract import heartbeat_watchdog
            try:heartbeat_watchdog(args.output,identity)
            except Exception as exc:
                __import__('validation.v3132_diagnostic_guard',fromlist=['stop_request']).stop_request(args.output,identity,str(exc))
                raise RuntimeError('diagnostic watchdog lost before next heavy operation') from exc
        cookie='resource-officer-2' if officer==2 else 'resource-officer' if officer else 'resource-admin'
        # Cookie name comes from the actual fixture report (no real credentials).
        request_id=uuid.uuid4().hex
        headers={'Cookie':cookie_name+'='+cookie,'X-PQM-Test-Request':request_id}
        if key:headers['Idempotency-Key']=key
        raw=None if payload is None else json.dumps(payload).encode()
        if raw is not None:headers['Content-Type']='application/json'
        req=urllib.request.Request(origin+path,data=raw,headers=headers)
        started_ns=time.monotonic_ns();started=time.perf_counter()
        try:response=urllib.request.urlopen(req,timeout=600)
        except urllib.error.HTTPError as exc:response=exc
        with response:
            body=response.read();status=response.status
            provenance=json.loads(base64.urlsafe_b64decode(response.headers['X-PQM-Test-Evidence']))
            assert provenance['identity_id']==identity['id'] and response.headers['X-PQM-Test-Request']==request_id
        last_call.value={'identity_id':identity['id'],'request_id':request_id,'received_request_id':response.headers['X-PQM-Test-Request'],'method':'POST' if payload is not None else 'GET',
            'path':path,'status':status,'operation_key':key,'request_data':payload,'provenance':provenance,
            'started_ns':started_ns,'finished_ns':time.monotonic_ns(),'body_bytes':len(body),'body_sha256':hashlib.sha256(body).hexdigest()}
        if payload is not None and path.startswith('/api/supplier-edr-sync'):
            last_call.value['completion']=completion(request_id)
        return status,body,round((time.perf_counter()-started)*1000,3)
    cookie_name='pqm_session'
    # Test constant supplied by fixture, not a guessed production cookie.
    ready=json.loads((args.output/'server-ready.json').read_text());cookie_name=ready['auth_cookie']
    assert ready['smoke_only']==args.smoke
    assert ready['diagnostics_enabled']==args.diagnostics
    if not args.smoke:
        assert ready['warm_suppliers']>=15603 and ready['preview_suppliers']>=15227
    def state():
        status,raw,_=request('/__fixture/state');assert status==200
        return json.loads(raw)
    epoch=state()['epoch']
    def key():return f'{epoch}:{int(time.time())}:{uuid.uuid4().hex}'
    def mark(name,**extra):
        start_ns=time.monotonic_ns()
        item={'identity_id':identity['id'],'name':name,'time':time.time(),**extra,'server':state(),'started_ns':start_ns,'finished_ns':time.monotonic_ns()};events.append(item)
        (args.output/'scenarios.json').write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding='utf-8')
    def users(identity):
        page=1
        while not stop.is_set():
            with pause_condition:
                while paused[0] and not stop.is_set():pause_condition.wait(.1)
                if stop.is_set():break
                ordinary_running[0]+=1
            path=f'/api/edr-monitoring?page={page}&size=100';page=page%5+1
            try:
                started=time.time();phase_start=phase[0]
                status,body,elapsed=request(path,officer=identity)
                ordinary.append({'user':identity,'registry_total':json.loads(body).get('total'),'path':path,'status':status,'ms':elapsed,'bytes':len(body),'phase':phase_start,'started':started,'http':last_call.value})
                if status!=200:errors.append(f'ordinary HTTP {status}')
                started=time.time();phase_start=phase[0]
                status,body,elapsed=request('/api/health',officer=identity)
                ordinary.append({'user':identity,'path':'/api/health','status':status,'ms':elapsed,'bytes':len(body),'phase':phase_start,'started':started,'http':last_call.value})
                if status!=200:errors.append(f'health HTTP {status}')
            except Exception as exc:errors.append(repr(exc))
            finally:
                with pause_condition:
                    ordinary_running[0]-=1;pause_condition.notify_all()
            stop.wait(.05 if args.smoke else .5)
    threads=[threading.Thread(target=users,args=(identity,),daemon=True) for identity in (1,2)]
    for thread in threads:thread.start()
    assert ready['group']==args.group
    diagnostic_points=[]
    def diagnostic_point(label):
        if not args.diagnostics:return
        if (args.output/'diagnostic-stop.json').exists():raise RuntimeError('diagnostic safety stop requested')
        by_name={e['name']:e for e in events}
        names=[label+('_preview' if label.startswith('cycle_') else '_xlsx')]
        if label+'_conflicts' in by_name:names.append(label+'_conflicts')
        owners=[by_name[n][k]['request_id'] for n in names for k in ('http','replay_http') if k in by_name[n]]
        def point(quiet):
            suffix='_quiet' if quiet else '_parallel'
            path='/__fixture/diagnostic?label='+label+suffix+'&owners='+','.join(owners)+'&background='+('0' if quiet else '1')+'&quiet='+('1' if quiet else '0')
            status,raw,_=request(path);assert status==200
            data=json.loads(raw)
            diagnostic_points.append({'label':label+suffix,'checkpoint_id':data['checkpoint_id'],'http':last_call.value.copy()})
            (args.output/'diagnostic-points.json').write_text(json.dumps({'identity_id':identity['id'],'points':diagnostic_points}))
            return data
        parallel=point(False)
        with pause_condition:
            paused[0]=True
            if not pause_condition.wait_for(lambda:ordinary_running[0]==0,timeout=180):raise RuntimeError('ordinary drain timeout')
        try:
            for _ in range(1000):
                status,raw,_=request('/__fixture/completion?request_id=drain');activity=json.loads(raw)['activity']
                if activity=={'requests':0,'workers':0}:break
                time.sleep(.01)
            else:raise RuntimeError('server drain timeout')
            quiet=point(True)
            if not args.smoke and any(p['before']['peak']>1600000000 or p['before']['current']>1600000000 for p in (parallel,quiet)):
                __import__('validation.v3132_diagnostic_guard',fromlist=['stop_request']).stop_request(args.output,identity,'diagnostic memory safety threshold at '+label,'SAFETY_STOP')
                raise RuntimeError('diagnostic memory safety stop; cycles incomplete')
        finally:
            with pause_condition:paused[0]=False;pause_condition.notify_all()
    def preview(label):
        phase[0]=label
        operation_started_ns=time.monotonic_ns()
        status,raw,elapsed=request('/api/supplier-edr-sync/preview',{},key())
        assert status==200,(status,raw[:1000])
        operation_http=last_call.value.copy()
        data=json.loads(raw)
        assert len(data['suppliers'])==ready['preview_suppliers'] and data['details_complete']
        if label=='initial_preview':
            assert data['summary']['conflicts_unique_suppliers']==ready['expected_conflicts'],data['summary']
            if args.group=='B':
                assert data['summary']['business_change_suppliers']==ready['expected_business'],data['summary']
                assert data['summary']['no_business_change_suppliers']>ready['preview_suppliers']//2
        selected={k:data[k] for k in ('export_snapshot_id','source_fingerprint','state_digest')}
        expected_actual=sum(any(d.get('action') in {'update','clear','restore_current_manager','accept_google_pair'}
                            for d in c.get('changes',[])) for c in data['suppliers'] if c.get('ready_to_apply'))
        if int(data['summary'].get('eligible',0))<1:expected_actual=0
        count=len(data['suppliers']);complete=data['details_complete'];summary=data['summary'].copy()
        del data,raw
        mark(label,operation_started_ns=operation_started_ns,http=operation_http,source_fingerprint=selected['source_fingerprint'],state_digest=selected['state_digest'],snapshot_id=selected['export_snapshot_id'],suppliers=count,details_complete=complete,summary=summary,elapsed_ms=elapsed,expected_actual_suppliers=expected_actual)
        return selected,expected_actual
    def xlsx(token,mode,label,expected):
        import zipfile
        from io import BytesIO
        from xml.etree.ElementTree import iterparse
        phase[0]=label
        operation_started_ns=time.monotonic_ns()
        payload={'snapshot_id':token,'mode':mode,'category':'all','search':''};operation=key()
        status,raw,elapsed=request('/api/supplier-edr-sync/conflicts.xlsx',payload,operation)
        first_http=last_call.value.copy()
        assert status==200 and raw[:2]==b'PK',(status,raw[:500])
        rows=[]
        with zipfile.ZipFile(BytesIO(raw)) as workbook:
            for name in ('xl/worksheets/sheet1.xml','xl/worksheets/sheet2.xml'):
                count=0
                with workbook.open(name) as sheet:
                    for _,element in iterparse(sheet,events=('end',)):
                        if element.tag.endswith('}row'):count+=1;element.clear()
                rows.append(count)
        assert rows[0]==expected+1,(label,rows,expected)
        assert rows[1]>expected,(label,rows)
        digest=hashlib.sha256(raw).hexdigest();size=len(raw);del raw
        status,replay,_=request('/api/supplier-edr-sync/conflicts.xlsx',payload,operation)
        assert status==200 and hashlib.sha256(replay).hexdigest()==digest
        del replay
        mark(label,operation_started_ns=operation_started_ns,http=first_http,replay_http=last_call.value.copy(),elapsed_ms=elapsed,xlsx_bytes=size,worksheet_rows=rows)
    def apply(data):
        operation_started_ns=time.monotonic_ns()
        phase[0]='native_apply'
        payload={'confirmed':True,'source_fingerprint':data['source_fingerprint'],'state_digest':data['state_digest']}
        request('/__fixture/hold')
        operation=key();status,raw,elapsed=request('/api/supplier-edr-sync',payload,operation)
        admission=last_call.value.copy()
        assert status==202,(status,raw[:1000])
        # Retry can never perform another write, even after completion.
        assert request('/api/supplier-edr-sync',payload,operation)[0]==409
        duplicate=last_call.value.copy()
        assert state()['busy']
        assert request('/api/supplier-edr-sync/preview',{},key())[0]==409
        busy_http_results=[last_call.value.copy()]
        assert request('/api/supplier-edr-sync/conflicts.xlsx',{'snapshot_id':data['export_snapshot_id'],'mode':'conflicts'},key())[0]==409
        busy_http_results.append(last_call.value.copy())
        request('/__fixture/release')
        for _ in range(600):
            current=state()
            if not current['busy'] and not current['state'].get('running'):break
            time.sleep(1)
        else:raise AssertionError('Apply timeout')
        assert current['state']['last_result']=='completed',current
        status,raw,_=request('/api/supplier-edr-sync-status');assert status==200
        actual=json.loads(raw)['state']['export_snapshot_id'];assert actual
        worker_completion=completion(admission['request_id'],worker=True)
        mark('apply_completed',worker_completion=worker_completion,operation_started_ns=operation_started_ns,busy_http_results=busy_http_results,actual_snapshot_id=actual,http=admission,duplicate_http=duplicate,status_http=last_call.value.copy(),completion=current['state'].copy(),ack_ms=elapsed)
        return actual
    success=False
    try:
        mark('before_operations')
        data,expected_actual=preview('initial_preview')
        if args.group=='A':
            for cycle in range(cycles):
                data,expected_actual=preview('cycle_'+str(cycle+1)+'_preview')
                time.sleep(1);mark('cycle_'+str(cycle+1)+'_idle');diagnostic_point('cycle_'+str(cycle+1))
            apply(data)
            preview('control_preview_after_apply')
        else:
            # Five Preview/export cycles before Apply. Conflict-free C_actual
            # has no pre-Apply XLSX by design; it stresses actual exports below.
            for cycle in range(cycles):
                data,expected_actual=preview('cycle_'+str(cycle+1)+'_preview')
                if ready['expected_conflicts']:
                    xlsx(data['export_snapshot_id'],'conflicts','cycle_'+str(cycle+1)+'_conflicts',ready['expected_conflicts'])
                time.sleep(1);mark('cycle_'+str(cycle+1)+'_idle');diagnostic_point('cycle_'+str(cycle+1))
            if expected_actual:
                actual=apply(data)
                # Repeat exports of this same committed run, without another Apply.
                for cycle in range(cycles):
                    xlsx(actual,'actual','actual_'+str(cycle+1)+'_xlsx',expected_actual)
                    time.sleep(1);mark('actual_'+str(cycle+1)+'_idle');diagnostic_point('actual_'+str(cycle+1))
            else:
                assert args.group=='C_conflicts'
                payload={'confirmed':True,'source_fingerprint':data['source_fingerprint'],'state_digest':data['state_digest']}
                blocked,body,_=request('/api/supplier-edr-sync',payload,key())
                assert blocked==409 and 'Немає готових' in json.loads(body)['error'],body
                mark('all_conflicts_apply_correctly_blocked',http=last_call.value.copy(),reason=json.loads(body)['error'])
            preview('control_preview_after_apply')
        # Shared slot concurrency/error probes without introducing XLSX in A.
        assert request('/__fixture/hold')[0]==200
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=5) as pool:
            held=pool.submit(preview,'held_preview')
            for _ in range(200):
                if state()['busy']:break
                time.sleep(.05)
            else:raise AssertionError('held slot not acquired')
            def reject(_):
                assert request('/api/supplier-edr-sync/preview',{},key())[0]==409
                return last_call.value.copy()
            rejected=list(pool.map(reject,range(4)))
            mark('concurrent_rejections',http_results=rejected)
            request('/__fixture/release');held.result(timeout=600)
        request('/__fixture/fail')
        assert request('/api/supplier-edr-sync/preview',{},key())[0]==409
        fault=last_call.value.copy()
        assert not state()['busy']
        mark('error_released',http=fault)
        preview('recovery_preview')
        final=state();mark('final')
        assert final['control']['heavy_max']==1 and not final['busy']
        assert final['snapshot_bytes']<=128*1024*1024 and final['receipt_bytes']<=8*1024*1024
        assert all(final['memory']['events'].get(k,0)==0 for k in ('oom','oom_kill','oom_group_kill'))
        if not args.smoke and not args.diagnostics:
            idle=[e['server']['memory'] for e in events if e['name'] in ('cycle_3_idle','cycle_4_idle','cycle_5_idle')]
            growth={k:idle[-1][k]-idle[0][k] for k in ('current','VmRSS')}
            assert all(v<=64*1024*1024 for v in growth.values()),growth
            actual_idle=[e['server']['memory'] for e in events if e['name'] in ('actual_3_idle','actual_4_idle','actual_5_idle')]
            if actual_idle:
                assert all(actual_idle[-1][k]-actual_idle[0][k]<=64*1024*1024 for k in ('current','VmRSS'))
            assert final['memory']['max']-final['memory']['peak']>=400000000,final
        success=True
    finally:
        try:request('/__fixture/release')
        except Exception as exc:errors.append('cleanup: '+repr(exc))
        stop.set()
        for thread in threads:thread.join(605)
        if any(thread.is_alive() for thread in threads):errors.append('ordinary client thread did not finish')
        try:
            for _ in range(1000):
                _,raw,_=request('/__fixture/completion?request_id=final_drain')
                if json.loads(raw)['activity']=={'requests':0,'workers':0}:break
                time.sleep(.01)
            else:errors.append('server requests/workers did not drain')
        except Exception as exc:errors.append('final drain: '+repr(exc))
        success=success and not (args.diagnostics and (args.output/'diagnostic-stop.json').exists()) and not errors and {1,2}.issubset({item['user'] for item in ordinary})
        stats={}
        for path in ('/api/edr-monitoring','/api/health'):
            values=sorted(i['ms'] for i in ordinary if i['path'].startswith(path))
            stats[path]={'requests':len(values),'p50_ms':statistics.median(values) if values else None,
                'p95_ms':values[min(len(values)-1,int(len(values)*.95))] if values else None,'max_ms':max(values,default=None)}
        (args.output/'ordinary-requests.json').write_text(json.dumps({'identity_id':identity['id'],'client_clock':client_clock,'summary':stats,'errors':errors,'requests':ordinary},indent=2))
        (args.output/'client-result.json').write_text(json.dumps({'identity_id':identity['id'],'client_clock':client_clock,'success':success,'group':args.group,'ordinary':stats,
            'required_memory_limit':2000000000,'swap_max':0,'reserve_bytes':400000000,
            'smoke_only':args.smoke,'finished_at':time.time(),'finished_ns':time.monotonic_ns(),
            'linux_resource_acceptance':False,'diagnostic_only':args.diagnostics,'requested_cycles':cycles,'completed_preview_cycles':sum(e['name'].startswith('cycle_') and e['name'].endswith('_preview') for e in events),'diagnostic_completed':bool(args.diagnostics and success),'final_verdict':'DIAGNOSTIC_ONLY' if args.diagnostics else 'PENDING_EXTERNAL_GATE'},indent=2))
    return 0 if success else 1

if __name__=='__main__':raise SystemExit(main())
