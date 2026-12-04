"""Contract units and small local HTTP smoke; never Linux resource acceptance."""
import copy,json,os,socket,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from client import Client,run_case
from linux_metrics import Cgroup,assess,LIMIT

def evidence():
    sample=dict(limit=LIMIT,effective_limit=LIMIT,swap_max=0,swap=0,events={'oom':0,'oom_kill':0},peak=1_000_000_000,current=400_000_000,VmRSS=350_000_000,begin_ns=1,end_ns=2)
    report=dict(status='COMPLETE',errors=[],cycles=[],checkpoints=[],configuration='fop',scenario='A',controls=[{}],ordinary={'errors':[],'requests':[]})
    for cycle in range(1,6):
        start=cycle*100000;prefix=f'cycle{cycle}-fop'
        def request(kind,offset,callback=None):
            rid=f'{cycle}-{kind}';at=start+offset
            done=dict(request_id=rid,scope='ФОП',prefix=prefix,cycle=cycle,kind=kind,begin_ns=at,end_ns=at+10,cleanup_complete=True,lease_released=True)
            if callback:done[callback]={'rows':7637}
            return dict(request_id=rid,start_ns=at,transport_end_ns=at+8,status=200,completion=done)
        op=dict(scope='ФОП',prefix=prefix,preview={'key':str(cycle),'snapshot_id':str(cycle)},preview_http=request('preview',100,'plan_callback'),apply_http=request('apply',1000,'actual_callback'),actual_status_http=request('actual-status',2000))
        report['cycles'].append(dict(cycle=cycle,start_ns=start,end_ns=start+9000,operations=[op],trace=[{'sheet':s,'range':r} for s,r in [('ФОП','A:O'),('ЮО','B:B')]*2]))
        for suffix,offset in [('fop-preview',200),('fop-apply',1200),('fop-actual-status',2200),('final',3000)]:
            point={'label':f'cycle{cycle}-{suffix}'}
            for mode,delta in [('parallel',0),('quiet',20)]:
                at=start+offset+delta;rid=f'{cycle}-{suffix}-{mode}'
                point[mode]=dict(active_ordinary=0,slot_active=False,cache_flight=False,bundles={'overflow':False},time_ns=at+1)
                point[mode+'_http']=dict(request_id=rid,start_ns=at,completion=dict(request_id=rid,cleanup_complete=True,end_ns=at+2))
                memory=copy.deepcopy(sample);memory.update(begin_ns=at+3,end_ns=at+4);point[mode+'_cgroup']=memory
            report['checkpoints'].append(point)
        for user,path in [('fixture','/api/health'),('sandbox.officer','/api/edr-monitoring')]:
            report['ordinary']['requests'].append(dict(user=user,path=path,status=200,ms=10,start_ns=start+101,transport_end_ns=start+108,completion={'end_ns':start+109}))
    inspect={'HostConfig':{'Memory':LIMIT,'MemorySwap':LIMIT},'State':{'OOMKilled':False}}
    final=copy.deepcopy(sample);final.update(begin_ns=900001,end_ns=1000000)
    return report,[copy.deepcopy(sample),copy.deepcopy(sample)],final,inspect

class ContractTests(unittest.TestCase):
    def test_complete_contract(self):self.assertEqual(assess(*evidence())['verdict'],'COMPARATIVE_PASS_NOT_E6_GO')
    def test_missing_external_sample_rejected(self):
        r,s,f,i=evidence();self.assertEqual(assess(r,[],None,i)['verdict'],'INCOMPLETE')
    def test_mocked_local_sample_is_not_linux_evidence(self):
        r,s,f,i=evidence();self.assertEqual(assess(r,[{}],{},i)['verdict'],'INCOMPLETE')
    def test_peak_excess_rejected(self):
        r,s,f,i=evidence();f['peak']=1_600_000_001;self.assertEqual(assess(r,s,f,i)['verdict'],'RESOURCE_NO_GO')
    def test_existing_e6_page_rounding_and_actual_headroom(self):
        r,s,f,i=evidence()
        for record in s+[f]:record.update(limit=1_999_998_976,effective_limit=1_999_998_976)
        self.assertEqual(assess(r,s,f,i)['verdict'],'COMPARATIVE_PASS_NOT_E6_GO')
        f['peak']=1_600_000_000
        self.assertEqual(assess(r,s,f,i)['verdict'],'RESOURCE_NO_GO')
    def test_parent_limit_and_peak_reset_are_rejected(self):
        r,s,f,i=evidence();f['effective_limit']=1_500_000_000;self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
        r,s,f,i=evidence();s[0]['peak']=1_100_000_000;self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_growth_excess_rejected(self):
        r,s,f,i=evidence();r['checkpoints'][-1]['quiet_cgroup']['VmRSS']+=64*1024*1024+1
        self.assertEqual(assess(r,s,f,i)['verdict'],'RESOURCE_NO_GO')
    def test_replay_cannot_count_as_new_preview(self):
        r,s,f,i=evidence();r['cycles'][-1]['operations'][0]['preview']=r['cycles'][0]['operations'][0]['preview']
        self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_moved_http_evidence_rejected(self):
        r,s,f,i=evidence();r['cycles'][-1]['operations'][0]['preview_http']=r['cycles'][0]['operations'][0]['preview_http']
        self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_missing_callback_rejected(self):
        r,s,f,i=evidence();r['cycles'][0]['operations'][0]['preview_http']['completion'].pop('plan_callback')
        self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_wrong_source_coverage_rejected(self):
        r,s,f,i=evidence();r['cycles'][0]['trace'][1]['range']='A:O';self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_swap_oom_and_http_errors_rejected(self):
        for change in ('swap','oom','ordinary'):
            r,s,f,i=evidence()
            if change=='swap':f['swap']=1
            elif change=='oom':f['events']['oom']=1
            else:r['ordinary']['requests'][0]['status']=500
            self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_missing_xlsx_cannot_pass(self):
        r,s,f,i=evidence();r['scenario']='conflicts';self.assertEqual(assess(r,s,f,i)['verdict'],'INCOMPLETE')
    def test_cgroup_reader_uses_external_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);proc=root/'proc/123';proc.mkdir(parents=True);cg=root/'cg/test';cg.mkdir(parents=True)
            (proc/'cgroup').write_text('0::/test\n');(proc/'status').write_text('VmRSS: 2 kB\nVmHWM: 3 kB\n');(proc/'smaps_rollup').write_text('Pss: 1 kB\nAnonymous: 2 kB\n')
            for k,v in {'memory.stat':'anon 2048\nfile 1024\n','memory.events':'oom 0\noom_kill 0\n','memory.current':'3072','memory.peak':'4096','memory.max':str(LIMIT),'memory.swap.current':'0','memory.swap.max':'0'}.items():(cg/k).write_text(v)
            sample=Cgroup(123,root/'cg',root/'proc').sample();self.assertEqual((sample['peak'],sample['VmRSS'],sample['Pss']),(4096,2048,1024))

class HTTPProtocolSmoke(unittest.TestCase):
    def test_two_independent_user_operations_and_cleanup(self):
        output=Path(os.environ['PQM_SCOPE_OUTPUT'])/'http-protocol-smoke';output.mkdir(parents=True,exist_ok=False)
        with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        env=dict(os.environ,PQM_SCOPE_OUTPUT=str(output),PQM_SCOPE_WORK=str(output/'work'))
        with (output/'server-console.log').open('w',encoding='utf8') as log:
            proc=subprocess.Popen([sys.executable,'-B',str(Path(__file__).with_name('service.py')),'--configuration','fop-legal','--scenario','conflicts','--smoke','--port',str(port)],env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                client=Client(f'http://127.0.0.1:{port}',output);deadline=time.monotonic()+45
                while True:
                    try:client.request('/api/__scope/ready');break
                    except (OSError,ConnectionError):
                        if proc.poll() is not None or time.monotonic()>deadline:self.fail('Local HTTP readiness failed: '+(output/'server-console.log').read_text(encoding='utf8')[-2000:])
                        time.sleep(.05)
                result=run_case(client,'fop-legal','conflicts',lambda:{'status':'LOCAL_PROTOCOL_ONLY_NO_CGROUP'},cycles=2)
                self.assertEqual(result['status'],'COMPLETE');self.assertFalse(result['ordinary']['errors'])
                self.assertEqual([len(r['operations']) for r in result['cycles']],[2,2])
                self.assertTrue(all(r['quiet']['slot_active'] is False for r in result['checkpoints']))
                self.assertTrue(all('plan_callback' in op['preview_http']['completion'] for row in result['cycles'] for op in row['operations']))
            finally:
                proc.terminate()
                try:proc.wait(20)
                except subprocess.TimeoutExpired:proc.kill();proc.wait();self.fail('Local service did not terminate')

if __name__=='__main__':unittest.main(verbosity=2)
