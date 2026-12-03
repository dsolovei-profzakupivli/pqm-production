"""External diagnostic safety guard; stops ONLY an attested disposable CI container."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from validation import v3132_evidence as evidence
from validation.v3132_diagnostic_contract import INTERVAL_NS,MAX_GAP_NS,live_watchdog


def action(memory, elapsed, requested):
    if memory['current']>=1800000000 or (requested and elapsed>=60):return 'stop_container'
    if memory['peak']>1600000000 or memory['current']>1600000000:return 'request_stop'
    return 'observe'


def attest(context):
    if re.fullmatch('[0-9a-f]{64}',context['container_id']) is None:raise ValueError('invalid isolated container ID')
    d=json.loads(subprocess.check_output(['docker','inspect',context['container_id']]))[0]
    labels=d['Config']['Labels']
    expected={'pqm.sha':context['sha'],'pqm.tree':context['tree'],'pqm.run':context['run_id'],
              'pqm.attempt':context['attempt'],'pqm.scenario':context['scenario'],'pqm.diagnostic':'true'}
    if not all(labels.get(k)==v for k,v in expected.items()):raise ValueError('not this diagnostic container')
    if d['Id']!=context['container_id'] or d['Image']!=context['image_id'] or d['State']['Pid']!=context['host_pid']:
        raise ValueError('diagnostic container identity changed')
    if d['HostConfig']['Memory']!=2000000000 or d['HostConfig']['MemorySwap']!=2000000000:
        raise ValueError('diagnostic memory/swap limit changed')
    network=json.loads(subprocess.check_output(['docker','network','inspect',d['HostConfig']['NetworkMode']]))[0]
    if not network['Internal']:raise ValueError('diagnostic network is not isolated')


def atomic(folder,name,value):
    path=folder/(name+'.'+str(os.getpid())+'.'+uuid.uuid4().hex+'.new');path.write_text(json.dumps(value),encoding='utf-8');path.replace(folder/name)


def stop_request(folder,ctx,reason,status='WATCHDOG_FAULT'):
    atomic(folder,'diagnostic-stop.json',{'identity_id':ctx['id'],'status':status,'reason':reason,'at_ns':time.monotonic_ns()})


def run_guard(folder,ctx,*,sampler=None,clock=None,sleeper=None,observer=None,attestation=None,stopper=None):
    clock=clock or time.monotonic_ns;sleeper=sleeper or time.sleep
    observer=observer or evidence.process(os.getpid(),self_process=True)
    attestation=attestation or (lambda:attest(ctx))
    stopper=stopper or (lambda:subprocess.run(['docker','stop','--time','10',ctx['container_id']],check=True))
    sampler=sampler or (lambda:evidence.sample(ctx,'external',folder=folder))
    instance=uuid.uuid4().hex;started=clock();requested=None;count=0;last=None;status='FAULT';code=3;error=None
    log=folder/'diagnostic-watchdog.jsonl';log.write_text('',encoding='utf-8')
    def sample(final=False):
        nonlocal count,last,requested
        m=sampler();count+=1
        m.update(watchdog_id=instance,watch_sequence=count,watchdog_observer=observer,watch_final=final)
        choice=action(m,0 if requested is None else (clock()-requested)/1e9,requested is not None);m['watch_action']=choice
        with log.open('a',encoding='utf-8') as f:f.write(json.dumps(m)+'\n')
        old=last;last=m
        if old is not None and m['read_started_ns']-old['read_started_ns']>MAX_GAP_NS:raise RuntimeError('watchdog observation gap')
        if old is None and m['read_started_ns']-started>MAX_GAP_NS:raise RuntimeError('watchdog startup observation gap')
        atomic(folder,'watchdog-heartbeat.json',{'identity_id':ctx['id'],'watchdog_id':instance,'observer':observer,
            'watch_sequence':count,'observed_ns':m['read_finished_ns']})
        if count==1:
            atomic(folder,'watchdog-ready.json',{'identity_id':ctx['id'],'watchdog_id':instance,'observer':observer,
                'started_ns':started,'first_sample_ns':m['read_finished_ns'],'interval_ns':INTERVAL_NS,'max_gap_ns':MAX_GAP_NS})
        if choice!='observe':
            if requested is None:requested=clock()
            stop_request(folder,ctx,'memory safety threshold','SAFETY_STOP')
        return choice
    try:
        attestation();started=clock()
        while not (folder/'diagnostic-guard.stop').exists():
            choice=sample()
            if choice=='stop_container':attestation();stopper();status='SAFETY_STOP';code=2;break
            sleeper(INTERVAL_NS/1e9)
        else:
            sample(final=True)
            stop=evidence.strict_json((folder/'diagnostic-stop.json').read_text()) if (folder/'diagnostic-stop.json').exists() else {}
            status='FAULT' if stop.get('status')=='WATCHDOG_FAULT' else 'SAFETY_STOP' if requested is not None or stop else 'NORMAL'
            error=stop.get('reason') if status=='FAULT' else None
            code=0 if status=='NORMAL' else 3 if status=='FAULT' else 2
    except Exception as exc:
        error=type(exc).__name__+': '+str(exc);stop_request(folder,ctx,error)
    finally:
        atomic(folder,'watchdog-result.json',{'identity_id':ctx['id'],'watchdog_id':instance,'observer':observer,
            'status':status,'exit_code':code,'error':error,'samples':count,'started_ns':started,'finished_ns':clock(),'last_sample':last})
    return code


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--expected-sha',required=True);parser.add_argument('--expected-tree',required=True)
    parser.add_argument('--confirm-start',action='store_true');parser.add_argument('--check-health',action='store_true')
    parser.add_argument('--record-exit',type=int)
    args=parser.parse_args();ctx=evidence.strict_json(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT'])
    if ctx['mode']!='linux' or ctx['sha']!=args.expected_sha or ctx['tree']!=args.expected_tree:raise ValueError('untrusted diagnostic context')
    if ctx['contract']!=evidence.VERSION or ctx['id']!=evidence.identity_id(ctx):raise ValueError('invalid trusted context identity')
    if args.record_exit is not None:
        path=args.output/'watchdog-ready.json';ready=evidence.strict_json(path.read_text()) if path.exists() else {}
        atomic(args.output,'watchdog-parent-exit.json',{'identity_id':ctx['id'],'watchdog_id':ready.get('watchdog_id'),
            'wait_exit_code':args.record_exit,'waited_ns':time.monotonic_ns()})
        return 0
    if args.confirm_start or args.check_health:
        try:
            value=live_watchdog(args.output,ctx)
            if args.confirm_start:atomic(args.output,'watchdog-parent-start.json',value)
            return 0
        except Exception as exc:stop_request(args.output,ctx,'watchdog health failure: '+str(exc));return 3
    return run_guard(args.output,ctx)


if __name__=='__main__':raise SystemExit(main())
