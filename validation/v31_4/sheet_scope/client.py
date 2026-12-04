"""Host-only streaming client; its memory is outside measured server cgroup."""
import base64,contextlib,gzip,hashlib,http.client,json,statistics,threading,time,uuid
from pathlib import Path
from urllib.parse import urlparse

PASSWORD='Synthetic-V311-only!'
class Client:
    def __init__(self,url,output):
        self.url=urlparse(url);self.output=Path(output);self.cookies={}
        if self.url.scheme!='http' or self.url.hostname!='127.0.0.1':raise ValueError('Only published local Docker endpoint allowed')
    def request(self,path,body=None,*,key=None,user='fixture',file=None,ack=True,allow=()):
        rid=uuid.uuid4().hex;headers={'Authorization':'Basic '+base64.b64encode((user+':'+PASSWORD).encode()).decode(),'X-Experiment-Request':rid}
        if user in self.cookies:
            headers.pop('Authorization');headers['Cookie']=self.cookies[user]
        if key:headers['Idempotency-Key']=key
        raw=json.dumps(body,ensure_ascii=False).encode() if body is not None else None
        if raw is not None:headers['Content-Type']='application/json'
        start=time.monotonic_ns();connection=http.client.HTTPConnection(self.url.hostname,self.url.port,timeout=180)
        try:
            connection.request('POST' if raw is not None else 'GET',path,raw,headers)
            response=connection.getresponse();received=0;digest=hashlib.sha256();chunks=[]
            stream=gzip.open(file,'wb',compresslevel=1) if file and str(file).endswith('.gz') else (open(file,'wb') if file else None)
            try:
                while part:=response.read(65536):
                    received+=len(part);digest.update(part)
                    if stream:stream.write(part)
                    else:chunks.append(part)
            finally:
                if stream:stream.close()
            end=time.monotonic_ns();status=response.status;response_headers=dict(response.getheaders())
            if int(response.getheader('Content-Length','-1'))!=received:raise RuntimeError('Incomplete HTTP body')
            if status!=200 and status not in allow:raise RuntimeError(f'Unexpected HTTP {status}: '+b''.join(chunks)[:500].decode(errors='replace'))
            result={'request_id':rid,'path':path,'start_ns':start,'transport_end_ns':end,'ms':(end-start)/1e6,
                'status':status,'bytes':received,'sha256':digest.hexdigest(),'headers':response_headers}
            if stream is None:result['json']=json.loads(b''.join(chunks))
            elif response_headers.get('Content-Type','').startswith('application/json') and not str(file).endswith('.gz'):
                if received>4096:raise RuntimeError('Unexpected large JSON export error')
                result['json']=json.loads(Path(file).read_bytes())
        finally:connection.close()
        if ack:
            if response_headers.get('X-Experiment-Request')!=rid:raise RuntimeError('Request identity mismatch')
            completion=self.request('/api/__scope/done?request='+rid,ack=False)['json']
            if completion['request_id']!=rid or not completion['cleanup_complete'] or not completion['lease_released']:raise RuntimeError('Specific request cleanup/release incomplete')
            result['completion']=completion
        return result
    def post(self,kind,body,**kw):return self.request('/api/__scope/'+kind,body,**kw)
    def key(self):return self.request('/api/__scope/key')['json']['key']
    def login(self,user):
        response=self.request('/api/login',{'username':user,'password':PASSWORD},user=user)
        self.cookies[user]=response['headers']['Set-Cookie'].split(';',1)[0]

class Ordinary:
    def __init__(self,client):
        self.client=client;self.condition=threading.Condition();self.enabled=False;self.stopping=False;self.active=0
        self.records=[];self.errors=[];self.threads=[]
    def start(self):
        for user in ('fixture','sandbox.officer'):
            thread=threading.Thread(target=self.loop,args=(user,),daemon=True);self.threads.append(thread);thread.start()
        self.resume()
    def loop(self,user):
        index=0
        while True:
            with self.condition:
                self.condition.wait_for(lambda:self.enabled or self.stopping)
                if self.stopping:return
                self.active+=1
            try:
                path=('/api/edr-monitoring?page=1&size=100','/api/health')[index%2];index+=1
                result=self.client.request(path,user=user);result['user']=user
                self.records.append(result)
            except Exception as e:self.errors.append(repr(e))
            finally:
                with self.condition:self.active-=1;self.condition.notify_all()
            with self.condition:self.condition.wait_for(lambda:self.stopping or not self.enabled,timeout=.5)
    def resume(self):
        with self.condition:self.enabled=True;self.condition.notify_all()
    def pause(self):
        with self.condition:
            self.enabled=False;self.condition.notify_all()
            if not self.condition.wait_for(lambda:self.active==0,timeout=210):raise TimeoutError('Ordinary request cleanup stuck')
    def stop(self):
        self.pause()
        with self.condition:self.stopping=True;self.condition.notify_all()
        for thread in self.threads:
            thread.join(5)
            if thread.is_alive():raise TimeoutError('Ordinary thread did not stop')

def run_case(client,configuration,scenario,sample,cycles=5):
    scopes={'global':['all'],'fop':['ФОП'],'legal':['ЮО'],'fop-legal':['ФОП','ЮО'],'legal-fop':['ЮО','ФОП']}[configuration]
    result={'configuration':configuration,'scenario':scenario,'cycles_expected':cycles,'cycles':[],'checkpoints':[],
        'errors':[],'ordinary':{},'Linux_E6':False,'kind':'SCOPED_COMPARATIVE_EXPERIMENT'}
    result['fixture']=client.request('/api/__scope/ready')['json']['fixture']
    for user in ('fixture','sandbox.officer'):client.login(user)
    ordinary=Ordinary(client);ordinary.start();trace_offset=0
    def checkpoint(label):
        parallel_http=client.request('/api/__scope/metrics');parallel=parallel_http['json'];parallel_sample=sample()
        ordinary.pause()
        if ordinary.errors:raise RuntimeError('Ordinary HTTP failure: '+ordinary.errors[0])
        quiet_http=client.request('/api/__scope/metrics');quiet=quiet_http['json'];quiet_sample=sample()
        if quiet['slot_active'] or quiet['active_ordinary']:raise RuntimeError('False idle checkpoint')
        result['checkpoints'].append({'label':label,'parallel':parallel,'parallel_http':parallel_http,'parallel_cgroup':parallel_sample,'quiet':quiet,'quiet_http':quiet_http,'quiet_cgroup':quiet_sample})
        ordinary.resume()
    try:
        for cycle in range(1,cycles+1):
            start=time.monotonic_ns();client.post('prepare',{'cycle':cycle});row={'cycle':cycle,'start_ns':start,'operations':[]}
            for scope in scopes:
                prefix=f'cycle{cycle}-'+{'all':'all','ФОП':'fop','ЮО':'legal'}[scope]
                payload={'scope':scope,'prefix':prefix};op={'scope':scope,'prefix':prefix}
                response=client.post('preview',payload,key=client.key(),file=client.output/(prefix+'-http-preview.json.gz'))
                preview=json.loads(bytes.fromhex(response['headers']['X-Experiment-Binding']))
                op.update(preview=preview,preview_http=response,native_summary=json.loads((client.output/(prefix+'-summary.json')).read_text(encoding='utf8')))
                if cycle==1:
                    replay=client.post('preview',payload,key=preview['key'],file=client.output/(prefix+'-replay.json.gz'))
                    if replay['sha256']!=response['sha256'] or 'plan_callback' in replay['completion']:raise RuntimeError('Preview replay rebuilt or changed')
                    op['replays']=[replay]
                checkpoint(prefix+'-preview')
                if scenario!='A':
                    export=client.post('xlsx',{**payload,'mode':'conflicts','token':preview['snapshot_id']},key=client.key(),file=client.output/(prefix+'-conflicts.xlsx'))
                    if export['headers'].get('Content-Type','').startswith('application/json'):(client.output/(prefix+'-conflicts.xlsx')).unlink()
                    op['conflicts_http']=export;checkpoint(prefix+'-conflicts-xlsx')
                applied=client.post('apply',{**payload,'preview':preview},key=client.key());op['apply']=applied['json'];op['apply_http']=applied
                checkpoint(prefix+'-apply')
                op['actual_status_http']=client.request('/api/supplier-edr-sync-status',file=client.output/(prefix+'-actual-status.json.gz'))
                checkpoint(prefix+'-actual-status')
                if scenario!='A':
                    export=client.post('xlsx',{**payload,'mode':'actual','token':op['apply']['snapshot_id']},key=client.key(),file=client.output/(prefix+'-actual.xlsx'))
                    if export['headers'].get('Content-Type','').startswith('application/json'):(client.output/(prefix+'-actual.xlsx')).unlink()
                    op['actual_http']=export;checkpoint(prefix+'-actual-xlsx')
                # Dedicated replay in first cycle, never counted as new work.
                if cycle==1:
                    replay_apply=client.post('apply',{**payload,'preview':preview},key=op['apply']['key'])
                    if replay_apply['json']!=op['apply'] or 'actual_callback' in replay_apply['completion']:raise RuntimeError('Apply replay wrote/rebuilt')
                    op['replays'].append(replay_apply)
                row['operations'].append(op)
            ordinary.pause();saved=client.post('checkpoint',{'cycle':cycle})['json'];row['trace']=saved['trace'][trace_offset:];trace_offset=len(saved['trace'])
            row.update(audit=saved['audit'],retained=saved['retained']);ordinary.resume()
            checkpoint(f'cycle{cycle}-final');row['end_ns']=time.monotonic_ns();result['cycles'].append(row)
            (client.output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
        result['controls']=[]
        for scope in scopes:
            prefix='control-'+{'all':'all','ФОП':'fop','ЮО':'legal'}[scope]
            control=client.post('preview',{'scope':scope,'prefix':prefix},key=client.key(),file=client.output/(prefix+'-preview.json.gz'))
            summary=json.loads((client.output/(prefix+'-summary.json')).read_text(encoding='utf8'))
            if summary.get('planned_business_field_changes')!=0:raise RuntimeError('Control Preview still has permitted business changes')
            result['controls'].append(control)
        result['status']='COMPLETE'
    except BaseException as error:
        result['status']='INCOMPLETE';result['errors'].append(repr(error));raise
    finally:
        ordinary.stop();result['ordinary']={'requests':ordinary.records,'errors':ordinary.errors}
        result['finished_ns']=time.monotonic_ns();result['final_cgroup']=sample()
        (client.output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return result
