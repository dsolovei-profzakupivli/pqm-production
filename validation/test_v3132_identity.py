"""Kernel/Docker adapters mocked; no actual Linux acceptance or Docker operations."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from validation import v3132_evidence as evidence
from validation import v3132_cgroup_sampler as sampler
from validation.v3132_validator_fixtures import make,SHA,TREE,RUN,ATTEMPT

class CaptureIdentity(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.ctx=make(self.folder);(self.folder/'resource-context.json').unlink()
        self.docker=json.loads((self.folder/'container-before.json').read_text())[0]
        self.process={**self.ctx,'pid':123,'namespace_pid':1,'cgroup_path':self.ctx['host_cgroup_path']}
        self.git_sha=SHA;self.git_tree=TREE
    def capture(self):
        def check(command,*a,**kw):
            if command[0]=='git':return ((self.git_tree if command[-1]=='HEAD^{tree}' else self.git_sha)+'\n').encode()
            self.assertEqual(command,['docker','inspect','server']);return json.dumps([self.docker]).encode()
        with patch.object(evidence.subprocess,'check_output',side_effect=check),patch.object(evidence,'process',return_value=self.process),patch.object(evidence,'Path',return_value=SimpleNamespace(stat=lambda:SimpleNamespace(st_ino=100))):
            return evidence.capture('server',SHA,TREE,RUN,ATTEMPT,'A',self.folder,self.folder/'github-output.txt')
    def test_capture_uses_live_git_docker_and_process_not_tested_tree(self):
        (self.folder/'tested-tree.txt').write_text('c'*40)
        value=self.capture();self.assertEqual(value['tree'],TREE);self.assertEqual(value['id'],evidence.identity_id(value))
        self.assertEqual(value['host_pid'],123);self.assertEqual(value['start_ticks'],self.ctx['start_ticks'])
        self.assertEqual(json.loads((self.folder/'github-output.txt').read_text().split('=',1)[1]),value)
    def test_wrong_checkout_tree_fails(self):
        self.git_tree='c'*40
        with self.assertRaisesRegex(ValueError,'tree'):self.capture()
    def test_wrong_checkout_sha_fails(self):
        self.git_sha='c'*40
        with self.assertRaisesRegex(ValueError,'SHA'):self.capture()
    def test_container_labels_wrong_attempt_fail(self):
        self.docker['Config']['Labels']['pqm.attempt']='3'
        with self.assertRaisesRegex(ValueError,'labels'):self.capture()
    def test_restarted_container_fails_capture(self):
        self.docker['RestartCount']=1
        with self.assertRaisesRegex(ValueError,'fresh'):self.capture()
    def test_different_clock_namespace_fails(self):
        self.process['time_ns']=101
        with self.assertRaisesRegex(ValueError,'clocks'):self.capture()
    def test_observer_rejects_same_pid_new_start_time(self):
        self.process['start_ticks']+=1
        with patch.object(evidence,'process',return_value=self.process):
            with self.assertRaisesRegex(ValueError,'start_ticks'):evidence.observed(self.ctx,'external')

class FinalSampler(unittest.TestCase):
    def test_final_read_after_stop_flag_captures_late_peak(self):
        with tempfile.TemporaryDirectory() as temp:
            folder=Path(temp);ctx=make(folder)
            initial=json.loads((folder/'external-cgroup-samples.jsonl').read_text().splitlines()[0]);count=[0]
            def sample(*a,**kw):
                count[0]+=1;value=copy.deepcopy(initial);value['peak']=1800000000 if count[0]>1 else 1400000000;return value
            def stop(_):(folder/'sampler.stop').touch()
            with patch.dict(os.environ,{'PQM_RESOURCE_EXPECTED_CONTEXT':json.dumps(ctx)}),patch.object(sampler.evidence,'sample',side_effect=sample),patch.object(sampler.time,'sleep',side_effect=stop),patch.object(sys,'argv',['sampler','--pid','123','--output',str(folder)]):
                self.assertEqual(sampler.main(),0)
            result=json.loads((folder/'external-sampler-result.json').read_text())
            self.assertEqual(result['samples'],2);self.assertTrue(result['final_sample']['final']);self.assertEqual(result['final_sample']['memory.peak'],1800000000)

if __name__=='__main__':unittest.main()
