"""Synthetic complete CLI evidence, never an actual Linux acceptance result."""
import copy
import hashlib
import json
from pathlib import Path
from validation.v3132_evidence import identity_id,VERSION
from validation.v3132_resource_contract import phases,workload
SHA='a'*40
TREE='b'*40
RUN='123456'
ATTEMPT='2'


def make(folder,group='A'):
    ctx={'contract':VERSION,'mode':'linux','sha':SHA,'tree':TREE,'run_id':RUN,'attempt':ATTEMPT,'scenario':group,
        'session':hashlib.sha256(group.encode()).hexdigest()[:32],'container_id':'c'*64,'image_id':'sha256:'+'d'*64,
        'docker_started_at':'2026-12-02T12:00:00Z','host_pid':123,'namespace_pid':1,'start_ticks':12345,
        'pid_ns':99,'time_ns':100,'boot_id':'00000000-0000-0000-0000-000000000001','cgroup_dev':1,'cgroup_ino':22,
        'peak_lock_ino':88,'host_cgroup_path':'0::/docker/server','namespace_cgroup_path':'0::/'}
    ctx['id']=identity_id(ctx);epoch='d'*32;w=workload(group);counter=[0]
    def write(name,value):
        (folder/name).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
    def obs(role='server'):
        return {'pid':ctx['host_pid'] if role=='external' else 1,'namespace_pid':1,
            **{key:ctx[key] for key in ('start_ticks','pid_ns','time_ns','boot_id','cgroup_dev','cgroup_ino')},
            'cgroup_path':ctx['host_cgroup_path'] if role=='external' else ctx['namespace_cgroup_path']}
    def memory(ns,peak=1400000000,role='server'):
        return {'identity_id':ctx['id'],'source':role,'observed':obs(role),'peak_lock_ino':88,
            'read_started_ns':ns-2,'peak_before_ns':ns,'peak_after_ns':ns+1,'read_finished_ns':ns+3,
            'read_started':1 if ns<1000000000 else 200,'read_finished':1.1 if ns<1000000000 else 200.1,
            'current':1000000000,'peak':peak,'max':2000000000,'swap_max':0,'swap_current':0,
            'events':{'oom':0,'oom_kill':0,'oom_group_kill':0},'stat':{'anon':900000000,'file':90000000},
            'VmRSS':900000000,'VmHWM':1100000000,'time':1}
    def http(start,end,path='/api/supplier-edr-sync/preview',status=200,data=None,method='POST',op=None,size=1000):
        counter[0]+=1;rid=f'{counter[0]:032x}'
        return {'identity_id':ctx['id'],'request_id':rid,'received_request_id':rid,
            'provenance':{'identity_id':ctx['id'],'observed':obs()},'method':method,'path':path,'status':status,
            'started_ns':start,'finished_ns':end,'operation_key':op or (epoch+':1796242000:'+rid if method=='POST' else None),
            'request_data':{} if data is None and method=='POST' else data,'body_bytes':size,'body_sha256':'e'*64}
    def state(ns,busy=False):return {'identity_id':ctx['id'],'epoch':epoch,'memory':memory(ns),
        'busy':busy,'control':{'heavy_max':1},'snapshot_bytes':100,'receipt_bytes':100}
    names=phases(group);events=[];base=10000000000
    for index,name in enumerate(names):
        t=base+index*1000000000;start=t+800000000;end=t+900000000
        event={'identity_id':ctx['id'],'name':name,'time':index+2,'started_ns':start,'finished_ns':end,'server':state(start+100, name=='concurrent_rejections')}
        if name.endswith('_preview') or name=='control_preview_after_apply':
            event.update(http=http(t+100000000,t+700000000),suppliers=w['suppliers'],details_complete=True,
                summary={'conflicts_unique_suppliers':w['conflicts'],'business_change_suppliers':w['business'],'no_business_change_suppliers':14000 if group=='B' else 0},
                expected_actual_suppliers=w['actual'],source_fingerprint='1'*64,state_digest='2'*64,snapshot_id='preview-'+name)
        elif name.endswith('_conflicts') or name.endswith('_xlsx'):
            mode='conflicts' if name.endswith('_conflicts') else 'actual'
            token='preview-cycle_'+name.split('_')[1]+'_preview' if mode=='conflicts' else 'actual-token'
            payload={'snapshot_id':token,'mode':mode,'category':'all','search':''}
            first=http(t+100000000,t+350000000,'/api/supplier-edr-sync/conflicts.xlsx',data=payload,size=2000)
            replay=http(t+400000000,t+600000000,'/api/supplier-edr-sync/conflicts.xlsx',data=payload,op=first['operation_key'],size=2000)
            n=w['conflicts'] if mode=='conflicts' else w['actual']
            event.update(http=first,replay_http=replay,xlsx_bytes=2000,worksheet_rows=[n+1,n*2+1])
        elif name=='apply_completed':
            payload={'confirmed':True,'source_fingerprint':'1'*64,'state_digest':'2'*64}
            first=http(t+100000000,t+300000000,'/api/supplier-edr-sync',202,payload)
            event.update(http=first,duplicate_http=http(t+350000000,t+400000000,'/api/supplier-edr-sync',409,payload,op=first['operation_key']),
                status_http=http(t+500000000,t+700000000,'/api/supplier-edr-sync-status',method='GET'),
                busy_http_results=[http(t+405000000,t+425000000,status=409),http(t+430000000,t+450000000,'/api/supplier-edr-sync/conflicts.xlsx',409)],
                completion={'last_result':'completed','stage':'completed','error':None,'running':False,'processed':w['suppliers']},actual_snapshot_id='actual-token')
        elif name=='all_conflicts_apply_correctly_blocked':
            event.update(http=http(t+100000000,t+700000000,'/api/supplier-edr-sync',409),reason='Немає готових до застосування записів')
        elif name=='concurrent_rejections':
            held_end=base+(index+1)*1000000000+700000000
            held_start=t+10000000
            event['http_results']=[http(t+100000000+i*10000000,t+150000000+i*10000000,status=409) for i in range(4)]
            held_http=http(held_start,held_end)
        elif name=='error_released':event['http']=http(t+100000000,t+700000000,status=409)
        events.append(event)
        if name=='held_preview':event['http']=held_http
    finished=events[-1]['finished_ns']+1000000000
    clock={**obs(),'start_ticks':54321,'cgroup_ino':33}
    ordinary=[];initial=next(e for e in events if e['name']=='initial_preview')['http']
    for i in range(10):
        path='/api/edr-monitoring?page=1&size=100' if i%2==0 else '/api/health'
        h=http(initial['started_ns']+i*1000,initial['started_ns']+100000+i*1000,path,method='GET')
        ordinary.append({'user':i%2+1,'path':path,'status':200,'ms':.1,'started':20+i,'registry_total':w['registry'],'http':h})
    def external(ns,peak,final=False):
        value=memory(ns,peak,'external');value.update(pid=123,final=final)
        for k in ('current','peak','max','stat','events'):value['memory.'+k]=value[k]
        value['memory.swap.max']=0;value['memory.swap.current']=0
        return value
    first=external(2000,1400000000);sealed_ns=finished+1000000
    collector=memory(sealed_ns+2000000,1500000000,'external');last=external(sealed_ns+3000000,1500000000,True)
    write('resource-context.json',ctx);(folder/'tested-sha.txt').write_text(SHA);(folder/'tested-tree.txt').write_text(TREE)
    labels={'pqm.sha':SHA,'pqm.tree':TREE,'pqm.run':RUN,'pqm.attempt':ATTEMPT,'pqm.scenario':group}
    for name,running in [('container-before.json',True),('container-after.json',True),('container-stopped.json',False)]:
        write(name,[{'Id':ctx['container_id'],'Image':ctx['image_id'],'RestartCount':0,'Config':{'Labels':labels},
            'HostConfig':{'Memory':2000000000,'MemorySwap':2000000000},
            'State':{'Pid':123 if running else 0,'StartedAt':ctx['docker_started_at'],'Running':running,'OOMKilled':False,'Error':''}}])
    write('client-after.json',[{'State':{'Running':False,'ExitCode':0,'OOMKilled':False}}])
    write('server-ready.json',{'identity_id':ctx['id'],'pid':1,'epoch':epoch,'smoke_only':False,'group':group,'source_mode':'native_grid',
        'preview_suppliers':15227,'warm_suppliers':15603,'expected_conflicts':w['conflicts'],'expected_business':w['business'],'memory':memory(1000)})
    write('client-result.json',{'identity_id':ctx['id'],'client_clock':clock,'success':True,'group':group,'smoke_only':False,
        'required_memory_limit':2000000000,'swap_max':0,'reserve_bytes':400000000,'finished_at':180,'finished_ns':finished})
    write('ordinary-requests.json',{'identity_id':ctx['id'],'client_clock':clock,'errors':[],'requests':ordinary})
    write('scenarios.json',events)
    (folder/'cgroup-samples.jsonl').write_text(json.dumps(memory(3000))+'\n')
    from validation.v3132_operation_contract import PREVIEW,APPLY,XLSX
    phase_records=[];span_count=0
    for event in events:
        h=event.get('http')
        if not h:continue
        kind=('preview' if h['status']==200 and h['path'].endswith('/preview') else
              'xlsx' if h['status']==200 and h['path'].endswith('.xlsx') else
              'apply' if event['name']=='apply_completed' else
              'blocked' if event['name']=='all_conflicts_apply_correctly_blocked' else None)
        if not kind:continue
        event['operation_started_ns']=h['started_ns']-10000
        ns=h['started_ns']+10000
        req={k:h[k] for k in ('request_id','operation_key','path')}
        def emit(name,edge,sid,**extra):
            phase_records.append({'identity_id':ctx['id'],'pid':1,'thread':42,'phase':name,'edge':edge,
                'span_id':sid,'request':req.copy(),'at_ns':ns,'memory':memory(ns+10),**extra})
        if kind=='preview':
            span_count+=1;execution=f'{span_count:032x}';emit('preview_execution','begin',execution);ns+=10000
            order=['source_snapshot','grid_parse','source_normalize_fingerprint','plan_projection','state_digest','localize_details','review_cards','decorate']
        elif kind=='apply':order=['source_snapshot','grid_parse','source_normalize_fingerprint','plan_projection','state_digest','http_json','apply_transaction','decorate']
        elif kind=='blocked':order=['source_snapshot','grid_parse','source_normalize_fingerprint','plan_projection','state_digest','http_json']
        else:order=['snapshot_select_decode','xlsx']
        for name in order:
            span_count+=1;sid=f'{span_count:032x}';emit(name,'begin',sid);ns+=10000
            emit(name,'end',sid,completed=True);ns+=10000
        if kind=='preview':emit('preview_execution','end',execution,completed=True);ns+=10000
        if kind in {'preview','apply'}:
            span_count+=1;sid=f'{span_count:032x}';emit('snapshot_encode_publish','begin',sid);ns+=10000
            emit('snapshot_encode_publish','end',sid,completed=True,snapshot_id=event['snapshot_id'] if kind=='preview' else event['actual_snapshot_id']);ns+=10000
        if kind=='preview':
            span_count+=1;sid=f'{span_count:032x}';emit('http_json','begin',sid);ns+=10000;emit('http_json','end',sid,completed=True)
    phase_records.sort(key=lambda v:v['at_ns'])
    for sequence,value in enumerate(phase_records,1):value['sequence']=sequence
    (folder/'phase-markers.jsonl').write_text(''.join(json.dumps(v)+'\n' for v in phase_records))
    write('scenarios.json',events)
    write('server-sealed.json',{'internal_sampler_stopped':True,'internal_sampler_error':None,'internal_samples':1,'identity_id':ctx['id'],'sealed_ns':sealed_ns,'busy':False,'memory':memory(sealed_ns+100)})
    write('seal-receipt.json',{'identity_id':ctx['id'],'client_clock':clock,'http_status':200,'finished_ns':sealed_ns+1000000,'provenance':{'identity_id':ctx['id'],'observed':obs()}})
    write('collector-final.json',collector)
    (folder/'external-cgroup-samples.jsonl').write_text(json.dumps(first)+'\n'+json.dumps(last)+'\n')
    write('external-sampler-result.json',{'identity_id':ctx['id'],'success':True,'samples':2,'final_sample':last})
    return ctx
