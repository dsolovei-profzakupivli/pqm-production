"""Fail-closed watchdog coverage and cycle-bound diagnostic checkpoints only."""
import hashlib
import json
import time
import re
from urllib.parse import urlsplit,parse_qs
from validation.v3132_evidence import require, strict_json, process

INTERVAL_NS=100_000_000
MAX_GAP_NS=5*INTERVAL_NS  # Five scheduled ticks, including observer I/O/scheduling.


def read(folder, name):
    return strict_json((folder/name).read_text(encoding='utf-8'))


def heartbeat_watchdog(folder, context, *, now=None):
    now=time.monotonic_ns() if now is None else now
    ready=read(folder,'watchdog-ready.json');beat=read(folder,'watchdog-heartbeat.json')
    require(ready['identity_id']==beat['identity_id']==context['id'],'watchdog from another run')
    require(ready['interval_ns']==INTERVAL_NS and ready['max_gap_ns']==MAX_GAP_NS,'watchdog policy changed')
    require(beat['watchdog_id']==ready['watchdog_id'] and beat['observer']==ready['observer'],'watchdog process changed')
    require(type(beat['watch_sequence']) is int and beat['watch_sequence']>=1,'watchdog has no first sample')
    require(0<=now-beat['observed_ns']<=MAX_GAP_NS,'watchdog heartbeat stale/future')
    return ready,beat


def live_watchdog(folder, context, *, confirm=False, now=None, reader=None):
    now=time.monotonic_ns() if now is None else now
    ready,beat=heartbeat_watchdog(folder,context,now=now)
    actual=(reader or process)(ready['observer']['pid'])
    require(actual==ready['observer'],'watchdog died or PID reused')
    return dict(identity_id=context['id'],watchdog_id=ready['watchdog_id'],observer=actual,
                confirmed_ns=now,first_sample_ns=ready['first_sample_ns'])


def validate_watchdog(folder, context, events, client):
    ready=read(folder,'watchdog-ready.json');result=read(folder,'watchdog-result.json')
    parent=read(folder,'watchdog-parent-start.json');exit_status=read(folder,'watchdog-parent-exit.json')
    for v in (ready,result,parent,exit_status):
        require(v['identity_id']==context['id'],'watchdog run/scenario/container/cgroup identity mismatch')
        require(v['watchdog_id']==ready['watchdog_id'],'watchdog instance replaced')
    require(ready['interval_ns']==INTERVAL_NS and ready['max_gap_ns']==MAX_GAP_NS,'unapproved observation period/gap')
    require(re.fullmatch('[0-9a-f]{32}',ready['watchdog_id']) is not None,'invalid watchdog instance ID')
    observer=ready['observer']
    require(parent['observer']==observer and result['observer']==observer,'watchdog process identity mismatch')
    require(observer['boot_id']==context['boot_id'] and observer['time_ns']==context['time_ns'],'watchdog clock domain mismatch')
    require((observer['cgroup_dev'],observer['cgroup_ino'])!=(context['cgroup_dev'],context['cgroup_ino']),'watchdog inside measured cgroup')
    samples=[]
    with (folder/'diagnostic-watchdog.jsonl').open(encoding='utf-8') as f:
        for line in f:
            m=strict_json(line)
            require(m['identity_id']==context['id'] and m['watchdog_id']==ready['watchdog_id'],'watchdog sample scope mismatch')
            require(m['watchdog_observer']==observer,'watchdog sample process mismatch')
            require(type(m['watch_sequence']) is int and m['watch_sequence']==len(samples)+1,'missing/duplicate watchdog sample')
            require(all(type(m[k]) is int for k in ('read_started_ns','read_finished_ns')),'invalid watchdog clock')
            require(m['read_started_ns']<m['read_finished_ns'],'invalid watchdog observation interval')
            expected={'pid':context['host_pid'],'namespace_pid':context['namespace_pid'],
                      **{k:context[k] for k in ('start_ticks','pid_ns','time_ns','boot_id','cgroup_dev','cgroup_ino')},
                      'cgroup_path':context['host_cgroup_path']}
            require(m['source']=='external' and m['observed']==expected,'watchdog observes wrong server/cgroup')
            require(type(m['watch_final']) is bool and m['watch_action']=='observe','normal completion contains safety action')
            if samples:
                old=samples[-1]
                require(old['read_finished_ns']<=m['read_started_ns']<=old['read_started_ns']+MAX_GAP_NS,'watchdog observation gap/overlap')
                require(m['peak']>=old['peak'],'watchdog cumulative peak decreased')
            samples.append(m)
    require(len(samples)>=2,'empty/incomplete watchdog observation log')
    first,last=samples[0],samples[-1]
    require(ready['started_ns']<=first['read_started_ns']<=ready['started_ns']+MAX_GAP_NS,'watchdog startup gap')
    require(ready['first_sample_ns']==first['read_finished_ns'],'watchdog readiness without actual first sample')
    require(first['read_finished_ns']<=parent['confirmed_ns']<=events[0]['started_ns'],'watchdog started after load')
    require(last['watch_final'] is True and not any(m['watch_final'] for m in samples[:-1]),'missing/duplicate watchdog final sample')
    require(last['read_started_ns']>=client['finished_ns'],'watchdog ended before scenario completion')
    require(result['started_ns']==ready['started_ns'] and parent['first_sample_ns']==ready['first_sample_ns'],'contradictory watchdog startup')
    require(type(result['samples']) is int and result['samples']==len(samples) and result['last_sample']==last,'watchdog result/log mismatch')
    require(result['status']=='NORMAL' and result['exit_code']==0 and result['error'] is None,'watchdog safety-stop/fault is not completion')
    require(type(exit_status['wait_exit_code']) is int and type(result['exit_code']) is int,'invalid watchdog exit type')
    heartbeat=read(folder,'watchdog-heartbeat.json')
    require(heartbeat=={'identity_id':context['id'],'watchdog_id':ready['watchdog_id'],'observer':observer,'watch_sequence':len(samples),'observed_ns':last['read_finished_ns']},'watchdog heartbeat/final observation mismatch')
    require(exit_status['wait_exit_code']==0,'watchdog actual exit failed')
    require(last['read_finished_ns']<=result['finished_ns']<=exit_status['waited_ns'],'watchdog exit order invalid')
    return {'status':'NORMAL','samples':len(samples),'interval_ns':INTERVAL_NS,'max_gap_ns':MAX_GAP_NS,
            'first_ns':first['read_started_ns'],'last_ns':last['read_finished_ns']}


def validate_checkpoints(folder, events, client, checkpoints):
    receipts=read(folder,'diagnostic-points.json');by_name={e['name']:e for e in events}
    require(receipts['identity_id']==events[0]['identity_id'],'checkpoint receipts from another run')
    request_records={}
    for line in (folder/'request-completions.jsonl').read_text(encoding='utf-8').splitlines():
        r=strict_json(line)['completion'];request_records[r['request_id']]=r
    seen_http=set();seen_point=set();seen_memory=set();memory_windows={};required=[]
    for i,event in enumerate(events):
        name=event['name']
        if not name.endswith('_idle'):continue
        label=name.removesuffix('_idle');required.extend([label+'_parallel',label+'_quiet'])
        names=[label+'_preview'] if label.startswith('cycle_') else [label+'_xlsx']
        if label+'_conflicts' in by_name:names.append(label+'_conflicts')
        owners=[by_name[n][k]['request_id'] for n in names for k in ('http','replay_http') if k in by_name[n]]
        upper=next((e.get('operation_started_ns',e['http']['started_ns']) for e in events[i+1:] if 'http' in e),client['finished_ns'])
        previous=event['finished_ns']
        for quiet in (False,True):
            point_label=label+('_quiet' if quiet else '_parallel')
            ps=[v for v in checkpoints if v['kind']=='checkpoint' and v['label']==point_label]
            hs=[v for v in receipts['points'] if v['label']==point_label]
            require(len(ps)==len(hs)==1,'missing/duplicate cycle checkpoint/HTTP receipt')
            p,h=ps[0],hs[0]['http']
            require(not p.get('counts',{}).get('cache_observer_errors',0),'cache telemetry failed')
            require(p['identity_id']==events[0]['identity_id']==h['identity_id']==h['provenance']['identity_id'],'checkpoint origin mismatch')
            require(h['provenance']==by_name[names[0]]['http']['provenance'],'checkpoint process provenance mismatch')
            require(p['cycle_id']==label and p['operation_request_ids']==owners,'checkpoint moved to another cycle/operation')
            require(p['quiet'] is quiet and p['background_enabled'] is (not quiet),'checkpoint phase/background mode mismatch')
            query=urlsplit(h['path'])
            require(query.path=='/__fixture/diagnostic' and parse_qs(query.query)=={'label':[point_label],'owners':[','.join(owners)],'background':['0' if quiet else '1'],'quiet':['1' if quiet else '0']},'checkpoint HTTP path/scope mismatch')
            require(all(type(p[k]) is int for k in ('at_ns','checkpoint_started_ns','activity_at_ns','activity_after_at_ns')),'invalid checkpoint clock')
            require(h['method']=='GET' and h['status']==200 and h['request_id']==h['received_request_id'],'invalid checkpoint HTTP proof')
            require(h['request_id'] not in seen_http and p['checkpoint_id'] not in seen_point,'reused checkpoint/HTTP proof')
            seen_http.add(h['request_id']);seen_point.add(p['checkpoint_id'])
            require(p['checkpoint_id']==hs[0]['checkpoint_id'],'checkpoint receipt refers to another measurement')
            body=json.dumps(p,ensure_ascii=False).encode()
            require(h['body_sha256']==hashlib.sha256(body).hexdigest() and h['body_bytes']==len(body),'checkpoint body proof mismatch')
            require(previous<=h['started_ns']<=p['checkpoint_started_ns'],'checkpoint before idle/previous phase')
            require(p['checkpoint_started_ns']<=p['before']['read_started_ns']<=p['before']['read_finished_ns']<=p['activity_at_ns'], 'invalid checkpoint initial interval')
            require(p['activity_at_ns']<=p['after']['read_started_ns']<=p['after']['read_finished_ns']<=p['activity_after_at_ns']<=p['at_ns']<=h['finished_ns']<=upper,'checkpoint outside own cycle/window')
            for rid in owners:
                r=request_records[rid]
                end=r['worker_end_ns'] if r['worker_expected'] else r['request_end_ns']
                require(end<=p['checkpoint_started_ns'],'checkpoint precedes actual administrative completion')
            for field,time_field in (('activity','activity_at_ns'),('activity_after','activity_after_at_ns')):
                t=p[time_field]
                lower={'requests':sum(r['request_started_ns']<t<r['request_end_ns'] for r in request_records.values()),
                       'workers':sum(bool(r['worker_expected'] and r['worker_started_ns']<t<r['worker_end_ns']) for r in request_records.values())}
                upper_activity={'requests':sum(r['request_started_ns']<=t<=r['request_end_ns'] for r in request_records.values()),
                       'workers':sum(bool(r['worker_expected'] and r['worker_started_ns']<=t<=r['worker_end_ns']) for r in request_records.values())}
                require(set(p[field])=={'requests','workers'} and all(type(p[field][k]) is int and lower[k]<=p[field][k]<=upper_activity[k] for k in lower),'checkpoint activity contradicts server request/worker lifecycle')
                if quiet:require(p[field]=={'requests':0,'workers':0},'quiet checkpoint has active requests/workers')
            for key in ('before','after'):
                m=p[key];identity=m['measurement_id'];window=(m['read_started_ns'],m['read_finished_ns'])
                require(re.fullmatch('[0-9a-f]{32}',identity) is not None and identity not in seen_memory,'measurement ID reused')
                require(window not in memory_windows or memory_windows[window]==p['checkpoint_id'],'measurement time reused for another cycle')
                seen_memory.add(identity);memory_windows[window]=p['checkpoint_id']
            previous=h['finished_ns']
    require([p['label'] for p in checkpoints if p['kind']=='checkpoint']==required,'out-of-order/extra diagnostic checkpoints')
    require([p['label'] for p in receipts['points']]==required,'incomplete/extra checkpoint receipt coverage')
    return {'bound_checkpoints':len(required),'parallel_semantics':'background enabled; actual activity recorded separately'}
