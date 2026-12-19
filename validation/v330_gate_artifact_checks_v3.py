"""Local artifact checks; actual Docker/mount/OOM selfcheck remains Linux-only."""
from pathlib import Path
import copy,json,tempfile,unittest,subprocess,sys,time,hashlib
from validation.v330_gate_artifacts_v3 import atomic_json,persist,verify
from validation.v330_gate_outer_checks_v3 import sample
class ArtifactChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='pqm-artifact-fixture-');self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        job={'name':'required','kind':'unittest','relativeResult':'case.json','result':str(self.root/'case.json'),'expected':['required.actual']}
        atomic_json(self.root/'PLAN.json',{'jobs':[job],'strictLinux':False})
        atomic_json(self.root/'case.json',sample(['required.actual']));(self.root/'required.log').write_text('actual log',encoding='utf-8')
        self.report={'status':'PASS','sourceUnchanged':True,'jobs':[{**job,'status':'PASS','exitCode':0}]};persist(self.root,self.report)
    def test_complete_artifacts_are_verified(self):self.assertEqual(verify(self.root)['status'],'PASS')
    def test_missing_json_log_or_manifest_fails(self):
        for name in ('case.json','required.log','ARTIFACTS.json'):
            path=self.root/name;raw=path.read_bytes();path.unlink()
            with self.assertRaises((AssertionError,FileNotFoundError)):verify(self.root)
            path.write_bytes(raw)
    def test_missing_job_or_actual_outcomes_fails(self):
        report=copy.deepcopy(self.report);report['jobs']=[];persist(self.root,report)
        with self.assertRaisesRegex(AssertionError,'MISSING_REQUIRED_JOBS'):verify(self.root)
        value=sample(['required.actual']);value['outcomes']=[];atomic_json(self.root/'case.json',value);persist(self.root,self.report)
        with self.assertRaises(AssertionError):verify(self.root)
    def test_bytes_changed_after_inventory_fails(self):
        (self.root/'required.log').write_text('changed',encoding='utf-8')
        with self.assertRaisesRegex(AssertionError,'ARTIFACT_BYTES_MISMATCH'):verify(self.root)
    def test_failure_and_partial_progress_cannot_be_pass(self):
        for status in ('FAIL','RUNNING','ERROR'):
            persist(self.root,{**self.report,'status':status})
            with self.assertRaisesRegex(AssertionError,'GATE_NOT_COMPLETE_PASS'):verify(self.root)
    def test_written_files_survive_local_failure_and_process_kill(self):
        # Local filesystem proof only. Docker bind mount/UID/OOM remains an
        # explicitly mandatory, unexecuted Linux selfcheck.
        for kind in ('failure','kill'):
            marker=self.root/(kind+'.json')
            code="import json,os,pathlib,sys,time\np=pathlib.Path(sys.argv[1])\nwith p.open('w')as h:json.dump({'persisted':True},h);h.flush();os.fsync(h.fileno())\n"+('os._exit(7)'if kind=='failure'else 'time.sleep(30)')
            child=subprocess.Popen([sys.executable,'-B','-c',code,str(marker)])
            try:
                end=time.monotonic()+10
                while not marker.is_file():
                    if time.monotonic()>end:self.fail('Local child did not persist evidence')
                    time.sleep(.02)
                if kind=='kill':child.kill()
                child.wait(timeout=10)
                self.assertNotEqual(child.returncode,0);self.assertEqual(json.loads(marker.read_bytes()),{'persisted':True})
            finally:
                if child.poll()is None:child.kill();child.wait()
    def test_browser_missing_required_screenshot_fails(self):
        from validation.v330_gate_accounting_v3 import check
        job={'name':'browser-reader','kind':'json','result':str(self.root/'browser.json')}
        data={'status':'PASS','fixtureExit':0,'pageErrors':[],'themes':{'light':{},'dark':{}}}
        for name in ('reader-light.png','reader-dark.png','admin-light.png','admin-dark.png'):(self.root/name).write_bytes(b'own representative image')
        check(job,data,0);(self.root/'admin-dark.png').unlink()
        with self.assertRaisesRegex(AssertionError,'SCREENSHOTS_MISSING'):check(job,data,0)
    def test_retention_header_cannot_replace_actual_files_and_inspect(self):
        from validation.v330_ci_driver_v3 import validate_selfcheck
        image='fixture@sha256:'+'0'*64;rows=[]
        for scenario in ('success','fail','kill','oom'):
            folder=self.root/('selfcheck-'+scenario);probe=folder/'probe';probe.mkdir(parents=True)
            files=[]
            for name in ('outcomes.json','resources.json','probe.log','screenshot.png'):
                raw=b'own synthetic retention validator fixture';(probe/name).write_bytes(raw)
                files.append({'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
            atomic_json(probe/'PROBE-MANIFEST.json',{'uid':10001,'fixtureOnly':True,'files':files});atomic_json(probe/'READY.json',{'ready':True})
            inspected={'State':{'Running':False,'ExitCode':0 if scenario=='success'else 7 if scenario=='fail'else 137,'OOMKilled':scenario=='oom'},
                'Config':{'User':'10001:10001','Image':image},'HostConfig':{'ReadonlyRootfs':True,'NetworkMode':'none'},
                'Mounts':[{'Type':'bind','Destination':'/evidence','Source':str(folder),'RW':True},{'Type':'bind','Destination':'/gate-inputs/closure','RW':False}]}
            atomic_json(folder/'container-inspect.json',[inspected]);rows.append({'scenario':scenario,'status':'PASS'})
        atomic_json(self.root/'RETENTION-SELF-CHECK.json',{'status':'PASS','image':image,'results':rows})
        validate_selfcheck(self.root,image)
        path=self.root/'selfcheck-oom/container-inspect.json';saved=path.read_bytes();path.unlink()
        with self.assertRaises(FileNotFoundError):validate_selfcheck(self.root,image)
        path.write_bytes(saved);value=json.loads(saved);value[0]['State']['OOMKilled']=False;atomic_json(path,value)
        with self.assertRaisesRegex(AssertionError,'ACTUAL_CONTAINER_STATE'):validate_selfcheck(self.root,image)
