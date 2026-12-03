"""Independent-probe regressions: actual public CLI, synthetic evidence only."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from validation.v3132_validator_fixtures import make,SHA,TREE,RUN,ATTEMPT
from validation.v3132_diagnostic_contract import live_watchdog,MAX_GAP_NS
from validation.v3132_diagnostic_guard import run_guard
import validation.test_v3132_diagnostics as prior_diagnostics

PROBES=[]


def read(folder,name):return json.loads((folder/name).read_text(encoding='utf-8'))
def write(folder,name,value):(folder/name).write_text(json.dumps(value),encoding='utf-8')


class DiagnosticEvidenceFixes(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.ctx=make(self.folder,'B',diagnostic_cycles=20)

    def cli(self,complete=False):
        env=dict(os.environ,PQM_RESOURCE_EXPECTED_CONTEXT=json.dumps(self.ctx))
        proc=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('v3132_diagnostic_report.py')),
            '--output',str(self.folder),'--expected-sha',SHA,'--expected-tree',TREE,'--run-id',RUN,'--run-attempt',ATTEMPT],
            env=env,capture_output=True,text=True,timeout=15)
        result=read(self.folder,'diagnostic-result.json')
        PROBES.append({'case':self._testMethodName,'group':self.ctx['scenario'],'expected_complete':complete,
                       'status':result['status'],'exit_code':proc.returncode,'error':result.get('error')})
        if os.environ.get('PQM_DIAGNOSTIC_FIX_PROBES'):
            Path(os.environ['PQM_DIAGNOSTIC_FIX_PROBES']).write_text(json.dumps(PROBES,indent=2))
        self.assertEqual(result['status'],'DIAGNOSTIC_COMPLETE' if complete else 'DIAGNOSTIC_INCOMPLETE',result)
        self.assertEqual(proc.returncode,0 if complete else 2,(proc.stdout,proc.stderr))
        self.assertFalse(result['resource_go'])
        return result

    def points(self,mutate):
        path=self.folder/'diagnostics.jsonl';values=[json.loads(v) for v in path.read_text().splitlines()]
        mutate(values);path.write_text(''.join(json.dumps(v)+'\n' for v in values))
        receipts=read(self.folder,'diagnostic-points.json')
        by={p['checkpoint_id']:p for p in values}
        for item in receipts['points']:
            if item['checkpoint_id'] in by:
                body=json.dumps(by[item['checkpoint_id']],ensure_ascii=False).encode()
                item['http'].update(body_bytes=len(body),body_sha256=hashlib.sha256(body).hexdigest())
        write(self.folder,'diagnostic-points.json',receipts)

    def watch(self,mutate):
        path=self.folder/'diagnostic-watchdog.jsonl';values=[json.loads(v) for v in path.read_text().splitlines()]
        mutate(values);path.write_text(''.join(json.dumps(v)+'\n' for v in values))

    def test_complete_twenty_cycle_positive_both_groups(self):
        for group in ['B','C_conflicts']:
            self.ctx=make(self.folder,group,diagnostic_cycles=20);self.cli(True)

    def test_empty_watchdog_exact_independent_probe(self):
        (self.folder/'diagnostic-watchdog.jsonl').write_text('')
        self.assertIn('empty/incomplete watchdog',self.cli()['error'])

    def test_missing_watchdog_log(self):
        (self.folder/'diagnostic-watchdog.jsonl').unlink();self.cli()

    def test_corrupt_watchdog_log(self):
        (self.folder/'diagnostic-watchdog.jsonl').write_text('{broken\n');self.cli()

    def test_watchdog_only_first_sample(self):
        self.watch(lambda vs:vs.__setitem__(slice(None),vs[:1]));self.cli()

    def test_watchdog_sampling_gap(self):
        self.watch(lambda vs:vs.pop(len(vs)//2));self.cli()

    def test_watchdog_unjustified_gap_even_with_renumbered_samples(self):
        def change(vs):
            del vs[5:15]
            for i,v in enumerate(vs,1):v['watch_sequence']=i
        self.watch(change);self.assertIn('gap',self.cli()['error'])

    def test_watchdog_foreign_run_or_container(self):
        self.watch(lambda vs:vs[10].update(identity_id='f'*64));self.cli()

    def test_watchdog_foreign_cgroup(self):
        self.watch(lambda vs:vs[10]['observed'].update(cgroup_ino=999));self.cli()

    def test_watchdog_process_replaced(self):
        self.watch(lambda vs:vs[10]['watchdog_observer'].update(start_ticks=999));self.cli()

    def test_watchdog_parent_exit_failure(self):
        value=read(self.folder,'watchdog-parent-exit.json');value['wait_exit_code']=137;write(self.folder,'watchdog-parent-exit.json',value);self.cli()

    def test_watchdog_self_claim_cannot_replace_parent_wait_status(self):
        (self.folder/'watchdog-parent-exit.json').unlink();self.cli()

    def test_watchdog_late_start(self):
        value=read(self.folder,'watchdog-parent-start.json');value['confirmed_ns']=20_000_000_000;write(self.folder,'watchdog-parent-start.json',value);self.cli()

    def test_watchdog_premature_final_sample(self):
        def change(vs):
            vs[:]=vs[:20];vs[-1]['watch_final']=True
        self.watch(change);self.cli()

    def test_watchdog_no_final_sample(self):
        self.watch(lambda vs:vs[-1].update(watch_final=False));self.cli()

    def test_watchdog_false_normal_status(self):
        value=read(self.folder,'watchdog-result.json');value.update(status='FAULT',exit_code=3,error='synthetic failure');write(self.folder,'watchdog-result.json',value);self.cli()

    def test_safety_stop_is_not_twenty_cycle_success(self):
        write(self.folder,'diagnostic-stop.json',{'status':'SAFETY_STOP'});self.cli()

    def test_zero_point_timestamps_exact_independent_probe(self):
        self.points(lambda vs:[v.update(at_ns=0) for v in vs]);self.cli()

    def test_checkpoint_from_another_cycle(self):
        self.points(lambda vs:vs[8].update(cycle_id='cycle_1'));self.cli()

    def test_checkpoint_outside_actual_cycle_window(self):
        self.points(lambda vs:vs[8].update(checkpoint_started_ns=1));self.cli()

    def test_quiet_point_with_active_request(self):
        self.points(lambda vs:vs[1]['activity'].update(requests=1));self.cli()

    def test_parallel_zero_active_with_background_enabled_is_valid(self):
        self.assertTrue(all(p['background_enabled'] for p in [json.loads(v) for v in (self.folder/'diagnostics.jsonl').read_text().splitlines()] if not p['quiet']))
        self.cli(True)

    def test_parallel_background_disabled_is_not_parallel(self):
        self.points(lambda vs:vs[0].update(background_enabled=False));self.cli()

    def test_measurement_reused_in_another_cycle(self):
        self.points(lambda vs:vs[4].update(before=copy.deepcopy(vs[0]['before'])));self.cli()

    def test_checkpoint_http_proof_reused(self):
        receipts=read(self.folder,'diagnostic-points.json');receipts['points'][4]['http']=receipts['points'][0]['http'];write(self.folder,'diagnostic-points.json',receipts);self.cli()

    def test_missing_required_checkpoint(self):
        self.points(lambda vs:vs.pop(17));self.cli()

    def test_operation_owner_substitution(self):
        self.points(lambda vs:vs[10].update(operation_request_ids=vs[0]['operation_request_ids']));self.cli()


class CacheClassificationFixes(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)

    def observer(self):return prior_diagnostics.DiagnosticContracts.make_observer(self)
    def results(self):return [json.loads(v) for v in (self.folder/'diagnostics.jsonl').read_text().splitlines() if json.loads(v)['kind']=='cache_result']

    def test_permission_error_before_cache_exact_independent_probe(self):
        observer,projection=self.observer();error=PermissionError('synthetic revision denied')
        def revision():raise error
        observer.server._edr_monitoring_revision=revision
        with observer.instrument():
            with self.assertRaises(PermissionError) as got:observer.server._edr_monitoring_rows()
        self.assertIs(got.exception,error);self.assertEqual(observer.counts['cache_hit'],0)
        self.assertEqual(observer.counts['cache_miss'],0);self.assertEqual(observer.counts['registry_builds'],0)
        self.assertEqual(self.results()[-1]['result'],'revision_error')

    def test_successful_cache_hit_requires_original_cached_rows(self):
        observer,projection=self.observer();data=[{'code':'1'}]
        with patch.object(projection,'build',return_value={'rows':data,'profiles':{},'ledger':{}}):
            with observer.instrument():
                observer.server._edr_monitoring_rows();self.assertIs(observer.server._edr_monitoring_rows(),data)
        self.assertEqual([r['result'] for r in self.results()],['miss','hit'])
        self.assertEqual(observer.counts['registry_builds'],1)

    def test_build_failure_is_miss_and_error_not_hit(self):
        observer,projection=self.observer();error=ValueError('synthetic build failure')
        with patch.object(projection,'build',side_effect=error):
            with observer.instrument():
                with self.assertRaises(ValueError) as got:observer.server._edr_monitoring_rows()
        self.assertIs(got.exception,error);self.assertEqual(observer.counts['cache_hit'],0)
        self.assertEqual(observer.counts['cache_miss'],1);self.assertEqual(observer.counts['registry_builds'],1)
        self.assertEqual(self.results()[-1]['result'],'build_error');self.assertEqual(observer.active['total'],0)

    def test_other_incomplete_call_is_not_cache_hit(self):
        observer,_=self.observer()
        def rows():raise RuntimeError('before cache access')
        observer.server._edr_monitoring_rows=rows
        with observer.instrument():
            with self.assertRaises(RuntimeError):observer.server._edr_monitoring_rows()
        self.assertEqual(observer.counts['cache_hit'],0);self.assertEqual(self.results()[-1]['result'],'other_error')

    def test_concurrent_waiter_uses_other_requests_published_cache(self):
        observer,projection=self.observer();building=threading.Event();waiter=threading.Event();release=threading.Event();errors=[]
        def revision():
            if threading.current_thread().name=='waiter':waiter.set()
            return ((1,),(1,))
        observer.server._edr_monitoring_revision=revision
        def build(*a,**k):
            building.set()
            if not release.wait(3):raise RuntimeError('test synchronization timeout')
            return {'rows':[{'code':'1'}],'profiles':{},'ledger':{}}
        def run():
            try:observer.server._edr_monitoring_rows()
            except Exception as exc:errors.append(repr(exc))
        with patch.object(projection,'build',side_effect=build):
            with observer.instrument():
                first=threading.Thread(target=run,name='builder');first.start();self.assertTrue(building.wait(2))
                second=threading.Thread(target=run,name='waiter');second.start();self.assertTrue(waiter.wait(2));release.set()
                first.join(3);second.join(3)
        self.assertEqual(errors,[]);self.assertEqual(observer.counts['registry_builds'],1)
        self.assertEqual(observer.counts['cache_hit'],1);self.assertEqual(observer.counts['cache_miss'],1)
        self.assertTrue(next(r for r in self.results() if r['result']=='hit')['used_concurrent_publication'])


class WatchdogLifecycleFixes(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.ctx=make(self.folder,'B',diagnostic_cycles=20);self.observer=read(self.folder,'watchdog-ready.json')['observer']
        self.template=json.loads((self.folder/'diagnostic-watchdog.jsonl').read_text().splitlines()[0])
        self.now=1_000_000_000;self.calls=0

    def sampler(self):
        self.calls+=1;value=copy.deepcopy(self.template)
        value.update(read_started_ns=self.now+1,peak_before_ns=self.now+2,peak_after_ns=self.now+3,read_finished_ns=self.now+5)
        self.now+=10
        return value

    def execute(self,sampler=None,sleeper=None,stopper=None):
        return run_guard(self.folder,self.ctx,sampler=sampler or self.sampler,clock=lambda:self.now,
                         sleeper=sleeper or self.sleep_stop,observer=self.observer,attestation=lambda:None,stopper=stopper or (lambda:None))

    def sleep_stop(self,seconds):
        self.now+=int(seconds*1e9);(self.folder/'diagnostic-guard.stop').write_text('stop')

    def test_preload_attestation_latency_is_not_a_sampling_gap(self):
        def attest():self.now+=1_000_000_000
        result=run_guard(self.folder,self.ctx,sampler=self.sampler,clock=lambda:self.now,sleeper=self.sleep_stop,observer=self.observer,attestation=attest,stopper=lambda:None)
        self.assertEqual(result,0);self.assertEqual(read(self.folder,'watchdog-ready.json')['started_ns'],2_000_000_000)

    def test_normal_stop_has_actual_final_sample(self):
        self.assertEqual(self.execute(),0);result=read(self.folder,'watchdog-result.json')
        self.assertEqual(result['status'],'NORMAL');self.assertEqual(result['samples'],2);self.assertTrue(result['last_sample']['watch_final'])

    def test_crash_after_first_sample_preserves_fault_evidence(self):
        def sample():
            if self.calls:raise OSError('synthetic sampler crash')
            return self.sampler()
        def sleep(seconds):self.now+=int(seconds*1e9)
        self.assertEqual(self.execute(sampler=sample,sleeper=sleep),3)
        self.assertEqual(read(self.folder,'watchdog-result.json')['samples'],1)
        self.assertEqual(read(self.folder,'watchdog-result.json')['status'],'FAULT')
        self.assertEqual(read(self.folder,'diagnostic-stop.json')['status'],'WATCHDOG_FAULT')

    def test_safety_stop_preserves_samples_without_success(self):
        def sample():
            value=self.sampler();value.update(current=1650000000,peak=1650000000);return value
        self.assertEqual(self.execute(sampler=sample),2);self.assertEqual(read(self.folder,'watchdog-result.json')['status'],'SAFETY_STOP')
        self.assertEqual(read(self.folder,'watchdog-result.json')['samples'],2)

    def test_lost_process_during_load_is_detected(self):
        ready=read(self.folder,'watchdog-ready.json');beat=read(self.folder,'watchdog-heartbeat.json')
        with self.assertRaises(ProcessLookupError):
            live_watchdog(self.folder,self.ctx,now=beat['observed_ns'],reader=lambda pid:(_ for _ in ()).throw(ProcessLookupError('gone')))

    def test_stale_heartbeat_is_detected(self):
        beat=read(self.folder,'watchdog-heartbeat.json')
        with self.assertRaisesRegex(ValueError,'stale'):
            live_watchdog(self.folder,self.ctx,now=beat['observed_ns']+MAX_GAP_NS+1,reader=lambda pid:self.observer)

    def test_external_watchdog_cli_does_not_bind_itself_as_server(self):
        from validation.v3132_diagnostic_guard import main
        argv=['guard','--output',str(self.folder),'--expected-sha',SHA,'--expected-tree',TREE]
        with patch.object(sys,'argv',argv),patch.dict(os.environ,PQM_RESOURCE_EXPECTED_CONTEXT=json.dumps(self.ctx)),patch('validation.v3132_diagnostic_guard.evidence.bind',side_effect=AssertionError('external monitor cannot bind as server')),patch('validation.v3132_diagnostic_guard.run_guard',return_value=0) as run:
            self.assertEqual(main(),0);run.assert_called_once()

    def test_cli_watchdog_health_loss_emits_controlled_stop(self):
        from validation.v3132_diagnostic_guard import main
        argv=['guard','--output',str(self.folder),'--expected-sha',SHA,'--expected-tree',TREE,'--check-health']
        with patch.object(sys,'argv',argv),patch.dict(os.environ,PQM_RESOURCE_EXPECTED_CONTEXT=json.dumps(self.ctx)),patch('validation.v3132_diagnostic_guard.live_watchdog',side_effect=ProcessLookupError('gone')):
            self.assertEqual(main(),3)
        self.assertEqual(read(self.folder,'diagnostic-stop.json')['status'],'WATCHDOG_FAULT')

    def test_normal_live_heartbeat_matches_actual_process(self):
        beat=read(self.folder,'watchdog-heartbeat.json')
        result=live_watchdog(self.folder,self.ctx,now=beat['observed_ns'],reader=lambda pid:self.observer)
        self.assertEqual(result['observer'],self.observer)


if __name__=='__main__':unittest.main()
