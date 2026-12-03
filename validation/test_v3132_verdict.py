"""All acceptance probes use the public CLI with a separate trusted expected context."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from validation.v3132_validator_fixtures import make,SHA,TREE,RUN,ATTEMPT
PROBES=[]
ROOT=Path(__file__).resolve().parents[1]

def read(folder,name):return json.loads((folder/name).read_text(encoding='utf-8'))
def write(folder,name,value):(folder/name).write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
def change_final(folder,**changes):
    values=[json.loads(line) for line in (folder/'external-cgroup-samples.jsonl').read_text().splitlines()]
    values[-1].update(changes)
    for key in ('peak','current','max','stat','events'):
        values[-1]['memory.'+key]=values[-1][key]
    values[-1]['memory.swap.current']=values[-1]['swap_current'];values[-1]['memory.swap.max']=values[-1]['swap_max']
    (folder/'external-cgroup-samples.jsonl').write_text(''.join(json.dumps(v)+'\n' for v in values))
    result=read(folder,'external-sampler-result.json');result['final_sample']=values[-1];write(folder,'external-sampler-result.json',result)

class CLIAcceptance(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.folder=Path(self.temp.name)
        self.context=make(self.folder);self.group='A'
    def cli(self,go=False):
        env=dict(os.environ,PQM_RESOURCE_EXPECTED_CONTEXT=json.dumps(self.context))
        proc=subprocess.run([sys.executable,'-B',str(ROOT/'validation/v3132_resource_verdict.py'),'--output',str(self.folder),
            '--group',self.group,'--expected-sha',SHA,'--expected-tree',TREE,'--run-id',RUN,'--run-attempt',ATTEMPT],env=env,capture_output=True,text=True,timeout=8)
        result=read(self.folder,'final-resource-verdict.json')
        PROBES.append({'case':self._testMethodName,'detail':getattr(self,'probe_detail',None),'scenario':self.group,'expected':'GO' if go else 'NO-GO','actual':result['verdict'],'exit_code':proc.returncode,'reason':result.get('reason')})
        if os.environ.get('PQM_VALIDATOR_PROBE_REPORT'):
            Path(os.environ['PQM_VALIDATOR_PROBE_REPORT']).write_text(json.dumps({'scope':'SYNTHETIC_CLI_TESTS','probes':PROBES},indent=2))
        self.assertEqual(result['verdict'],'GO' if go else 'NO-GO',(proc.stdout,proc.stderr,result))
        if go:self.assertEqual(proc.returncode,0,result)
        else:self.assertNotEqual(proc.returncode,0,result)
        return result
    def event_change(self,name,fn):
        values=read(self.folder,'scenarios.json');fn(next(v for v in values if v['name']==name));write(self.folder,'scenarios.json',values)
    def test_valid_complete_all_four_scenarios(self):
        for group in ('A','B','C_conflicts','C_actual'):
            self.context=make(self.folder,group);self.group=group;self.cli(go=True)
    def test_cross_source_peak_decrease_exact_independent_probe(self):
        self.event_change('final',lambda e:e['server']['memory'].update(peak=1550000000))
        sealed=read(self.folder,'server-sealed.json');sealed['memory']['peak']=1550000000;write(self.folder,'server-sealed.json',sealed)
        self.cli()
    def test_external_pid_changes(self):change_final(self.folder,pid=124);self.cli()
    def test_observed_pid_changes(self):
        data=read(self.folder,'external-sampler-result.json')['final_sample']['observed'];data['pid']=124
        change_final(self.folder,observed=data);self.cli()
    def test_process_start_time_changes_same_pid(self):
        data=read(self.folder,'external-sampler-result.json')['final_sample']['observed'];data['start_ticks']+=1
        change_final(self.folder,observed=data);self.cli()
    def test_process_namespace_changes(self):
        data=read(self.folder,'external-sampler-result.json')['final_sample']['observed'];data['pid_ns']+=1
        change_final(self.folder,observed=data);self.cli()
    def test_valid_but_wrong_tree(self):(self.folder/'tested-tree.txt').write_text('c'*40);self.cli()
    def test_wrong_commit(self):(self.folder/'tested-sha.txt').write_text('c'*40);self.cli()
    def test_expected_context_cannot_replace_approved_tree(self):
        from validation.v3132_evidence import identity_id
        self.context['tree']='c'*40;self.context['id']=identity_id(self.context);self.cli()
    def test_context_from_other_run(self):
        data=read(self.folder,'resource-context.json');data['run_id']='999';write(self.folder,'resource-context.json',data);self.cli()
    def test_context_from_other_attempt(self):
        from validation.v3132_evidence import identity_id
        self.context['attempt']='3';self.context['id']=identity_id(self.context);self.cli()
    def test_context_from_other_scenario(self):
        from validation.v3132_evidence import identity_id
        self.context['scenario']='B';self.context['id']=identity_id(self.context);self.cli()
    def test_sample_from_other_run_or_scenario(self):change_final(self.folder,identity_id='f'*64);self.cli()
    def test_cgroup_identity_changes(self):
        data=read(self.folder,'external-sampler-result.json')['final_sample']['observed'];data['cgroup_ino']+=1
        change_final(self.folder,observed=data);self.cli()
    def test_cgroup_membership_changes(self):
        data=read(self.folder,'external-sampler-result.json')['final_sample']['observed'];data['cgroup_path']='0::/another'
        change_final(self.folder,observed=data);self.cli()
    def test_server_container_replaced(self):
        data=read(self.folder,'container-after.json');data[0]['Id']='f'*64;write(self.folder,'container-after.json',data);self.cli()
    def test_server_restart(self):
        data=read(self.folder,'container-after.json');data[0]['RestartCount']=1;write(self.folder,'container-after.json',data);self.cli()
    def test_server_host_pid_replaced(self):
        data=read(self.folder,'container-after.json');data[0]['State']['Pid']=124;write(self.folder,'container-after.json',data);self.cli()
    def test_marker_only_idle_without_previews(self):
        values=[v for v in read(self.folder,'scenarios.json') if not v['name'].startswith('cycle_') or not v['name'].endswith('_preview')]
        write(self.folder,'scenarios.json',values);self.cli()
    def test_each_missing_required_phase_all_groups(self):
        from validation.v3132_resource_contract import phases
        for group in ('A','B','C_conflicts','C_actual'):
            for name in phases(group):
                self.probe_detail=name
                self.context=make(self.folder,group);self.group=group
                write(self.folder,'scenarios.json',[v for v in read(self.folder,'scenarios.json') if v['name']!=name]);self.cli()
    def test_duplicate_phase(self):
        values=read(self.folder,'scenarios.json');values.insert(3,copy.deepcopy(values[2]));write(self.folder,'scenarios.json',values);self.cli()
    def test_wrong_phase_order(self):
        values=read(self.folder,'scenarios.json');values[2],values[3]=values[3],values[2];write(self.folder,'scenarios.json',values);self.cli()
    def test_missing_http_preview_proof(self):self.event_change('cycle_3_preview',lambda e:e.pop('http'));self.cli()
    def test_http500_preview(self):self.event_change('cycle_3_preview',lambda e:e['http'].update(status=500));self.cli()
    def test_wrong_http_response_correlation(self):self.event_change('cycle_3_preview',lambda e:e['http'].update(received_request_id='f'*32));self.cli()
    def test_partial_registry_workload(self):self.event_change('cycle_3_preview',lambda e:e.update(suppliers=15226));self.cli()
    def test_incomplete_preview_details(self):self.event_change('cycle_3_preview',lambda e:e.update(details_complete=False));self.cli()
    def test_changed_reviewed_state(self):self.event_change('cycle_3_preview',lambda e:e.update(state_digest='f'*64));self.cli()
    def test_ordinary_actual_registry_smaller(self):
        data=read(self.folder,'ordinary-requests.json');data['requests'][0]['registry_total']=100;write(self.folder,'ordinary-requests.json',data);self.cli()
    def test_no_parallel_requests(self):
        data=read(self.folder,'ordinary-requests.json')
        for value in data['requests']:value['http'].update(started_ns=5000,finished_ns=6000)
        write(self.folder,'ordinary-requests.json',data);self.cli()
    def test_ordinary_http500(self):
        data=read(self.folder,'ordinary-requests.json');data['requests'][0]['status']=500;write(self.folder,'ordinary-requests.json',data);self.cli()
    def test_missing_ordinary_user(self):
        data=read(self.folder,'ordinary-requests.json');data['requests']=[v for v in data['requests'] if v['user']==1];write(self.folder,'ordinary-requests.json',data);self.cli()
    def test_late_peak_above_limit(self):change_final(self.folder,peak=1800000000);self.cli()
    def test_exact_reserve_boundary_and_one_byte_over(self):
        change_final(self.folder,peak=1600000000);self.cli(go=True)
        change_final(self.folder,peak=1600000001);self.cli()
    def test_swap_used(self):change_final(self.folder,swap_current=1);self.cli()
    def test_oom_after_client_pass(self):change_final(self.folder,events={'oom':0,'oom_kill':1});self.cli()
    def test_missing_oom_counters(self):change_final(self.folder,events={});self.cli()
    def test_missing_final_measurements(self):(self.folder/'external-cgroup-samples.jsonl').unlink();self.cli()
    def test_corrupt_final_measurements(self):(self.folder/'external-cgroup-samples.jsonl').write_text('bad json');self.cli()
    def test_missing_final_flag(self):change_final(self.folder,final=False);self.cli()
    def test_missing_external_success(self):
        data=read(self.folder,'external-sampler-result.json');data['success']=False;write(self.folder,'external-sampler-result.json',data);self.cli()
    def test_duplicate_external_sample(self):
        path=self.folder/'external-cgroup-samples.jsonl';lines=path.read_text().splitlines();path.write_text(lines[0]+'\n'+lines[0]+'\n'+lines[-1]+'\n')
        self.cli()
    def test_external_peak_reset(self):change_final(self.folder,peak=1300000000);self.cli()
    def test_final_sample_before_client_cleanup(self):
        data=read(self.folder,'client-result.json');data['finished_ns']+=100000000000;write(self.folder,'client-result.json',data);self.cli()
    def test_missing_seal_or_collector(self):
        for name in ('server-sealed.json','seal-receipt.json','collector-final.json'):
            self.context=make(self.folder);(self.folder/name).unlink();self.cli()
    def test_missing_internal_measurement_source(self):
        (self.folder/'phase-markers.jsonl').write_text('');self.cli()
    def test_uncomparable_clock_domain(self):
        data=read(self.folder,'ordinary-requests.json');data['client_clock']['time_ns']=999;write(self.folder,'ordinary-requests.json',data);self.cli()
    def test_cycle_memory_growth(self):
        self.event_change('cycle_5_idle',lambda e:e['server']['memory'].update(VmRSS=1000000000));self.cli()
    def test_apply_incomplete(self):self.event_change('apply_completed',lambda e:e['completion'].update(processed=100));self.cli()
    def test_export_scope_and_replay_not_assumed(self):
        self.context=make(self.folder,'B');self.group='B'
        self.event_change('actual_3_xlsx',lambda e:e['replay_http'].update(body_sha256='f'*64));self.cli()
    def test_incomplete_export_workload(self):
        self.context=make(self.folder,'C_actual');self.group='C_actual'
        self.event_change('actual_3_xlsx',lambda e:e.update(worksheet_rows=[100,200]));self.cli()
    def test_smoke_cannot_get_linux_go(self):self.context['mode']='smoke';self.cli()
    def test_stopped_container_oom_is_not_ignored(self):
        data=read(self.folder,'container-stopped.json');data[0]['State']['OOMKilled']=True;write(self.folder,'container-stopped.json',data);self.cli()
    def test_late_ordinary_request_is_not_ignored(self):
        data=read(self.folder,'ordinary-requests.json');data['requests'][-1]['http']['finished_ns']=read(self.folder,'client-result.json')['finished_ns']+1
        write(self.folder,'ordinary-requests.json',data);self.cli()
    def test_final_marker_time_cannot_precede_operations(self):
        self.event_change('final',lambda e:e.update(started_ns=1));self.cli()
    def test_page_aligned_effective_limit_keeps_full_reserve(self):
        effective=1999998976
        for name in ('server-ready.json','server-sealed.json'):
            data=read(self.folder,name);data['memory']['max']=effective;write(self.folder,name,data)
        data=read(self.folder,'collector-final.json');data['max']=effective;write(self.folder,'collector-final.json',data)
        events=read(self.folder,'scenarios.json')
        for event in events:event['server']['memory']['max']=effective
        write(self.folder,'scenarios.json',events)
        for name in ('cgroup-samples.jsonl','phase-markers.jsonl','external-cgroup-samples.jsonl'):
            values=[json.loads(line) for line in (self.folder/name).read_text().splitlines()]
            for value in values:
                target=value.get('memory',value);target['max']=effective
                if 'memory.max' in value:value['memory.max']=effective
            (self.folder/name).write_text(''.join(json.dumps(v)+'\n' for v in values))
        change_final(self.folder,max=effective,peak=effective-400000000);self.cli(go=True)

    def test_boolean_process_pid_is_not_an_identity(self):
        self.event_change('cycle_3_preview',lambda e:e['server']['memory']['observed'].update(pid=True));self.cli()
    def test_duplicate_conflicting_evidence_json_key(self):
        path=self.folder/'server-ready.json';path.write_text('{"pid":999,'+path.read_text()[1:]);self.cli()
    def test_missing_peak_clock_bound_is_not_comparable(self):
        self.event_change('cycle_3_preview',lambda e:e['server']['memory'].pop('peak_before_ns'));self.cli()

    def test_background_sampler_failure_is_not_ignored(self):
        data=read(self.folder,'server-sealed.json');data['internal_sampler_error']='synthetic sampler failure';write(self.folder,'server-sealed.json',data);self.cli()
    def test_incomplete_inner_phase_is_not_ignored(self):
        path=self.folder/'phase-markers.jsonl';path.write_text(path.read_text().splitlines()[0]+'\n');self.cli()

    def test_resource_limit_conflicts_between_sources(self):
        data=read(self.folder,'server-ready.json');data['memory']['max']=1900000000;write(self.folder,'server-ready.json',data);self.cli()
    def test_missing_oom_in_server_source(self):
        self.event_change('cycle_3_preview',lambda e:e['server']['memory'].update(events={}));self.cli()

    def test_workflow_requires_approved_tree_and_final_gate(self):
        text=(ROOT/'.github/workflows/v3132-resource.yml').read_text()
        self.assertIn('candidate_tree:',text);self.assertIn('PQM_RESOURCE_EXPECTED_CONTEXT:',text)
        start=text.index('      - name: Final resource verdict');end=text.index('      - name: Hash all final evidence',start)
        self.assertIn('if: always()',text[start:end]);self.assertIn('--expected-tree',text[start:end]);self.assertNotIn('|| true',text[start:end]);self.assertNotIn('continue-on-error',text)

    def mutate_inner(self, fn):
        path=self.folder/'phase-markers.jsonl'
        values=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
        fn(values)
        path.write_text(''.join(json.dumps(v)+'\n' for v in values),encoding='utf-8')

    def test_one_preview_replayed_as_five_exact_independent_probe(self):
        events=read(self.folder,'scenarios.json');initial=next(e for e in events if e['name']=='initial_preview')
        for event in events:
            if event['name'].startswith('cycle_') and event['name'].endswith('_preview'):
                event['http']['operation_key']=initial['http']['operation_key']
                event['snapshot_id']=initial['snapshot_id']
        write(self.folder,'scenarios.json',events)
        cycle_ids={e['http']['request_id'] for e in events if e['name'].startswith('cycle_') and e['name'].endswith('_preview')}
        for e in events:
            if e.get('http',{}).get('request_id') in cycle_ids:e['http']['completion']['record']['operation_key']=initial['http']['operation_key']
        write(self.folder,'scenarios.json',events)
        path=self.folder/'request-completions.jsonl';records=[json.loads(v) for v in path.read_text().splitlines()]
        for v in records:
            if v['completion']['request_id'] in cycle_ids:v['completion']['operation_key']=initial['http']['operation_key']
        path.write_text(''.join(json.dumps(v)+'\n' for v in records))
        self.mutate_inner(lambda vs:vs.__setitem__(slice(None),[v for v in vs if v['request']['request_id'] not in cycle_ids]))
        result=self.cli();self.assertIn('fresh operation reuses',result['reason'])

    def test_fifth_http_moved_to_initial_exact_independent_probe(self):
        events=read(self.folder,'scenarios.json');initial=next(e for e in events if e['name']=='initial_preview');fifth=next(e for e in events if e['name']=='cycle_5_preview')
        # Preserve distinct request/key/body proofs; move only its time evidence.
        fifth['http']['started_ns']=initial['http']['started_ns']+1
        fifth['http']['finished_ns']=initial['http']['finished_ns']-1
        write(self.folder,'scenarios.json',events);self.cli()

    def test_missing_or_unrelated_inner_phases_exact_independent_probe(self):
        for mode in ('missing','unrelated'):
            self.context=make(self.folder);self.probe_detail=mode
            events=read(self.folder,'scenarios.json');rid=next(e for e in events if e['name']=='cycle_5_preview')['http']['request_id']
            def mutate(values):
                if mode=='missing':values[:]=[v for v in values if v['request']['request_id']!=rid]
                else:
                    for v in values:
                        if v['request']['request_id']==rid:v['request']['request_id']='f'*32
            self.mutate_inner(mutate);self.cli()

    def test_five_new_previews_on_identical_source_and_state(self):
        events=read(self.folder,'scenarios.json');cycles=[e for e in events if e['name'].startswith('cycle_') and e['name'].endswith('_preview')]
        self.assertEqual(len(cycles),5)
        self.assertEqual(len({e['source_fingerprint'] for e in cycles}),1)
        self.assertEqual(len({e['state_digest'] for e in cycles}),1)
        self.assertEqual(len({e['http']['operation_key'] for e in cycles}),5)
        self.assertEqual(len({e['snapshot_id'] for e in cycles}),5)
        self.cli(go=True)

    def test_new_request_id_does_not_prove_execution(self):
        events=read(self.folder,'scenarios.json');rid=next(e for e in events if e['name']=='cycle_3_preview')['http']['request_id']
        self.mutate_inner(lambda vs:vs.__setitem__(slice(None),[v for v in vs if not (v['request']['request_id']==rid and v['phase']=='preview_execution')]))
        self.cli()

    def test_snapshot_id_without_matching_publication_is_rejected(self):
        self.event_change('cycle_3_preview',lambda e:e.update(snapshot_id='invented-new-token'));self.cli()

    def test_reused_snapshot_even_with_distinct_request_and_key(self):
        events=read(self.folder,'scenarios.json');old=next(e for e in events if e['name']=='initial_preview')['snapshot_id'];e=next(e for e in events if e['name']=='cycle_3_preview');e['snapshot_id']=old;rid=e['http']['request_id'];write(self.folder,'scenarios.json',events)
        def mutate(vs):
            for v in vs:
                if v['request']['request_id']==rid and 'snapshot_id' in v:v['snapshot_id']=old
        self.mutate_inner(mutate);self.cli()

    def test_operation_window_overlaps_previous_cycle(self):
        self.event_change('cycle_5_preview',lambda e:e.update(operation_started_ns=1));self.cli()

    def test_inner_request_key_mismatch(self):
        self.mutate_inner(lambda vs:vs[0]['request'].update(operation_key='e'*32+':1796242000:'+'f'*32));self.cli()

    def test_phase_sequence_reuse(self):
        self.mutate_inner(lambda vs:vs[1].update(sequence=vs[0]['sequence']));self.cli()

    def test_resource_phase_outside_own_request(self):
        self.mutate_inner(lambda vs:vs[0].update(at_ns=1));self.cli()

    def test_each_required_operation_phase_is_mandatory(self):
        from validation.v3132_operation_contract import PREVIEW,APPLY,XLSX
        for event_name,required in [('cycle_3_preview',PREVIEW),('apply_completed',APPLY),('cycle_3_conflicts',XLSX)]:
            for phase in sorted(required):
                self.context=make(self.folder,'B');self.group='B';self.probe_detail=event_name+':'+phase
                e=next(e for e in read(self.folder,'scenarios.json') if e['name']==event_name);rid=e['http']['request_id']
                self.mutate_inner(lambda vs:vs.__setitem__(slice(None),[v for v in vs if not (v['request']['request_id']==rid and v['phase']==phase)]))
                self.cli()

    def test_global_projection_pair_does_not_prove_workload(self):
        self.mutate_inner(lambda vs:vs.__setitem__(slice(None),[v for v in vs if v['phase']=='plan_projection'][:2]))
        self.cli()

    def test_fresh_keys_cannot_reuse_same_execution_spans(self):
        def mutate(vs):
            executions=[v for v in vs if v['phase']=='preview_execution' and v['edge']=='begin']
            old=executions[0]['span_id'];second=executions[1]['span_id']
            for v in vs:
                if v['span_id']==second:v['span_id']=old
        self.mutate_inner(mutate);self.cli()

    def test_successful_phase_from_another_request_cannot_substitute_missing_one(self):
        def mutate(vs):
            begins=[v for v in vs if v['phase']=='plan_projection' and v['edge']=='begin']
            source=begins[0];victim=begins[4]['span_id']
            for v in vs:
                if v['span_id']==victim:v['request']=source['request'].copy()
        self.mutate_inner(mutate);self.cli()

    def test_wrong_phase_order_with_balanced_pairs(self):
        def mutate(vs):
            rid=next(e for e in read(self.folder,'scenarios.json') if e['name']=='cycle_3_preview')['http']['request_id']
            for v in vs:
                if v['request']['request_id']==rid:
                    if v['phase']=='plan_projection':v['phase']='state_digest'
                    elif v['phase']=='state_digest':v['phase']='plan_projection'
        self.mutate_inner(mutate);self.cli()

    def test_missing_apply_busy_probe_is_not_ignored(self):
        self.event_change('apply_completed',lambda e:e['busy_http_results'].pop());self.cli()

    def change_completions(self, fn):
        path=self.folder/'request-completions.jsonl';vs=[json.loads(v) for v in path.read_text().splitlines()]
        fn(vs);vs.sort(key=lambda v:v['at_ns'])
        for i,v in enumerate(vs,1):v['sequence']=i
        path.write_text(''.join(json.dumps(v)+'\n' for v in vs))

    def test_client_body_before_server_return_is_valid_without_tolerance(self):
        events=read(self.folder,'scenarios.json');event=next(e for e in events if e['name']=='concurrent_rejections');h=event['http_results'][0];rid=h['request_id'];end=h['finished_ns']+391842
        h['completion']['record']['request_end_ns']=end;h['completion']['observed_ns']=end+100;write(self.folder,'scenarios.json',events)
        self.change_completions(lambda vs:[v['completion'].update(request_end_ns=end) or v.update(at_ns=end+1) for v in vs if v['completion']['request_id']==rid])
        path=self.folder/'phase-markers.jsonl';vs=[json.loads(v) for v in path.read_text().splitlines()];template=copy.deepcopy(vs[0]);span='f'*32
        for edge,ns in [('begin',h['finished_ns']-10000),('end',end-10)]:
            v=copy.deepcopy(template);v.update(phase='http_json',edge=edge,span_id=span,thread=99,request={k:h[k] for k in ['request_id','operation_key','path']},at_ns=ns,completed=True)
            for key,delta in [('read_started_ns',10),('peak_before_ns',12),('peak_after_ns',13),('read_finished_ns',15)]:v['memory'][key]=ns+delta
            vs.append(v)
        vs.sort(key=lambda v:v['at_ns'])
        for i,v in enumerate(vs,1):v['sequence']=i
        path.write_text(''.join(json.dumps(v)+'\n' for v in vs));self.cli(go=True)

    def test_completion_receipt_without_actual_event_is_rejected(self):
        self.change_completions(lambda vs:vs.pop(0));self.cli()

    def test_missing_client_completion_acknowledgment(self):
        self.event_change('cycle_3_preview',lambda e:e['http'].pop('completion'));self.cli()

    def test_completion_ack_from_another_cycle(self):
        events=read(self.folder,'scenarios.json');x=next(e for e in events if e['name']=='cycle_3_preview');other=next(e for e in events if e['name']=='cycle_2_preview');x['http']['completion']=other['http']['completion'];write(self.folder,'scenarios.json',events);self.cli()

    def test_next_cycle_before_server_completion_is_rejected(self):
        self.event_change('cycle_3_preview',lambda e:e['http']['completion'].update(observed_ns=e['finished_ns']+1));self.cli()

    def test_worker_completion_is_required_after_202(self):
        self.change_completions(lambda vs:vs.__setitem__(slice(None),[v for v in vs if v['kind']!='worker_complete']));self.cli()

    def test_worker_ack_is_mandatory(self):
        self.event_change('apply_completed',lambda e:e.pop('worker_completion'));self.cli()

    def test_lease_release_is_mandatory(self):
        self.change_completions(lambda vs:vs[0]['completion'].update(lease_released_ns=None));self.cli()

    def test_controlled_refusal_must_not_release_foreign_lease(self):
        events=read(self.folder,'scenarios.json');h=next(e for e in events if e['name']=='concurrent_rejections')['http_results'][0];rid=h['request_id']
        def mutate(vs):
            for v in vs:
                if v['completion']['request_id']==rid:v['completion']['lease_released_ns']=h['finished_ns']
        self.change_completions(mutate);self.cli()

    def test_duplicate_completion_event_is_rejected(self):
        self.change_completions(lambda vs:vs.append(copy.deepcopy(vs[0])));self.cli()

    def test_diagnostics_cannot_be_counted_as_acceptance(self):
        result=read(self.folder,'client-result.json');result['diagnostic_only']=True;write(self.folder,'client-result.json',result);self.cli()

if __name__=='__main__':unittest.main()
