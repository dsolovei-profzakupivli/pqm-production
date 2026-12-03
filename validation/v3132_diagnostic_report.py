"""Diagnostic completion/coverage report. Deliberately never returns resource GO."""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation.v3132_operation_contract import validate_operations
from validation.v3132_diagnostic_contract import validate_checkpoints,validate_watchdog
from validation.v3132_evidence import strict_json


def report(folder, expected_cycles=20, trusted=None):
    read=lambda name:strict_json((folder/name).read_text(encoding='utf-8'))
    client=read('client-result.json');events=read('scenarios.json');ready=read('server-ready.json')
    if not client['diagnostic_only'] or not ready['diagnostics_enabled']:raise ValueError('not diagnostic evidence')
    checkpoints=[strict_json(line) for line in (folder/'diagnostics.jsonl').read_text(encoding='utf-8').splitlines()]
    completed=[]
    for i in range(1,expected_cycles+1):
        name='cycle_'+str(i)
        pair=[x for x in checkpoints if x['kind']=='checkpoint' and x['label'] in {name+'_parallel',name+'_quiet'}]
        quiet=[x for x in pair if x['quiet']]
        if len(pair)!=2 or len(quiet)!=1:continue
        if quiet[0]['activity']!={'requests':0,'workers':0}:raise ValueError('quiet point not drained')
        if pair[0]['label']!=name+'_parallel' or pair[-1]['label']!=name+'_quiet':raise ValueError('diagnostic pair order')
        completed.append(i)
    missing=[]
    for event in events:
        if event['name'].startswith('actual_') and event['name'].endswith('_idle'):
            label=event['name'].removesuffix('_idle')
            pair=[x for x in checkpoints if x['kind']=='checkpoint' and x['label'] in {label+'_parallel',label+'_quiet'}]
            if len(pair)!=2 or pair[0]['quiet'] or not pair[1]['quiet'] or pair[1]['activity']!={'requests':0,'workers':0}:missing.append(label)
    stopped=(folder/'diagnostic-stop.json').exists()
    full=(not stopped and not missing and client['success'] and client['diagnostic_completed']
          and client['requested_cycles']==expected_cycles and completed==list(range(1,expected_cycles+1)))
    proof=validate_operations(folder,events) if full else None
    checkpoint_proof=validate_checkpoints(folder,events,client,checkpoints) if full else None
    provenance=None;watchdog_proof=None
    if full and not client['smoke_only']:
        if trusted is None:raise ValueError('missing trusted host context and approved identity')
        watchdog_proof=validate_watchdog(folder,trusted['context'],events,client)
        from validation.v3132_evidence_contract import validate
        provenance=validate(folder,ready['group'],trusted['sha'],trusted['tree'],trusted['run_id'],trusted['attempt'],trusted['context'],diagnostic_cycles=20)
    return {'status':('LOCAL_PROTOCOL_COMPLETE' if client['smoke_only'] else 'DIAGNOSTIC_COMPLETE') if full else 'DIAGNOSTIC_INCOMPLETE',
            'resource_acceptance':False,'resource_go':False,'smoke_only':client['smoke_only'],
            'requested_cycles':expected_cycles,'completed_cycles':completed,'missing_actual_checkpoints':missing,'safety_stopped':stopped,
            'operation_proof':proof,'checkpoint_proof':checkpoint_proof,'watchdog_proof':watchdog_proof,'provenance':provenance,'checkpoints':checkpoints}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--cycles',type=int,default=20)
    for flag in ['expected-sha','expected-tree','run-id','run-attempt']:parser.add_argument('--'+flag)
    args=parser.parse_args()
    trusted=None
    try:
        if args.expected_sha:
            trusted={'sha':args.expected_sha,'tree':args.expected_tree,'run_id':args.run_id,'attempt':args.run_attempt,'context':json.loads(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT'])}
        result=report(args.output,args.cycles,trusted)
    except Exception as exc:result={'status':'DIAGNOSTIC_INCOMPLETE','resource_go':False,'error':str(exc)}
    try:result['reported_watchdog_status']=json.loads((args.output/'watchdog-result.json').read_text(encoding='utf-8'))['status']
    except Exception:result['reported_watchdog_status']='MISSING_OR_CORRUPT'
    (args.output/'diagnostic-result.json').write_text(json.dumps(result,indent=2))
    print(json.dumps({k:v for k,v in result.items() if k!='checkpoints'}))
    return 0 if result['status'] in {'DIAGNOSTIC_COMPLETE','LOCAL_PROTOCOL_COMPLETE'} else 2


if __name__=='__main__':raise SystemExit(main())
