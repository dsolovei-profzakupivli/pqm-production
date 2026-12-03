"""Local instrumentation contracts; no network, cloud, GC forcing or real Docker."""
import ast
import contextvars
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from validation.v3132_completion import Completions
from validation.v3132_diagnostics import Diagnostics, root_size, libc_allocator
from validation.v3132_diagnostic_guard import action, attest
from validation.v3132_diagnostic_report import report


class DiagnosticContracts(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)

    def test_root_size_deduplicates_and_handles_cycles(self):
        value=[];value.append(value)
        result=root_size([value,value]);self.assertEqual(result['objects'],1);self.assertFalse(result['truncated'])

    def test_root_size_truncation_is_explicit(self):
        self.assertTrue(root_size([list(range(100))],limit=2)['truncated'])

    def test_allocator_unavailability_is_explicit(self):
        with patch('sys.platform','win32'):self.assertFalse(libc_allocator()['available'])

    def test_guard_does_not_treat_stability_as_oom(self):
        self.assertEqual(action({'current':1400000000,'peak':1500000000},0,False),'observe')

    def test_guard_requests_stop_above_accepted_peak(self):
        self.assertEqual(action({'current':1400000000,'peak':1600000001},0,False),'request_stop')

    def test_guard_emergency_and_grace(self):
        self.assertEqual(action({'current':1800000000,'peak':1800000000},0,False),'stop_container')
        self.assertEqual(action({'current':1000000000,'peak':1600000001},60,True),'stop_container')

    def test_guard_refuses_non_diagnostic_container(self):
        context={'container_id':'a'*64,'sha':'s','tree':'t','run_id':'1','attempt':'1','scenario':'B'}
        data=[{'Config':{'Labels':{}}}]
        with patch('subprocess.check_output',return_value=json.dumps(data).encode()):
            with self.assertRaisesRegex(ValueError,'not this diagnostic'):attest(context)

    def test_completed_records_are_bounded(self):
        ledger=Completions(self.folder,'i',capacity=2)
        for i in range(5):
            handler=SimpleNamespace(headers={'X-PQM-Test-Request':str(i)},path='/api/health')
            with ledger.request(handler):self.assertEqual(ledger.activity()['requests'],1)
        self.assertEqual(len(ledger.records),2);self.assertIsNone(ledger.receipt('0'))
        self.assertEqual(ledger.activity(),{'requests':0,'workers':0})

    def test_duplicate_request_id_is_rejected(self):
        ledger=Completions(self.folder,'i');h=SimpleNamespace(headers={'X-PQM-Test-Request':'x'},path='/api/health')
        with ledger.request(h):pass
        with self.assertRaisesRegex(ValueError,'reused'):
            with ledger.request(h):pass

    def make_observer(self):
        import edr_monitoring_projection as projection
        server=SimpleNamespace(EDR_MONITORING_CACHE={'fingerprint':None,'rows':[]},
            EDR_MONITORING_CACHE_LOCK=threading.Lock(),SUPPLIER_EDR_SYNC_STATE={},
            _edr_monitoring_revision=lambda:((1,),(1,)),db=lambda:None)
        def rows():
            revision=server._edr_monitoring_revision()
            with server.EDR_MONITORING_CACHE_LOCK:
                if revision!=server.EDR_MONITORING_CACHE['fingerprint']:
                    result=projection.build(None)['rows'];server._edr_monitoring_revision()
                    server.EDR_MONITORING_CACHE.update(fingerprint=revision,rows=result)
                return server.EDR_MONITORING_CACHE['rows']
        server._edr_monitoring_rows=rows
        lifecycle=SimpleNamespace(activity=lambda:{'requests':0,'workers':0},current=contextvars.ContextVar('x',default=None))
        review=SimpleNamespace(SNAPSHOTS=SimpleNamespace(_lock=threading.Lock(),_items={}))
        gate=SimpleNamespace(lock=threading.Lock(),records={})
        return Diagnostics(self.folder,'i',lambda:{'current':1,'peak':2},server,review,gate,lifecycle),projection

    def test_cache_observer_delegates_and_counts_actual_builds(self):
        observer,projection=self.make_observer();data=[{'code':'1'}]
        with patch.object(projection,'build',return_value={'rows':data,'profiles':{},'ledger':{}}) as build:
            with observer.instrument():
                self.assertIs(observer.server._edr_monitoring_rows(),data)
                self.assertIs(observer.server._edr_monitoring_rows(),data)
                self.assertEqual(build.call_count,1)
        self.assertEqual(observer.counts['cache_miss'],1);self.assertEqual(observer.counts['cache_hit'],1)
        self.assertEqual(observer.maximum['registry'],1);self.assertEqual(observer.active['total'],0)

    def test_quiet_checkpoint_refuses_active_requests(self):
        observer,_=self.make_observer();observer.lifecycle.activity=lambda:{'requests':1,'workers':0}
        with self.assertRaisesRegex(ValueError,'active requests'):observer.checkpoint('quiet',quiet=True)

    def test_observer_checkpoint_is_marked_with_own_overhead(self):
        observer,_=self.make_observer();result=observer.checkpoint('quiet',quiet=True)
        self.assertIn('observer_duration_ns',result);self.assertIn('before',result);self.assertIn('after',result)
        self.assertIn('coverage',result['libc']) if result['libc']['available'] else self.assertIn('reason',result['libc'])

    def test_no_forced_gc_trim_or_process_restart_in_observer(self):
        source=Path(__file__).with_name('v3132_diagnostics.py').read_text(encoding='utf-8')
        calls=[ast.unparse(n.func) for n in ast.walk(ast.parse(source)) if isinstance(n,ast.Call)]
        self.assertFalse(set(calls)&{'gc.collect','os.execv','os.execl','malloc_trim'})

    def test_partial_diagnostic_is_not_success(self):
        for name,value in [('client-result.json',{'diagnostic_only':True,'success':False,'diagnostic_completed':False,'requested_cycles':20,'smoke_only':True}),('server-ready.json',{'diagnostics_enabled':True}),('scenarios.json',[])]:
            (self.folder/name).write_text(json.dumps(value))
        (self.folder/'diagnostics.jsonl').write_text('')
        result=report(self.folder);self.assertEqual(result['status'],'DIAGNOSTIC_INCOMPLETE');self.assertFalse(result['resource_go'])


    def test_full_twenty_cycle_synthetic_provenance(self):
        from validation.v3132_validator_fixtures import make,SHA,TREE,RUN,ATTEMPT
        for group in ['B','C_conflicts']:
            ctx=make(self.folder,group,diagnostic_cycles=20)
            result=report(self.folder,20,{'context':ctx,'sha':SHA,'tree':TREE,'run_id':RUN,'attempt':ATTEMPT})
            self.assertEqual(result['status'],'DIAGNOSTIC_COMPLETE');self.assertFalse(result['resource_go'])
            self.assertIsNotNone(result['provenance'])

    def test_safety_stopped_twenty_cycle_evidence_is_incomplete(self):
        from validation.v3132_validator_fixtures import make
        make(self.folder,'B',diagnostic_cycles=20);(self.folder/'diagnostic-stop.json').write_text('{}')
        self.assertEqual(report(self.folder)['status'],'DIAGNOSTIC_INCOMPLETE')

    def test_linux_diagnostic_without_external_trusted_context_is_rejected(self):
        from validation.v3132_validator_fixtures import make
        make(self.folder,'B',diagnostic_cycles=20)
        with self.assertRaisesRegex(ValueError,'trusted host'):report(self.folder)

    def test_missing_quiet_checkpoint_is_incomplete(self):
        from validation.v3132_validator_fixtures import make
        make(self.folder,'B',diagnostic_cycles=20);path=self.folder/'diagnostics.jsonl'
        values=[json.loads(v) for v in path.read_text().splitlines()];values=[v for v in values if v['label']!='cycle_18_quiet']
        path.write_text(''.join(json.dumps(v)+'\n' for v in values))
        self.assertEqual(report(self.folder)['status'],'DIAGNOSTIC_INCOMPLETE')

    def test_diagnostic_does_not_change_default_five_cycle_contract(self):
        from validation.v3132_resource_contract import phases
        self.assertEqual(sum(x.startswith('cycle_') and x.endswith('_preview') for x in phases('B')),5)
        self.assertEqual(sum(x.startswith('cycle_') and x.endswith('_preview') for x in phases('B',20)),20)

    def test_diagnostic_report_public_cli_complete_and_interrupted(self):
        from validation.v3132_validator_fixtures import make,SHA,TREE,RUN,ATTEMPT
        import os
        for stop in [False,True]:
            ctx=make(self.folder,'B',diagnostic_cycles=20)
            marker=self.folder/'diagnostic-stop.json'
            if stop:marker.write_text('{}')
            elif marker.exists():marker.unlink()
            env=dict(os.environ,PQM_RESOURCE_EXPECTED_CONTEXT=json.dumps(ctx))
            proc=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('v3132_diagnostic_report.py')),'--output',str(self.folder),'--expected-sha',SHA,'--expected-tree',TREE,'--run-id',RUN,'--run-attempt',ATTEMPT],env=env,capture_output=True,text=True,timeout=10)
            result=json.loads((self.folder/'diagnostic-result.json').read_text())
            self.assertEqual(result['status'],'DIAGNOSTIC_INCOMPLETE' if stop else 'DIAGNOSTIC_COMPLETE');self.assertFalse(result['resource_go'])
            self.assertEqual(proc.returncode,2 if stop else 0,(proc.stdout,proc.stderr))

    def test_parallel_sync_and_registry_build_counters(self):
        observer,projection=self.make_observer();barrier=threading.Barrier(2);errors=[]
        def build(*args,**kwargs):
            barrier.wait(timeout=3)
            return {'rows':[{'code':'1'}],'profiles':{},'ledger':{}}
        def run(fn):
            try:fn()
            except Exception as exc:errors.append(repr(exc))
        with patch.object(projection,'build',side_effect=build):
            with observer.instrument():
                threads=[threading.Thread(target=run,args=(observer.server._edr_monitoring_rows,)),threading.Thread(target=run,args=(lambda:projection.build(None,sync_only=True),))]
                for t in threads:t.start()
                for t in threads:t.join(5)
                self.assertFalse(any(t.is_alive() for t in threads))
        self.assertEqual(errors,[]);self.assertEqual(observer.maximum['total'],2)
        self.assertEqual(observer.maximum['registry'],1);self.assertEqual(observer.maximum['sync'],1)

    def test_invalidation_reason_is_measured_from_original_revision(self):
        observer,projection=self.make_observer();revision=[((1,),(1,))];observer.server._edr_monitoring_revision=lambda:revision[0]
        with patch.object(projection,'build',return_value={'rows':[],'profiles':{},'ledger':{}}):
            with observer.instrument():
                observer.server._edr_monitoring_rows();revision[0]=((1,),(2,));observer.server._edr_monitoring_rows()
        values=[json.loads(v) for v in (self.folder/'diagnostics.jsonl').read_text().splitlines()]
        cache=[v for v in values if v['kind']=='cache_result'];self.assertEqual([v['reason'] for v in cache],['cold','wal'])
        self.assertEqual(observer.counts['registry_builds'],2)

    def test_sql_trace_records_metadata_without_issuing_or_copying_sql(self):
        observer,_=self.make_observer();callbacks=[];observer.server.db=lambda:SimpleNamespace(set_trace_callback=callbacks.append)
        with observer.instrument():
            observer.server.db();callbacks[0]("UPDATE auth_users SET last_seen_at='synthetic-private-value'");callbacks[0]('COMMIT')
        text=(self.folder/'diagnostics.jsonl').read_text();self.assertNotIn('synthetic-private-value',text)
        self.assertIn('db_write_attempt',text);self.assertIn('db_transaction_statement',text)
        self.assertEqual(observer.counts['observer_sql_trace_calls'],2)

    def test_report_cli_missing_trusted_context_still_writes_incomplete_result(self):
        import os
        env=dict(os.environ);env.pop('PQM_RESOURCE_EXPECTED_CONTEXT',None)
        proc=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('v3132_diagnostic_report.py')),'--output',str(self.folder),'--expected-sha','a'*40],env=env,capture_output=True,text=True,timeout=10)
        result=json.loads((self.folder/'diagnostic-result.json').read_text());self.assertEqual(proc.returncode,2);self.assertFalse(result['resource_go'])

if __name__=='__main__':unittest.main()
