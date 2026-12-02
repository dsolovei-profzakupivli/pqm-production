"""Host-side load generator: its large response buffers are OUTSIDE 2GB server cgroup."""
import argparse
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


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--origin',default='http://127.0.0.1:18081');parser.add_argument('--output',required=True,type=Path);parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    origin=args.origin;events=[];ordinary=[];stop=threading.Event();errors=[];phase=['initial']
    def request(path,payload=None,key=None,officer=False):
        cookie='resource-officer-2' if officer==2 else 'resource-officer' if officer else 'resource-admin'
        # Cookie name comes from the actual fixture report (no real credentials).
        headers={'Cookie':cookie_name+'='+cookie}
        if key:headers['Idempotency-Key']=key
        raw=None if payload is None else json.dumps(payload).encode()
        if raw is not None:headers['Content-Type']='application/json'
        req=urllib.request.Request(origin+path,data=raw,headers=headers)
        started=time.perf_counter()
        try:response=urllib.request.urlopen(req,timeout=600)
        except urllib.error.HTTPError as exc:response=exc
        with response:body=response.read();status=response.status
        return status,body,round((time.perf_counter()-started)*1000,3)
    cookie_name='pqm_session'
    # Test constant supplied by fixture, not a guessed production cookie.
    ready=json.loads((args.output/'server-ready.json').read_text());cookie_name=ready['auth_cookie']
    assert ready['smoke_only']==args.smoke
    if not args.smoke:
        assert ready['warm_suppliers']>=15603 and ready['preview_suppliers']>=15227
    def state():
        status,raw,_=request('/__fixture/state');assert status==200
        return json.loads(raw)
    epoch=state()['epoch']
    def key():return f'{epoch}:{int(time.time())}:{uuid.uuid4().hex}'
    def mark(name,**extra):
        item={'name':name,'time':time.time(),**extra,'server':state()};events.append(item)
        (args.output/'scenarios.json').write_text(json.dumps(events,ensure_ascii=False,indent=2),encoding='utf-8')
    def users(identity):
        page=1
        while not stop.is_set():
            path=f'/api/edr-monitoring?page={page}&size=100';page=page%5+1
            try:
                started=time.time();phase_start=phase[0]
                status,body,elapsed=request(path,officer=identity)
                ordinary.append({'user':identity,'path':path,'status':status,'ms':elapsed,'bytes':len(body),'phase':phase_start,'started':started})
                if status!=200:errors.append(f'ordinary HTTP {status}')
                started=time.time();phase_start=phase[0]
                status,body,elapsed=request('/api/health',officer=identity)
                ordinary.append({'user':identity,'path':'/api/health','status':status,'ms':elapsed,'bytes':len(body),'phase':phase_start,'started':started})
                if status!=200:errors.append(f'health HTTP {status}')
            except Exception as exc:errors.append(repr(exc))
            stop.wait(.5)
    threads=[threading.Thread(target=users,args=(identity,),daemon=True) for identity in (1,2)]
    for thread in threads:thread.start()
    def preview(label,min_details=None):
        phase[0]=label
        op=key();status,raw,elapsed=request('/api/supplier-edr-sync/preview',{},op)
        assert status==200,(status,raw[:1000])
        data=json.loads(raw)
        minimum=4*ready['preview_suppliers'] if min_details is None else min_details
        assert len(data['suppliers'])==ready['preview_suppliers'] and data['details_total']>=minimum
        digest=hashlib.sha256(raw).hexdigest()
        result={name:data[name] for name in ('export_snapshot_id','source_fingerprint','state_digest')}
        del data,raw
        mark(label,operation_key=op,elapsed_ms=elapsed,response_sha256=digest)
        return result,op,digest
    def xlsx(data,label,mode='planned',op=None):
        phase[0]=label
        payload={'snapshot_id':data['export_snapshot_id'],'mode':mode,'category':'all','search':''}
        op=op or key();status,raw,elapsed=request('/api/supplier-edr-sync/conflicts.xlsx',payload,op)
        assert status==200 and raw[:2]==b'PK',(status,raw[:500])
        if label=='single_xlsx':
            from io import BytesIO
            import zipfile
            from xml.etree.ElementTree import iterparse
            rows=[]
            with zipfile.ZipFile(BytesIO(raw)) as workbook:
                for name in ('xl/worksheets/sheet1.xml','xl/worksheets/sheet2.xml'):
                    count=0
                    with workbook.open(name) as sheet:
                        for _,element in iterparse(sheet,events=('end',)):
                            if element.tag.endswith('}row'):count+=1;element.clear()
                    rows.append(count)
            assert rows[0]==ready['preview_suppliers']+1
            assert rows[1]>=4*ready['preview_suppliers']+1
        digest=hashlib.sha256(raw).hexdigest();size=len(raw);del raw
        mark(label,elapsed_ms=elapsed,xlsx_bytes=size,sha256=digest)
        return payload,op,digest
    success=False
    try:
        mark('before_operations')
        data,op,digest=preview('single_preview')
        before=state()['control']['source_reads']
        status,raw,elapsed=request('/api/supplier-edr-sync/preview',{},op)
        assert status==200 and hashlib.sha256(raw).hexdigest()==digest
        del raw
        assert state()['control']['source_reads']==before
        mark('same_operation_other_tab_replay',elapsed_ms=elapsed)
        payload,xkey,xdigest=xlsx(data,'single_xlsx')
        status,raw,_=request('/api/supplier-edr-sync/conflicts.xlsx',payload,xkey)
        assert status==200 and hashlib.sha256(raw).hexdigest()==xdigest;del raw
        mark('xlsx_replay')
        for cycle in range(5):
            data,_,_=preview(f'cycle_{cycle+1}_preview')
            xlsx(data,f'cycle_{cycle+1}_xlsx')
            mark(f'cycle_{cycle+1}_idle')
        phase[0]='heap_observation_after_five_cycles'
        # Observe only. No explicit GC/allocator trim before subsequent Apply;
        # a test-only cleanup must not make the real workload appear safer.
        status,raw,_=request('/__fixture/heap-counts');assert status==200
        (args.output/'heap-after-five-cycles.json').write_bytes(raw)
        mark('heap_observation_after_five_cycles')
        # Deterministically overlap attempts while REAL endpoint holds its slot.
        request('/__fixture/hold')
        with ThreadPoolExecutor(max_workers=6) as pool:
            ongoing=pool.submit(xlsx,data,'held_xlsx')
            try:
                for _ in range(200):
                    if state()['control']['heavy_active']:break
                    time.sleep(.05)
                assert state()['busy']
                attempts=[pool.submit(request,'/api/supplier-edr-sync/preview',{},key()) for _ in range(2)]
                attempts += [pool.submit(request,'/api/supplier-edr-sync/conflicts.xlsx',payload,key()) for _ in range(2)]
                for attempt in attempts:
                    status,raw,elapsed=attempt.result(timeout=30)
                    assert status==409 and 'Дочекайтеся' in json.loads(raw)['error']
                    mark('concurrent_rejected',elapsed_ms=elapsed)
            finally:request('/__fixture/release')
            ongoing.result(timeout=600)
        request('/__fixture/fail')
        status,raw,_=request('/api/supplier-edr-sync/preview',{},key())
        assert status==409 and 'Синтетична' in json.loads(raw)['error'];assert not state()['busy']
        mark('error_slot_released')
        data,_,_=preview('before_native_apply')
        apply={'confirmed':True,'source_fingerprint':data['source_fingerprint'],'state_digest':data['state_digest']}
        status,raw,_=request('/api/supplier-edr-sync',apply,key());assert status==202,(status,raw[:500])
        # Native background Apply on synthetic DB; no replay token can start it twice.
        if state()['busy']:
            assert request('/api/supplier-edr-sync/preview',{},key())[0]==409
            assert request('/api/supplier-edr-sync/conflicts.xlsx',payload,key())[0]==409
        for _ in range(600):
            current=state()
            if not current['busy'] and current['state'].get('running') is False:break
            time.sleep(1)
        else:raise AssertionError('native Apply did not finish')
        assert current['state']['last_result']=='completed',current['state']
        mark('native_apply_completed')
        actual=current['state'].get('export_snapshot_id')
        # Owner-scoped export token is returned by actual product status route.
        status,raw,_=request('/api/supplier-edr-sync-status');actual=json.loads(raw)['state']['export_snapshot_id']
        assert actual
        xlsx({'export_snapshot_id':actual},'actual_xlsx','actual')
        request('/__fixture/conflict')
        data,_,_=preview('after_synthetic_conflict',min_details=0)
        xlsx(data,'filtered_xlsx','filtered');xlsx(data,'conflicts_xlsx','conflicts')
        phase[0]='heap_diagnostic_final'
        status,raw,_=request('/__fixture/heap');assert status==200
        (args.output/'heap-diagnostics.json').write_bytes(raw)
        final=state();assert final['control']['heavy_max']==1
        assert not final['busy']
        assert all(final['memory']['events'].get(name,0)==0 for name in ('oom','oom_kill','oom_group_kill'))
        assert final['snapshot_bytes']<=128*1024*1024 and final['receipt_bytes']<=8*1024*1024
        assert not errors,errors
        assert len(ordinary)>=10
        # Conservative proposed resource reserve, explicitly recorded for acceptance.
        if not args.smoke:
            idle=[event['server']['memory'] for event in events if event['name'] in ('cycle_3_idle','cycle_4_idle','cycle_5_idle')]
            growth={name:idle[-1][name]-idle[0][name] for name in ('current','VmRSS')}
            (args.output/'cycle-growth.json').write_text(json.dumps({'cycles':idle,'growth':growth,
                'proposed_max_growth_bytes':64*1024*1024},indent=2))
            assert all(value<=64*1024*1024 for value in growth.values()),growth
            assert final['memory']['max']-final['memory']['peak']>=400000000,final['memory']
        mark('completed');success=True
    finally:
        stop.set()
        for thread in threads:thread.join(605)
        # Fail closed on late request errors as well, including a request that
        # completed only while the generator was stopping.
        success=success and not errors and {1,2}.issubset({item['user'] for item in ordinary})
        latencies=sorted(item['ms'] for item in ordinary)
        stats={'requests':len(ordinary),'errors':errors,'p50_ms':statistics.median(latencies) if latencies else None,
               'p95_ms':latencies[min(len(latencies)-1,int(len(latencies)*.95))] if latencies else None,
               'max_ms':max(latencies,default=None)}
        (args.output/'ordinary-requests.json').write_text(json.dumps({'summary':stats,'requests':ordinary},indent=2))
        (args.output/'client-result.json').write_text(json.dumps({'success':success,'ordinary':stats,
            'required_memory_limit':2000000000,'required_swap_max':0,'proposed_reserve_bytes':400000000,
            'smoke_only':args.smoke,'linux_resource_acceptance':False if args.smoke else success},indent=2))
    return 0 if success else 1


if __name__=='__main__':raise SystemExit(main())
