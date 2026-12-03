"""Fail-closed provenance, chronology and complete HTTP-phase evidence."""
import heapq
import json
from pathlib import Path
import re
from validation.v3132_evidence import VERSION,identity_id,require,strict_json
from validation.v3132_resource_contract import phases,workload


def validate(folder,group,sha,tree,run_id,attempt,context,*,diagnostic_cycles=None):
    require(context['contract']==VERSION and context['mode']=='linux','untrusted evidence contract/mode')
    require(context['id']==identity_id(context),'context digest mismatch')
    for key,value in {'sha':sha,'tree':tree,'run_id':str(run_id),'attempt':str(attempt),'scenario':group}.items():
        require(context[key]==value,'expected context mismatch: '+key)
    require(all(re.fullmatch('[0-9a-f]{40}',v) for v in (sha,tree)),'invalid expected candidate identity')
    require(all(re.fullmatch('[1-9][0-9]*',v) for v in (str(run_id),str(attempt))),'invalid CI identity')
    require(re.fullmatch('[0-9a-f]{32}',context['session']) is not None,'invalid scenario session')
    require(re.fullmatch('[0-9a-f]{64}',context['container_id']) is not None,'invalid container identity')
    require(all(type(context[k]) is int and context[k]>0 for k in ('host_pid','namespace_pid','start_ticks','pid_ns','time_ns','cgroup_ino','peak_lock_ino')),'invalid process/cgroup identity')
    require(type(context['cgroup_dev']) is int and context['cgroup_dev']>=0,'invalid cgroup device')
    require(re.fullmatch(r'sha256:[0-9a-f]{64}',context['image_id']) is not None,'invalid image identity')
    require(isinstance(context['boot_id'],str) and bool(context['boot_id']) and bool(context['docker_started_at']),'missing process boot/start identity')
    require(context['namespace_cgroup_path']=='0::/' and isinstance(context['host_cgroup_path'],str) and context['host_cgroup_path'].startswith('0::/'),'unknown cgroup namespace')
    def read(name):return strict_json((folder/name).read_text(encoding='utf-8'))
    require((folder/'tested-tree.txt').read_text().strip()==tree,'tested Git Tree mismatch')
    require((folder/'tested-sha.txt').read_text().strip()==sha,'tested commit SHA mismatch')
    require(read('resource-context.json')==context,'context artifact mismatch')
    def bound(value):require(value['identity_id']==context['id'],'evidence from another run/scenario')
    def observation(value,role):
        expected={'pid':context['host_pid'] if role=='external' else context['namespace_pid'],
            'namespace_pid':context['namespace_pid'],**{key:context[key] for key in ('start_ticks','pid_ns','time_ns','boot_id','cgroup_dev','cgroup_ino')},
            'cgroup_path':context['host_cgroup_path'] if role=='external' else context['namespace_cgroup_path']}
        require(all(type(value[key]) is type(v) and value[key]==v for key,v in expected.items()),'process/cgroup identity changed')
    for name,running in [('container-before.json',True),('container-after.json',True),('container-stopped.json',False)]:
        d=read(name)[0]
        require(d['Id']==context['container_id'] and d['Image']==context['image_id'],'container replaced')
        require(d['RestartCount']==0 and d['State']['StartedAt']==context['docker_started_at'],'server restarted')
        require(d['State']['Running'] is running,'unexpected server lifecycle')
        if running:require(d['State']['Pid']==context['host_pid'],'server host PID changed')
        labels={'pqm.sha':sha,'pqm.tree':tree,'pqm.run':str(run_id),'pqm.attempt':str(attempt),'pqm.scenario':group}
        require(all(d['Config']['Labels'].get(k)==v for k,v in labels.items()),'container provenance labels mismatch')
    measures=[];effective_limits=set()
    def measurement(value,role):
        bound(value);observation(value['observed'],role)
        require(value['source']==role and value['peak_lock_ino']==context['peak_lock_ino'],'measurement origin mismatch')
        keys=('read_started_ns','peak_before_ns','peak_after_ns','read_finished_ns')
        require(all(type(value[k]) is int for k in keys),'incomparable measurement clock')
        require(value[keys[0]]<=value[keys[1]]<value[keys[2]]<=value[keys[3]],'invalid measurement interval')
        require(all(type(value[k]) is int and value[k]>=0 for k in ('peak','current','max','swap_max','swap_current','VmRSS')),'missing/invalid counter observation')
        require(all(type(v) is int and v>=0 for v in value['events'].values()),'invalid event counter')
        require(0<=value['current']<=value['peak']<=value['max'],'invalid resource counters')
        effective_limits.add(value['max'])
        require(value['swap_current']==0 and value['swap_max']==0,'swap used in a measurement source')
        require({'oom','oom_kill'}.issubset(value['events']) and all(value['events'].get(k,0)==0 for k in ('oom','oom_kill','oom_group_kill')),'OOM evidence missing or nonzero')
        measures.append((value['peak_before_ns'],value['peak_after_ns'],value['peak']))
    ready=read('server-ready.json');bound(ready);measurement(ready['memory'],'server')
    require(ready['pid']==context['namespace_pid'],'ready process identity mismatch')
    expected=workload(group)
    require(ready['preview_suppliers']==expected['suppliers'] and ready['warm_suppliers']==expected['registry'],'wrong registry scale')
    events=read('scenarios.json');names=[v['name'] for v in events]
    require(diagnostic_cycles in {None,20},'unsupported diagnostic cycle count')
    cycles=5 if diagnostic_cycles is None else diagnostic_cycles
    require(names==phases(group,cycles),'missing/duplicated/out-of-order mandatory phases')
    client=read('client-result.json');ordinary=read('ordinary-requests.json')
    for value in (client,ordinary):
        bound(value);clock=value['client_clock']
        require(clock['time_ns']==context['time_ns'] and clock['boot_id']==context['boot_id'],'client clock domain mismatch')
        require((clock['cgroup_dev'],clock['cgroup_ino'])!=(context['cgroup_dev'],context['cgroup_ino']),'client inside server cgroup')
    previous_end=0;by_name={v['name']:v for v in events};http_ids=set();heavy=[]
    epoch=ready['epoch']
    def http(value,method,path,status):
        bound(value);bound(value['provenance']);observation(value['provenance']['observed'],'server')
        require(value['method']==method and value['path']==path and value['status']==status,'wrong HTTP result')
        require(value['request_id']==value['received_request_id'] and re.fullmatch('[0-9a-f]{32}',value['request_id']) is not None,'HTTP response correlation missing')
        require(value['request_id'] not in http_ids,'duplicated HTTP evidence');http_ids.add(value['request_id'])
        require(type(value['started_ns']) is int and value['started_ns']<value['finished_ns']<=client['finished_ns'],'invalid HTTP interval')
        require(value['body_bytes']>0 and re.fullmatch('[0-9a-f]{64}',value['body_sha256']) is not None,'missing HTTP body proof')
        if method=='POST':require(re.fullmatch(re.escape(epoch)+r':\d{10}:[0-9a-f]{32}',value['operation_key'] or '') is not None,'invalid operation key provenance')
    initial=by_name['initial_preview']
    for event in events:
        bound(event);state=event['server'];bound(state);measurement(state['memory'],'server')
        require(state['epoch']==epoch,'server epoch changed')
        require(previous_end<=event['started_ns']<=event['finished_ns'],'phase chronology invalid');previous_end=event['finished_ns']
        require(event['started_ns']<=state['memory']['read_started_ns']<=state['memory']['read_finished_ns']<=event['finished_ns'],'checkpoint outside phase interval')
        name=event['name']
        if name.endswith('_preview') or name=='initial_preview' or name=='control_preview_after_apply':
            h=event['http'];http(h,'POST','/api/supplier-edr-sync/preview',200);heavy.append(h)
            require(h['finished_ns']<=event['started_ns'],'Preview marker precedes response')
            require(event['suppliers']==expected['suppliers'] and event['details_complete'] is True,'incomplete Preview workload')
            require(event['source_fingerprint']==initial['source_fingerprint'],'source revision changed')
            require(re.fullmatch('[0-9a-f]{64}',event['state_digest']) is not None and bool(event['snapshot_id']),'missing reviewed result')
            if name=='initial_preview' or name.startswith('cycle_'):
                require(event['state_digest']==initial['state_digest'],'PQM changed during reviewed cycles')
                require(event['summary']['conflicts_unique_suppliers']==expected['conflicts'],'wrong conflict scale')
                require(event['expected_actual_suppliers']==expected['actual'],'wrong actual change scale')
        elif name.endswith('_conflicts') or name.endswith('_xlsx'):
            mode='conflicts' if name.endswith('_conflicts') else 'actual';h=event['http'];retry=event['replay_http']
            http(h,'POST','/api/supplier-edr-sync/conflicts.xlsx',200);http(retry,'POST','/api/supplier-edr-sync/conflicts.xlsx',200);heavy.append(h)
            require(h['finished_ns']<=retry['started_ns'] and retry['finished_ns']<=event['started_ns'],'export/replay order invalid')
            require(h['operation_key']==retry['operation_key'] and h['request_data']==retry['request_data'] and h['body_sha256']==retry['body_sha256'] and h['body_bytes']==retry['body_bytes'],'inexact replay')
            token=by_name['cycle_'+name.split('_')[1]+'_preview']['snapshot_id'] if mode=='conflicts' else by_name['apply_completed']['actual_snapshot_id']
            require(h['request_data']=={'snapshot_id':token,'mode':mode,'category':'all','search':''},'wrong export scope')
            n=expected['conflicts'] if mode=='conflicts' else expected['actual']
            require(event['worksheet_rows'][0]==n+1 and event['worksheet_rows'][1]>n and event['xlsx_bytes']==h['body_bytes'],'incomplete XLSX')
        elif name=='apply_completed':
            h=event['http'];http(h,'POST','/api/supplier-edr-sync',202);heavy.append(h)
            duplicate=event['duplicate_http'];http(duplicate,'POST','/api/supplier-edr-sync',409)
            http(event['status_http'],'GET','/api/supplier-edr-sync-status',200)
            busy=event['busy_http_results']
            require(len(busy)==2,'Apply busy probes incomplete')
            for rejected,path in zip(busy,('/api/supplier-edr-sync/preview','/api/supplier-edr-sync/conflicts.xlsx')):
                http(rejected,'POST',path,409)
                require(h['finished_ns']<=rejected['started_ns']<rejected['finished_ns']<=event['status_http']['started_ns'],'busy rejection outside Apply interval')
            reviewed=by_name[f'cycle_{cycles}_preview']
            require(h['request_data']=={'confirmed':True,'source_fingerprint':reviewed['source_fingerprint'],'state_digest':reviewed['state_digest']},'Apply not bound to reviewed state')
            require(h['operation_key']==duplicate['operation_key'] and h['request_data']==duplicate['request_data'],'wrong Apply retry')
            require(event['completion']['last_result']=='completed' and event['completion']['stage']=='completed' and event['completion'].get('error') is None and event['completion']['processed']==expected['suppliers'] and not event['completion']['running'],'Apply incomplete')
            require(h['finished_ns']<=duplicate['started_ns'] and duplicate['finished_ns']<=event['status_http']['started_ns']<event['status_http']['finished_ns']<=event['started_ns'],'Apply HTTP sequence invalid')
            require(bool(event['actual_snapshot_id']),'committed actual snapshot missing')
        elif name=='all_conflicts_apply_correctly_blocked':
            http(event['http'],'POST','/api/supplier-edr-sync',409)
            require('Немає готових' in event['reason'],'wrong conflict rejection')
        elif name=='concurrent_rejections':
            require(len(event['http_results'])==4 and state['busy'],'concurrency probe incomplete')
            held=by_name['held_preview']['http']
            for h in event['http_results']:
                http(h,'POST','/api/supplier-edr-sync/preview',409)
                require(held['started_ns']<=h['started_ns']<h['finished_ns']<=event['started_ns']<=held['finished_ns'],'requests not concurrent with held flight')
        elif name=='error_released':
            http(event['http'],'POST','/api/supplier-edr-sync/preview',409)
            require(not state['busy'],'error did not release slot')
    require(client['finished_ns']>=previous_end,'client finalized before phases')
    for entry in ordinary['requests']:
        h=entry['http'];http(h,'GET',entry['path'],200)
        require(entry['status']==h['status'],'ordinary status disagreement')
        if entry['path'].startswith('/api/edr-monitoring'):require(entry['registry_total']==expected['registry'],'ordinary registry scale mismatch')
    for user in (1,2):
        require(any(v['user']==user and any(v['http']['started_ns']<h['finished_ns'] and v['http']['finished_ns']>h['started_ns'] for h in heavy) for v in ordinary['requests']),'ordinary user did not overlap administration')
    for path in ('/api/edr-monitoring','/api/health'):
        require(any(v['path'].startswith(path) and any(v['http']['started_ns']<h['finished_ns'] and v['http']['finished_ns']>h['started_ns'] for h in heavy) for v in ordinary['requests']),'ordinary endpoint not exercised under load')
    inner={'preview_execution','source_snapshot','grid_parse','source_normalize_fingerprint','plan_projection','state_digest','apply_transaction',
           'localize_details','review_cards','decorate','snapshot_encode_publish','snapshot_select_decode','xlsx','http_json'}
    stacks={};internal_count=0
    for filename in ('cgroup-samples.jsonl','phase-markers.jsonl'):
        count=0
        with (folder/filename).open() as file:
            for line in file:
                value=strict_json(line);bound(value);measurement(value.get('memory',value),'server');count+=1
                if filename=='phase-markers.jsonl':
                    require(value['pid']==context['namespace_pid'] and type(value['thread']) is int,'phase process/thread changed')
                    require(value['phase'] in inner and value['edge'] in {'begin','end'},'invalid inner phase')
                    stack=stacks.setdefault(value['thread'],[])
                    if value['edge']=='begin':stack.append(value['phase'])
                    else:
                        require(stack and stack.pop()==value['phase'],'inner phase completion mismatch')
        require(count>0,'missing internal measurement source')
        if filename=='cgroup-samples.jsonl':internal_count=count
    require(all(not stack for stack in stacks.values()),'inner phase incomplete at finalization')
    from validation.v3132_operation_contract import validate_operations
    operation_proof=validate_operations(folder,events)
    if diagnostic_cycles is not None:
        require(client.get('diagnostic_only') is True and ready.get('diagnostics_enabled') is True,'diagnostic mode mismatch')
        with (folder/'diagnostics.jsonl').open(encoding='utf-8') as file:
            for line in file:
                value=strict_json(line);bound(value)
                if value['kind']=='checkpoint':
                    measurement(value['before'],'server');measurement(value['after'],'server')
        with (folder/'diagnostic-watchdog.jsonl').open(encoding='utf-8') as file:
            for line in file:measurement(strict_json(line),'external')
    sealed=read('server-sealed.json');receipt=read('seal-receipt.json')
    require(receipt['client_clock']['time_ns']==context['time_ns'] and receipt['client_clock']['boot_id']==context['boot_id'],'seal clock mismatch')
    require(sealed['internal_sampler_stopped'] is True and sealed['internal_sampler_error'] is None and sealed['internal_samples']==internal_count,'internal sampler incomplete')
    bound(sealed);bound(receipt);bound(receipt['provenance']);observation(receipt['provenance']['observed'],'server')
    require(not sealed['busy'] and sealed['sealed_ns']>=client['finished_ns'] and receipt['http_status']==200,'scenario not sealed after client finalization')
    measurement(sealed['memory'],'server')
    collector=read('collector-final.json');measurement(collector,'external')
    sampler=read('external-sampler-result.json');bound(sampler)
    samples=[]
    with (folder/'external-cgroup-samples.jsonl').open() as file:
        for line in file:
            value=strict_json(line);measurement(value,'external');samples.append(value)
            require(value['pid']==context['host_pid'],'external PID changed')
            for key in ('peak','current','max','events','stat'):require(value['memory.'+key]==value[key],'contradictory measurement aliases')
    require(samples and samples[-1].get('final') is True,'missing final external measurement')
    require(not any(value.get('final') for value in samples[:-1]),'duplicate final external evidence')
    require(len({(value['read_started_ns'],value['read_finished_ns']) for value in samples})==len(samples),'duplicate external measurement')
    final=samples[-1]
    require(final['peak_before_ns']>=max(client['finished_ns'],receipt['finished_ns'],collector['read_finished_ns'],max(end for _,end,_ in measures[:-1])),'external sampling stopped before final operations')
    # All peak reads are serialized by a test-evidence-only file lock. Distinct
    # unequal overlapping readings are not silently assigned a convenient order.
    ordered=sorted(measures);maximum=0;active=[]
    for start,end,peak in ordered:
        while active and active[0][0]<=start:
            old_end,old_peak=heapq.heappop(active);maximum=max(maximum,old_peak)
        require(peak>=maximum,'cross-source cumulative peak decreased')
        require(all(old_peak==peak for _,old_peak in active),'incomparable overlapping peak observations')
        heapq.heappush(active,(end,peak))
    require(len(effective_limits)==1 and 2000000000-65536<next(iter(effective_limits))<=2000000000,'resource limit inconsistent across sources')
    return {'identity_id':context['id'],'measurements_checked':len(measures),'http_results_checked':len(http_ids),'mandatory_phases':len(events),'operation_proof':operation_proof}
