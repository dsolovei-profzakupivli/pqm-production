"""Final fail-closed resource verdict. Pure evidence evaluation; never contacts Live."""
import argparse
import json
from pathlib import Path
import re
import statistics
import os
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation.v3132_evidence_contract import validate
from validation.v3132_evidence import strict_json

LIMIT=2000000000
RESERVE=400000000
GROWTH=64*1024*1024


def evaluate(folder, group, expected_sha, expected_tree, run_id, attempt, expected_context):
    if strict_json((folder/'client-result.json').read_text(encoding='utf-8')).get('diagnostic_only') is not False:
        raise ValueError('diagnostic run is not resource acceptance')
    provenance=validate(folder,group,expected_sha,expected_tree,run_id,attempt,expected_context)
    def require(value, reason):
        if not value:raise ValueError(reason)
    def read(name):return strict_json((folder/name).read_text(encoding='utf-8'))
    require(group in {'A','B','C_conflicts','C_actual'},'unknown group')
    require(re.fullmatch('[0-9a-f]{40}',expected_sha) is not None,'invalid candidate SHA')
    require((folder/'tested-sha.txt').read_text().strip()==expected_sha,'candidate SHA mismatch')
    require(re.fullmatch('[0-9a-f]{40}',(folder/'tested-tree.txt').read_text().strip()) is not None,'missing tree')
    before=read('container-before.json')[0]
    require(before['HostConfig']['Memory']==LIMIT and before['HostConfig']['MemorySwap']==LIMIT,'Docker limit/swap mismatch')
    after=read('container-stopped.json')[0]
    require(not after['State']['OOMKilled'] and not after['State'].get('Running') and not after['State'].get('Error'),'server OOM or bad shutdown')
    client_container=read('client-after.json')[0]
    require(not client_container['State']['Running'] and client_container['State']['ExitCode']==0 and not client_container['State']['OOMKilled'],'client did not finish successfully')
    ready=read('server-ready.json');client=read('client-result.json')
    require(not ready['smoke_only'] and not client['smoke_only'],'smoke is not Linux acceptance')
    require(ready['group']==group and client['group']==group,'group mismatch')
    require(ready['preview_suppliers']==15227 and ready['warm_suppliers']==15603 and ready['source_mode']=='native_grid','wrong workload')
    require(client['success'] is True,'client scenarios failed')
    require(client['required_memory_limit']==LIMIT and client['reserve_bytes']==RESERVE and client['swap_max']==0,'client criteria mismatch')
    sampler=read('external-sampler-result.json')
    require(sampler['success'] is True,'external sampler failed')
    maxima=[];limits=set();count=0;first_time=None;previous_peak=0;last=None
    with (folder/'external-cgroup-samples.jsonl').open(encoding='utf-8') as handle:
        for line in handle:
            sample=strict_json(line);count+=1
            if first_time is None:first_time=sample['read_started']
            require(sample['read_started']<=sample['read_finished'],'invalid sample timing')
            require(0<=sample['memory.current']<=sample['memory.peak']<=sample['memory.max'],'invalid cgroup counters')
            require(sample['memory.peak']>=previous_peak,'peak reset detected')
            previous_peak=sample['memory.peak'];maxima.append(previous_peak);limits.add(sample['memory.max'])
            require(sample['memory.swap.max']==0 and sample['memory.swap.current']==0,'swap used')
            require({'oom','oom_kill'}.issubset(sample['memory.events']),'OOM counters missing')
            require(all(sample['memory.events'].get(key,0)==0 for key in ('oom','oom_kill','oom_group_kill')),'OOM event')
            last=sample
    require(count>0 and count==sampler['samples'],'missing/incomplete external samples')
    require(last.get('final') is True and last==sampler.get('final_sample'),'final external sample missing')
    require(last['read_started']>=client['finished_at'],'sampler ended before final client operations')
    require(len(limits)==1,'cgroup limit changed')
    effective=next(iter(limits));require(LIMIT-65536<effective<=LIMIT,'effective limit not approved')
    events=read('scenarios.json');by_name={event['name']:event for event in events}
    require(events and len(by_name)==len(events),'duplicate or missing scenario markers')
    times=[event['time'] for event in events]
    require(times==sorted(times) and events[-1]['name']=='final','final scenario marker is not last')
    require(client['finished_at']>=times[-1],'client ended before final scenario marker')
    require({'before_operations','initial_preview','control_preview_after_apply','held_preview','final'}.issubset(by_name),'incomplete scenarios')
    require(first_time<=by_name['before_operations']['time'],'sampler started too late')
    require(last['read_finished']>=max(event['time'] for event in events),'sampler missed final scenario operations')
    for event in events:
        memory=event['server']['memory'];require(memory['max']==effective,'checkpoint limit mismatch')
        require(memory['peak'] is not None,'missing checkpoint peak');maxima.append(memory['peak'])
    maxima.append(ready['memory']['peak'])
    peak=max(maxima);headroom=effective-peak
    require(headroom>=RESERVE and peak<=LIMIT-RESERVE,'insufficient resource reserve')
    final=by_name['final']['server']
    require(not final['busy'] and final['control']['heavy_max']==1,'slot not quiescent or concurrent heavy work')
    require(final['snapshot_bytes']<=128*1024*1024 and final['receipt_bytes']<=8*1024*1024,'storage quota exceeded')
    for i in range(1,6):require(f'cycle_{i}_idle' in by_name,'missing sequential cycle')
    series=[('cycle',f'cycle_{i}_idle') for i in (3,4,5)]
    if group in {'B','C_actual'}:
        require('apply_completed' in by_name,'Apply missing')
        for i in range(1,6):require(f'actual_{i}_xlsx' in by_name and f'actual_{i}_idle' in by_name,'actual export cycle missing')
        series += [('actual',f'actual_{i}_idle') for i in (3,4,5)]
    if group=='A':
        require('apply_completed' in by_name,'Apply missing')
        require(not any('xlsx_bytes' in event for event in events),'XLSX executed in no-XLSX group')
    if group in {'B','C_conflicts'}:
        expected=332 if group=='B' else 15227
        require(ready['expected_conflicts']==expected,'conflict workload mismatch')
        for i in range(1,6):
            event=by_name.get(f'cycle_{i}_conflicts',{})
            require(event.get('worksheet_rows',[0])[0]==expected+1,'incomplete conflicts XLSX')
        if group=='B':require(ready['expected_business']==1192,'business workload mismatch')
        else:require('all_conflicts_apply_correctly_blocked' in by_name or 'apply_completed' in by_name,'conflict outcome missing')
    if group in {'B','C_actual'}:
        expected=1192 if group=='B' else 15227
        for i in range(1,6):require(by_name[f'actual_{i}_xlsx']['worksheet_rows'][0]==expected+1,'incomplete actual XLSX')
    growth={}
    for name in sorted({name for name,_ in series}):
        idle=[by_name[key]['server']['memory'] for series_name,key in series if series_name==name]
        growth[name]={metric:idle[-1][metric]-idle[0][metric] for metric in ('current','VmRSS')}
        require(all(value<=GROWTH for value in growth[name].values()),'unstable cycle memory')
    ordinary=read('ordinary-requests.json');requests=ordinary['requests']
    require(not ordinary['errors'] and len(requests)>=10,'ordinary requests failed/missing')
    require({1,2}.issubset({item['user'] for item in requests}),'ordinary users missing')
    require(all(item['status']==200 for item in requests),'ordinary HTTP failure')
    require(all(item['started']+item['ms']/1000<=last['read_finished'] for item in requests),'sampler missed late ordinary request')
    latencies={}
    for path in ('/api/edr-monitoring','/api/health'):
        values=sorted(item['ms'] for item in requests if item['path'].startswith(path))
        require(bool(values),'missing ordinary endpoint')
        latencies[path]={'count':len(values),'p50_ms':statistics.median(values),'p95_ms':values[min(len(values)-1,int(len(values)*.95))],'max_ms':max(values)}
    return {'verdict':'GO','provenance':provenance,'group':group,'sha':expected_sha,'peak_bytes':peak,'minimum_headroom_bytes':headroom,
            'effective_limit_bytes':effective,'samples':count,'final_sample_time':last['read_finished'],'growth':growth,'ordinary':latencies}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--group',required=True);parser.add_argument('--expected-sha',required=True)
    parser.add_argument('--expected-tree',required=True);parser.add_argument('--run-id',required=True);parser.add_argument('--run-attempt',required=True);args=parser.parse_args()
    try:result=evaluate(args.output,args.group,args.expected_sha,args.expected_tree,args.run_id,args.run_attempt,strict_json(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT']))
    except Exception as exc:result={'verdict':'NO-GO','group':args.group,'reason':str(exc),'error_type':type(exc).__name__}
    (args.output/'final-resource-verdict.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(result))
    return 0 if result['verdict']=='GO' else 1
if __name__=='__main__':raise SystemExit(main())
