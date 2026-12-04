"""External Linux cgroup-v2 measurements; does not shadow stdlib resource."""
import json,os,statistics,time
from pathlib import Path
LIMIT=2_000_000_000;PEAK=1_600_000_000;GROWTH=64*1024*1024;SAFETY=1_900_000_000

def numbers(path):return {r.split()[0]:int(r.split()[1]) for r in path.read_text().splitlines()}
class Cgroup:
    def __init__(self,pid,root=Path('/sys/fs/cgroup'),proc=Path('/proc')):
        self.pid=int(pid);self.proc=proc;root=root.resolve();self.root=root
        rows=(proc/str(pid)/'cgroup').read_text().splitlines();paths=[r[3:] for r in rows if r.startswith('0::')]
        if len(paths)!=1:raise RuntimeError('cgroup v2 required')
        self.path=(root/paths[0].lstrip('/')).resolve()
        if not self.path.is_relative_to(root):raise RuntimeError('Invalid cgroup path')
    def sample(self):
        begin=time.monotonic_ns();p=self.path;stats=numbers(p/'memory.stat');events=numbers(p/'memory.events')
        status={line.split(':')[0]:int(line.split()[1])*1024 for line in (self.proc/str(self.pid)/'status').read_text().splitlines() if line.startswith(('VmRSS:','VmHWM:'))}
        smaps={line.split(':')[0]:int(line.split()[1])*1024 for line in (self.proc/str(self.pid)/'smaps_rollup').read_text().splitlines() if line.startswith(('Pss:','Anonymous:'))}
        limits=[]
        for ancestor in (p,*p.parents):
            if not ancestor.is_relative_to(self.root):break
            file=ancestor/'memory.max'
            if file.exists():
                value=file.read_text().strip()
                if value!='max':limits.append(int(value))
        return dict(begin_ns=begin,end_ns=time.monotonic_ns(),pid=self.pid,cgroup=str(p),effective_limit=min(limits),
            current=int((p/'memory.current').read_text()),peak=int((p/'memory.peak').read_text()),
            limit=int((p/'memory.max').read_text()),swap=int((p/'memory.swap.current').read_text()),
            swap_max=int((p/'memory.swap.max').read_text()),events=events,anonymous=stats['anon'],file=stats['file'],
            memory_stat=stats,**status,**smaps)

def assess(report,samples,final,inspect):
    failures=[]
    def require(ok,reason):
        if not ok:failures.append(reason)
    require(report.get('status')=='COMPLETE' and not report.get('errors'),'workload incomplete')
    require(len(report.get('cycles',[]))==5,'five cycles required')
    require([r.get('cycle') for r in report.get('cycles',[])]==[1,2,3,4,5],'cycle indices incomplete')
    require(len(samples)>=2 and isinstance(final,dict),'external samples/final missing')
    if not samples or not isinstance(final,dict):return {'verdict':'INCOMPLETE','failures':failures}
    all_samples=samples+[final]
    required={'limit','swap_max','swap','events','peak','current','VmRSS','begin_ns','end_ns'}
    if any(not required.issubset(s) for s in all_samples):return {'verdict':'INCOMPLETE','failures':failures+['external sample schema incomplete']}
    limits={s['limit'] for s in all_samples}
    # Preserve the exact existing E6 page-rounding rule, never raise the limit.
    require(len(limits)==1 and all(LIMIT-65536<s['limit']<=LIMIT and s.get('effective_limit')==s['limit'] and s.get('swap_max')==0 for s in all_samples),'memory/swap/effective limit mismatch')
    require(all(s.get('swap')==0 and s.get('events',{}).get('oom')==0 and s.get('events',{}).get('oom_kill')==0 and s.get('events',{}).get('oom_group_kill',0)==0 for s in all_samples),'swap/OOM/kill')
    require(all(0<=s['current']<=s['peak']<=s['limit'] for s in all_samples),'invalid cgroup counters')
    require(all(a['peak']<=b['peak'] for a,b in zip(all_samples,all_samples[1:])),'peak counter reset')
    effective=min(limits);peak=max(s['peak'] for s in all_samples)
    require(peak<=PEAK and effective-peak>=400_000_000,'peak/headroom')
    require(inspect['HostConfig']['Memory']==LIMIT and inspect['HostConfig']['MemorySwap']==LIMIT,'Docker limits mismatch')
    require(not inspect['State'].get('OOMKilled'),'Docker OOMKilled')
    require(all(a['start_ns']<=a['end_ns']<b['start_ns'] for a,b in zip(report['cycles'],report['cycles'][1:])),'cycle ordering')
    expected={'global':['all'],'fop':['ФОП'],'legal':['ЮО'],'fop-legal':['ФОП','ЮО'],'legal-fop':['ЮО','ФОП']}[report['configuration']]
    seen_keys=set();seen_requests=set();snapshots=set();last_end=0
    for row in report['cycles']:
        require([o['scope'] for o in row['operations']]==expected,'operation scopes incomplete')
        for op in row['operations']:
            require(op['preview']['key'] not in seen_keys,'Preview replay counted as new');seen_keys.add(op['preview']['key'])
            require(op['preview']['snapshot_id'] not in snapshots,'Preview snapshot reused');snapshots.add(op['preview']['snapshot_id'])
            for field,callback in [('preview_http','plan_callback'),('apply_http','actual_callback')]:
                request=op[field];done=request.get('completion',{});rid=request['request_id']
                require(rid not in seen_requests,'HTTP evidence reused');seen_requests.add(rid)
                require(done.get('request_id')==rid and done.get('scope')==op['scope'] and done.get('prefix')==op['prefix'],'request/operation binding')
                require(done.get('cycle')==row['cycle'] and done.get('kind')==field.removesuffix('_http'),'cycle/operation identity')
                require(done.get('cleanup_complete') is True and done.get('lease_released') is True,'request cleanup/release missing')
                require(done.get(callback,{}).get('rows')==({'all':15384,'ФОП':7637,'ЮО':7747}[op['scope']]),'actual callback/source scale missing')
                require(row['start_ns']<=request['start_ns']<=done.get('begin_ns',0)<=request['transport_end_ns'] and done.get('end_ns',0)<=row['end_ns'],'request outside cycle')
                require(request['start_ns']>=last_end,'request sequence overlap');last_end=done.get('end_ns',0)
            status=op.get('actual_status_http',{})
            require(status.get('status')==200 and status.get('completion',{}).get('cleanup_complete') and status.get('completion',{}).get('lease_released'),'native actual status HTTP missing')
            if report['scenario']!='A':
                for field in ('conflicts_http','actual_http'):
                    export=op.get(field);require(isinstance(export,dict),'XLSX operation missing')
                    if export:
                        done=export.get('completion',{})
                        require(export['status']==200 and done.get('scope')==op['scope'] and done.get('prefix')==op['prefix'] and done.get('cleanup_complete') and done.get('lease_released'),'XLSX identity/cleanup')
                        expected_empty=report['scenario']=='actual' and field=='conflicts_http'
                        if expected_empty:require(export.get('json')=={'empty':True,'suppliers':0},'Unexpected conflicts export contents')
                        else:require(int(export['headers'].get('X-Experiment-Suppliers','-1'))==({'all':15368,'ФОП':7629,'ЮО':7739}[op['scope']]),'XLSX supplier population')
        pair=[('ФОП','A:O'),('ЮО','A:O')] if expected==['all'] else None
        coverage=[]
        for scope in expected:coverage.extend((pair if scope=='all' else [(scope,'A:O'),('ЮО' if scope=='ФОП' else 'ФОП','B:B')])*2)
        require([(r['sheet'],r['range']) for r in row['trace']]==coverage,'source coverage/replay refetch')
    require(len(report.get('controls',[]))==len(expected),'final control Preview missing')
    growth={};points={p['label']:p for p in report['checkpoints']}
    expected_points=set()
    for cycle in range(1,6):
        for scope in expected:
            prefix=f'cycle{cycle}-'+{'all':'all','ФОП':'fop','ЮО':'legal'}[scope]
            for suffix in ['preview','apply','actual-status']+(['conflicts-xlsx','actual-xlsx'] if report['scenario']!='A' else []):expected_points.add(prefix+'-'+suffix)
        expected_points.add(f'cycle{cycle}-final')
    require(set(points)==expected_points and len(points)==len(report['checkpoints']),'checkpoint series incomplete/duplicate')
    for label,p in points.items():
        row=report['cycles'][int(label.split('-')[0].removeprefix('cycle'))-1]
        for mode in ('parallel','quiet'):
            request=p.get(mode+'_http',{});done=request.get('completion',{});memory=p[mode+'_cgroup']
            require(request.get('request_id')==done.get('request_id') and done.get('cleanup_complete'),'checkpoint HTTP identity')
            require(row['start_ns']<=p[mode].get('time_ns',0)<=memory['begin_ns']<=memory['end_ns']<=row['end_ns'],'checkpoint outside cycle')
            require(done.get('end_ns',0)<=memory['begin_ns'],'checkpoint sampled before request cleanup')
    for row in report['cycles']:
        ordered=[]
        for op in row['operations']:
            fields=[('preview','preview_http')]+([('conflicts-xlsx','conflicts_http')] if report['scenario']!='A' else [])+[('apply','apply_http'),('actual-status','actual_status_http')]+([('actual-xlsx','actual_http')] if report['scenario']!='A' else [])
            ordered.extend((op['prefix']+'-'+suffix,op[field]) for suffix,field in fields if field in op)
        for index,(label,request) in enumerate(ordered):
            p=points.get(label)
            if p is None:continue
            end=ordered[index+1][1]['start_ns'] if index+1<len(ordered) else row['end_ns']
            require(request['completion']['end_ns']<=p['parallel_http']['start_ns']<=p['quiet_http']['start_ns'] and p['quiet_cgroup']['end_ns']<=end,'checkpoint assigned to wrong operation')
    for label,p in points.items():
        if not label.startswith('cycle3-'):continue
        target=points.get('cycle5-'+label.split('-',1)[1]);require(target is not None,'stability checkpoint missing')
        if target:
            growth[label]={mode:{metric:target[mode+'_cgroup'][metric]-p[mode+'_cgroup'][metric] for metric in ('current','VmRSS')} for mode in ('parallel','quiet')}
            require(all(v<=GROWTH for values in growth[label].values() for v in values.values()),'unstable '+label)
    require(bool(growth),'stability series absent')
    require(all(p['quiet']['active_ordinary']==0 and not p['quiet']['slot_active'] and not p['quiet']['cache_flight'] and not p['quiet']['bundles']['overflow'] for p in points.values()),'idle/observer evidence incomplete')
    require(all(s['end_ns']<=final['begin_ns'] for s in samples),'external final sample is not last')
    ordinary=report.get('ordinary',{});requests=ordinary.get('requests',[])
    require(not ordinary.get('errors') and len(requests)>=10,'ordinary errors/missing')
    require({r['user'] for r in requests}=={'fixture','sandbox.officer'},'ordinary users missing')
    require(all(r['status']==200 and r['completion']['end_ns']<=final['end_ns'] for r in requests),'ordinary HTTP/final coverage')
    require(all(not any(r['start_ns']<p['quiet_cgroup']['end_ns'] and r['completion']['end_ns']>p['quiet_http']['start_ns'] for r in requests) for p in points.values()),'quiet checkpoint overlaps ordinary request')
    require(all(any(r.get('start_ns',0)<row['end_ns'] and r.get('transport_end_ns',0)>row['start_ns'] for r in requests) for row in report['cycles']),'ordinary load missing from a cycle')
    latency={}
    for path in ('/api/edr-monitoring','/api/health'):
        values=sorted(r['ms'] for r in requests if r['path'].startswith(path));require(bool(values),'ordinary endpoint missing')
        if values:latency[path]={'count':len(values),'p50_ms':statistics.median(values),'p95_ms':values[min(len(values)-1,int(len(values)*.95))]}
    verdict=('RESOURCE_NO_GO' if all(r=='peak/headroom' or r.startswith('unstable ') for r in failures) else 'INCOMPLETE') if failures else 'COMPARATIVE_PASS_NOT_E6_GO'
    return dict(verdict=verdict,failures=failures,
        peak_bytes=peak,effective_limit_bytes=effective,minimum_headroom_bytes=effective-peak,growth=growth,ordinary_latency=latency)
