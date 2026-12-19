"""Only driver/collector control flow. Docker/UID/inspect replies are synthetic."""
from pathlib import Path
from unittest.mock import patch
import ast,copy,hashlib,json,os,subprocess,tempfile,unittest
from validation import v330_ci_driver_v4 as d
from validation.v330_gate_artifacts_v3 import atomic_json,persist
IMAGE='fixture@sha256:'+'0'*64
TRACES=[]

def gate_files(folder):
    folder.mkdir(parents=True)
    ids=['fixture.actual'];value={'status':'PASS','testsRun':1,'expectedCount':1,'complete':True,
      'expectedIds':ids,'collectedIds':ids,'outcomes':[{'id':ids[0],'status':'PASS'}]}
    job={'name':'required','kind':'unittest','relativeResult':'case.json','result':str(folder/'case.json'),'expected':ids}
    atomic_json(folder/'PLAN.json',{'jobs':[job],'strictLinux':False});atomic_json(folder/'case.json',value)
    (folder/'required.log').write_text('owned synthetic fixture',encoding='utf-8')
    persist(folder,{'status':'PASS','sourceUnchanged':True,'jobs':[{**job,'status':'PASS','exitCode':0}]})

def probe_files(folder):
    folder.mkdir(parents=True);files=[]
    for name in ('outcomes.json','resources.json','probe.log','screenshot.png'):
        raw=b'own synthetic driver fixture';(folder/name).write_bytes(raw)
        files.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
    atomic_json(folder/'PROBE-MANIFEST.json',{'uid':10001,'fixtureOnly':True,'files':files})
    atomic_json(folder/'READY.json',{'ready':True})

class DockerReplies:
    def __init__(self,folder,scenario=None):
        self.folder=folder;self.scenario=scenario;self.name='pqm-v330-v3-0123456789abcdef';self.id='a'*64
        self.exit,self.oom=d.expected(scenario or 'gate');self.logs_code=0;self.empty=False
        self.legacy=False;self.inspect_code=0;self.logs_raise=False;self.before_changes={};self.after_changes={};self.calls=0
    def inspected(self):
        value={'Id':self.id,'Name':'/'+self.name,'Created':'2026-12-18T15:00:00Z','Config':{'Image':IMAGE},
          'State':{'Running':False,'ExitCode':self.exit,'OOMKilled':self.oom,'StartedAt':'2026-12-18T15:01:00Z','FinishedAt':'2026-12-18T15:02:00Z'}}
        if self.legacy:return {'State':{'Running':False,'ExitCode':self.exit,'OOMKilled':self.oom}}
        changes=self.before_changes if self.calls%2 else self.after_changes or self.before_changes
        for key,val in changes.items():
            if key in value['State']:value['State'][key]=val
            elif key=='Image':value['Config']['Image']=val
            else:value[key]=val
        return value
    def __call__(self,command,**kwargs):
        assert command[0]=='docker','REAL_EXTERNAL_COMMAND_FORBIDDEN'
        kind=command[1]
        if kind=='create':
            self.name=command[command.index('--name')+1]
            probe_files(self.folder/'probe')if self.scenario else gate_files(self.folder/'gate')
            return subprocess.CompletedProcess(command,0,'fixture-container'if self.legacy else self.id,'')
        if kind in ('start','kill'):return subprocess.CompletedProcess(command,0,'fixture-container','')
        if kind=='wait':return subprocess.CompletedProcess(command,0,str(self.exit)+'\n','')
        if kind=='inspect':
            self.calls+=1
            return subprocess.CompletedProcess(command,self.inspect_code,json.dumps([self.inspected()])if not self.inspect_code else '', 'Error: inspect unavailable'if self.inspect_code else '')
        if kind=='logs':
            if self.logs_raise:raise OSError('forced docker logs transport error')
            return subprocess.CompletedProcess(command,self.logs_code,''if self.logs_code or self.empty else 'owned container output', 'Error: logs unavailable'if self.logs_code else '')
        raise AssertionError('Unmocked Docker command: '+kind)

class DriverCollectorR1(unittest.TestCase):
    def setUp(self):
        base=os.environ.get('PQM_CI_E1_R1_PROOFS')
        if base:
            self.root=Path(base)/self._testMethodName;self.root.mkdir(parents=True,exist_ok=False)
        else:
            temp=tempfile.TemporaryDirectory(prefix='pqm-ci-r1-');self.addCleanup(temp.cleanup);self.root=Path(temp.name)
    @classmethod
    def tearDownClass(cls):
        base=os.environ.get('PQM_CI_E1_R1_PROOFS')
        if base:atomic_json(Path(base)/'SCENARIOS.json',{'actualDockerExecuted':False,'UIDMetadataMocked':True,'scenarios':TRACES})
    def primary(self,label='primary',scenario=None,**changes):
        folder=self.root/label/'run';fake=DockerReplies(folder,scenario)
        for key,value in changes.items():setattr(fake,key,value)
        native=Path.stat;target_spelling=os.path.normcase(str(folder.resolve()))
        def owner(path,*args,**kwargs):
            value=native(path,*args,**kwargs)
            if os.path.normcase(str(path))==target_spelling:
                parts=list(value);parts[4]=10001;return os.stat_result(parts)
            return value
        with patch.object(d.os,'getuid',return_value=10001,create=True),patch.object(Path,'stat',owner),patch.object(d.subprocess,'run',side_effect=fake):
            result=d.run_container(IMAGE,folder,self.root/'closure','fixture-memory','fixture-cpu',scenario)
        TRACES.append({'test':self._testMethodName,'phase':'primary','label':label,'scenario':scenario or 'gate',
          'status':result['status'],'executionStatus':result['executionStatus'],'collectionStatus':result['collectionStatus'],
          'retentionStatus':result['retentionStatus'],'logsExit':result['logs'].get('exitCode'),'actualDockerExecuted':False})
        return folder,fake,result
    def collect(self,folder,fake):
        fake.calls=0
        with patch.object(d.subprocess,'run',side_effect=fake):report=d.collect_existing(folder.parent)
        row=report['results'][0]
        TRACES.append({'test':self._testMethodName,'phase':'always','label':folder.name,'status':report['status'],
          'executionStatus':row.get('executionStatus'),'collectionStatus':row.get('collectionStatus'),
          'retentionStatus':row.get('retentionStatus'),'error':row.get('executionError')or row.get('evidenceError'),'actualDockerExecuted':False})
        return report,row
    def test_protocol_primary_logs_unavailable_exact(self):
        folder,fake,result=self.primary(legacy=True,logs_code=1)
        self.assertEqual(result['status'],'FAIL');self.assertEqual(result['logs']['exitCode'],1)
        self.assertEqual(result['logs']['stderr'],'Error: logs unavailable')
        self.assertIn('MANDATORY_DOCKER_LOGS',result['evidenceError']);self.assertFalse((folder/'container.log').exists())
        self.assertIsNone(result['logs']['logFile'])
    def legacy_collector(self,label,code,oom,logs_code):
        folder=self.root/label/'full-gate';gate_files(folder/'gate')
        name='pqm-v330-v3-0123456789abcdef'
        receipt={'status':'PASS','container':name,'scenario':'gate','waitExitCode':0,'containerExitCode':0,'OOMKilled':False}
        atomic_json(folder/'EXTERNAL-RESULT.json',receipt)
        fake=DockerReplies(folder);fake.legacy=True;fake.exit=code;fake.oom=oom;fake.logs_code=logs_code
        return folder,*self.collect(folder,fake)
    def test_protocol_collector_gate_fail_exact(self):
        folder,report,row=self.legacy_collector('legacy-fail',7,False,0)
        self.assertEqual(report['status'],'FAIL');self.assertEqual(row['containerExitCode'],7);self.assertIn('EXIT_STATUS_MISMATCH',row['executionError'])
    def test_protocol_collector_gate_oom_exact(self):
        folder,report,row=self.legacy_collector('legacy-oom',137,True,0)
        self.assertEqual(report['status'],'FAIL');self.assertEqual(row['containerExitCode'],137);self.assertIs(row['OOMKilled'],True)
        self.assertIn('EXIT_STATUS_MISMATCH',row['executionError'])
    def test_protocol_collector_logs_unavailable_exact(self):
        folder,report,row=self.legacy_collector('legacy-logs',0,False,1)
        self.assertEqual(report['status'],'FAIL');self.assertIn('MANDATORY_DOCKER_LOGS',row['evidenceError'])
        self.assertEqual(row['logs']['stderr'],'Error: logs unavailable');self.assertFalse((folder/'container-always.log').exists())
    def test_gate_positive_primary_and_always(self):
        folder,fake,result=self.primary();self.assertEqual(result['status'],'PASS')
        report,row=self.collect(folder,fake);self.assertEqual(report['status'],'PASS');self.assertEqual(row['retentionStatus'],'NOT_APPLICABLE')
    def test_all_four_retention_scenarios_stay_positive(self):
        for scenario in ('success','fail','kill','oom'):
            with self.subTest(scenario=scenario):
                folder,fake,result=self.primary(scenario,scenario)
                self.assertEqual(result['status'],'PASS');self.assertEqual(result['executionStatus'],'PASS');self.assertEqual(result['retentionStatus'],'PASS')
                report,row=self.collect(folder,fake);self.assertEqual(report['status'],'PASS');self.assertEqual(row['retentionStatus'],'PASS')
    def test_unexpected_gate_failure_or_oom_stays_failure(self):
        for label,code,oom in (('fail',7,False),('oom',137,True)):
            folder,fake,result=self.primary(label,exit=code,oom=oom);self.assertEqual(result['status'],'FAIL')
    def test_current_state_overrides_stale_pass_receipt(self):
        for label,code,oom in (('fail',7,False),('oom',137,True),('oom-flag',0,True)):
            folder,fake,result=self.primary(label);saved=(folder/'EXTERNAL-RESULT.json').read_bytes()
            fake.exit=code;fake.oom=oom;report,row=self.collect(folder,fake)
            self.assertEqual(report['status'],'FAIL');self.assertEqual((folder/'EXTERNAL-RESULT.json').read_bytes(),saved)
    def test_container_id_name_image_and_run_times_must_match(self):
        for label,changes in (('id',{'Id':'b'*64}),('name',{'Name':'/another-container'}),
                              ('image',{'Image':'different@sha256:'+'1'*64}),('restart',{'StartedAt':'2026-12-18T15:03:00Z','FinishedAt':'2026-12-18T15:04:00Z'})):
            folder,fake,result=self.primary(label);fake.before_changes=changes
            report,row=self.collect(folder,fake);self.assertEqual(report['status'],'FAIL')
    def test_state_change_during_log_collection_is_rejected(self):
        folder,fake,result=self.primary();fake.after_changes={'StartedAt':'2026-12-18T15:03:00Z'}
        report,row=self.collect(folder,fake);self.assertEqual(report['status'],'FAIL')
    def test_primary_logs_failure_preserves_execution_result(self):
        folder,fake,result=self.primary(logs_code=1)
        self.assertEqual(result['executionStatus'],'PASS');self.assertEqual(result['collectionStatus'],'FAIL');self.assertEqual(result['status'],'FAIL')
    def test_logs_exception_and_write_failure_are_evidence_failures(self):
        folder,fake,result=self.primary(logs_raise=True)
        self.assertEqual(result['status'],'FAIL');self.assertIn('forced docker logs',result['logs']['error'])
        folder,fake,result=self.primary('write');native=Path.open
        def denied(path,*args,**kwargs):
            if path.name=='container-always.log':raise PermissionError('own forced log write denial')
            return native(path,*args,**kwargs)
        with patch.object(Path,'open',denied):report,row=self.collect(folder,fake)
        self.assertEqual(report['status'],'FAIL');self.assertIn('write denial',row['logs']['error'])
    def test_empty_successful_docker_logs_are_valid(self):
        folder,fake,result=self.primary(empty=True);self.assertEqual(result['status'],'PASS');self.assertEqual((folder/'container.log').stat().st_size,0)
        report,row=self.collect(folder,fake);self.assertEqual(report['status'],'PASS')
    def test_missing_current_inspect_or_artifacts_cannot_pass(self):
        folder,fake,result=self.primary('inspect');fake.inspect_code=1
        report,row=self.collect(folder,fake);self.assertEqual(report['status'],'FAIL')
        folder,fake,result=self.primary('artifacts');(folder/'gate/case.json').unlink()
        report,row=self.collect(folder,fake);self.assertEqual(report['status'],'FAIL')
    def test_missing_run_identity_or_wait_receipt_is_rejected(self):
        for key in ('containerIdentity','waitExitCode','containerId'):
            folder,fake,result=self.primary(key);state=json.loads((folder/'EXTERNAL-RESULT.json').read_bytes());state.pop(key)
            atomic_json(folder/'EXTERNAL-RESULT.json',state);report,row=self.collect(folder,fake);self.assertEqual(report['status'],'FAIL')
    def test_old_log_file_does_not_mask_latest_log_error(self):
        folder,fake,result=self.primary();report,row=self.collect(folder,fake);old=(folder/'container-always.log').read_bytes()
        fake.logs_code=1;report,row=self.collect(folder,fake)
        self.assertEqual(report['status'],'FAIL');self.assertIsNone(row['logs']['logFile']);self.assertEqual((folder/'container-always.log').read_bytes(),old)
    def test_prior_evidence_failure_can_be_rechecked_without_rewriting_receipt(self):
        folder,fake,result=self.primary(logs_code=1);saved=(folder/'EXTERNAL-RESULT.json').read_bytes();fake.logs_code=0
        report,row=self.collect(folder,fake);self.assertEqual(report['status'],'PASS');self.assertEqual((folder/'EXTERNAL-RESULT.json').read_bytes(),saved)
    def test_three_unchanged_driver_routines_retain_exact_ast(self):
        root=Path(__file__).resolve().parent
        trees=[ast.parse((root/name).read_bytes())for name in ('v330_ci_driver_v3.py','v330_ci_driver_v4.py')]
        for name in ('verify_probe','validate_selfcheck','main'):
            nodes=[next(n for n in t.body if isinstance(n,ast.FunctionDef)and n.name==name)for t in trees]
            self.assertEqual(ast.dump(nodes[0],include_attributes=False),ast.dump(nodes[1],include_attributes=False))
