"""Synthetic process-memory probe; storage architecture/limits are not changed.

Each scenario runs in a fresh child, with a 2 GiB Windows process-commit Job
limit when supported and a parent RSS watchdog. Windows counters are NOT Linux
cgroup/Render counters. No external network or Live database is used.
"""
import argparse
import ctypes
from ctypes import wintypes
import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT=Path(__file__).resolve().parents[1]


class Memory(ctypes.Structure):
    _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[
        (name,ctypes.c_size_t) for name in ('PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage',
        'QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage','PrivateUsage')]


def memory(handle=None):
    if os.name!='nt':
        pid=os.getpid() if handle is None else handle
        values={}
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith(('VmRSS:','VmHWM:')):k,v,*_=line.split();values[k]=int(v)*1024
        return {'rss':values['VmRSS:'],'os_peak_rss':values['VmHWM:']}
    api=ctypes.WinDLL('psapi',use_last_error=True);kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetCurrentProcess.restype=wintypes.HANDLE
    api.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Memory),wintypes.DWORD]
    value=Memory();value.cb=ctypes.sizeof(value)
    if not api.GetProcessMemoryInfo(handle or kernel.GetCurrentProcess(),ctypes.byref(value),value.cb):raise ctypes.WinError(ctypes.get_last_error())
    return {'rss':value.WorkingSetSize,'os_peak_rss':value.PeakWorkingSetSize,
            'private_commit':value.PrivateUsage,'os_peak_commit':value.PeakPagefileUsage}


def limit_child(proc):
    if os.name!='nt':return None,{'kind':'RSS watchdog only'}
    class Basic(ctypes.Structure):
        _fields_=[('ProcessTime',ctypes.c_int64),('JobTime',ctypes.c_int64),('LimitFlags',wintypes.DWORD),
                  ('MinWorking',ctypes.c_size_t),('MaxWorking',ctypes.c_size_t),('ActiveProcesses',wintypes.DWORD),
                  ('Affinity',ctypes.c_size_t),('Priority',wintypes.DWORD),('Scheduling',wintypes.DWORD)]
    class IO(ctypes.Structure):_fields_=[(name,ctypes.c_uint64) for name in ('ReadOps','WriteOps','OtherOps','ReadBytes','WriteBytes','OtherBytes')]
    class Extended(ctypes.Structure):
        _fields_=[('Basic',Basic),('IO',IO),('ProcessMemory',ctypes.c_size_t),('JobMemory',ctypes.c_size_t),
                  ('PeakProcess',ctypes.c_size_t),('PeakJob',ctypes.c_size_t)]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateJobObjectW.restype=wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE]
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    job=kernel.CreateJobObjectW(None,None);value=Extended()
    value.Basic.LimitFlags=0x100|0x2000  # PROCESS_MEMORY + KILL_ON_JOB_CLOSE
    value.ProcessMemory=2*1024**3
    if not kernel.SetInformationJobObject(job,9,ctypes.byref(value),ctypes.sizeof(value)) or not kernel.AssignProcessToJobObject(job,int(proc._handle)):
        code=ctypes.get_last_error();kernel.CloseHandle(job)
        return None,{'kind':'RSS watchdog only','job_error':code}
    return job,{'kind':'Windows process private-commit hard limit','bytes':value.ProcessMemory}


def worker(scenario):
    input()  # Parent installs its process limit before the workload starts.
    sys.path.insert(0,str(ROOT))
    from validation import test_v313_exports as base
    from unittest.mock import patch
    from concurrent.futures import ThreadPoolExecutor
    server,review=base.server,base.review
    clock=[0];store=review.Snapshots(clock=lambda:clock[0])
    output_lock=threading.Lock()
    def emit(event,**extra):
        with output_lock:
            with store._lock:stored=sum(len(v[3]) for v in store._items.values());items=len(store._items)
            print(json.dumps({'event':event,'pid':os.getpid(),'time':time.monotonic(),**memory(),'stored_bytes':stored,'items':items,**extra}),flush=True)
    emit('imported')
    con=base.reset();source_rows=[]
    for i in range(15227):
        code=str(20000000+i);base.supplier(con,code,active=True,name='ПОТОЧНА ПОВНА НАЗВА')
        source_rows.append(base.row(code,name='НОВА ПОВНА НАЗВА',short='НОВА КОРОТКА',
            checked='2026-11-30T08:51:48+02:00',note=('Синтетична примітка '+str(i)+': ').ljust(1500,'x')))
    con.commit();con.close()
    source=base.snapshot(*source_rows)
    source_file=Path(server.DB_PATH).parent/'synthetic-source.json'
    with source_file.open('w',encoding='utf-8') as f:json.dump(source,f,ensure_ascii=False)
    del source_rows,source;gc.collect()
    server.list_edr_monitoring({})  # Include the normal already-open register cache.
    emit('dataset_and_register_ready',suppliers=15227)
    owner=('fixture','synthetic-memory-session')
    def source_snapshot():
        with source_file.open(encoding='utf-8') as f:return json.load(f)
    def preview(label):
        data=server.supplier_edr_sync_preview()
        emit(label+'_preview_graph',detail_rows=data['details_total'])
        token=store.put(data['suppliers'],owner)
        data['export_snapshot_id']=token
        emit(label+'_snapshot_stored')
        text=json.dumps(data,ensure_ascii=False)
        emit(label+'_response_unicode',unicode_bytes=sys.getsizeof(text))
        raw=text.encode()
        emit(label+'_response_encoded',response_bytes=len(raw))
        del text,raw,data
        return token
    def export(token,label,barrier=None):
        cards=store.get(token,owner,'preview')
        emit(label+'_decoded',cards=len(cards))
        if barrier:barrier.wait(timeout=60)
        raw=server.supplier_edr_preview_xlsx({'mode':'planned','suppliers':cards})
        emit(label+'_xlsx_ready',xlsx_bytes=len(raw),xlsx_signature_ok=raw.startswith(b'PK'))
        del cards,raw
    with patch.object(server,'SANDBOX_MODE',True),patch.object(server,'supplier_edr_source_snapshot',side_effect=source_snapshot), \
         patch.object(review,'SNAPSHOTS',store):
        if scenario=='preview':
            emit('measure_start');preview('single');gc.collect();emit('measure_end')
        elif scenario=='xlsx':
            token=preview('warmup');gc.collect();emit('measure_start');export(token,'single');gc.collect();emit('measure_end')
        elif scenario=='concurrent':
            token=preview('warmup');gc.collect();emit('measure_start')
            barrier=threading.Barrier(4)
            def delayed_preview(label):barrier.wait(timeout=60);return preview(label)
            with ThreadPoolExecutor(max_workers=4) as pool:
                futures=[pool.submit(export,token,'export1',barrier),pool.submit(export,token,'export2',barrier),
                         pool.submit(delayed_preview,'preview1'),pool.submit(delayed_preview,'preview2')]
                for future in futures:future.result(timeout=240)
            gc.collect();emit('measure_end')
        elif scenario=='cleanup':
            token=preview('warmup');gc.collect();emit('measure_start')
            clock[0]=1801;emit('expired_no_store_operation')
            try:store.get(token,owner,'preview')
            except review.SnapshotUnavailable as error:emit('expired_rejected',message=str(error))
            gc.collect();emit('after_expiry_cleanup_gc')
            first=preview('eviction1');second=preview('eviction2');gc.collect()
            try:store.get(first,owner,'preview')
            except review.SnapshotUnavailable as error:emit('evicted_rejected',message=str(error))
            emit('after_eviction',old_token_present=first in store._items,new_token_present=second in store._items)
            clock[0]+=1801
            try:store.get(second,owner,'preview')
            except review.SnapshotUnavailable:pass
            gc.collect();emit('after_final_cleanup_gc');emit('measure_end')
        elif scenario=='compression':
            # Offline feasibility experiment only. The real store keeps its original bytes and quotas.
            import hashlib
            import zlib
            token=preview('warmup');gc.collect();emit('measure_start')
            with store._lock:raw=store._items[token][3]
            started=time.perf_counter();packed=zlib.compress(raw,6)
            emit('offline_compression',raw_bytes=len(raw),compressed_bytes=len(packed),seconds=time.perf_counter()-started)
            restored=zlib.decompress(packed)
            assert hashlib.sha256(restored).digest()==hashlib.sha256(raw).digest()
            emit('offline_lossless_verified',store_architecture_changed=False,store_byte_limit=store.max_bytes)
            del restored,packed;gc.collect();emit('measure_end')


def supervise(output, scenarios):
    output.mkdir(parents=True,exist_ok=True);results=[]
    for scenario in scenarios:
        log=output/(scenario+'.jsonl')
        with log.open('w',encoding='utf-8') as stream:
            proc=subprocess.Popen([sys.executable,'-u','-B',__file__,'--worker',scenario],stdin=subprocess.PIPE,
                stdout=stream,stderr=subprocess.STDOUT,cwd=ROOT,text=True)
            job,limit=limit_child(proc)
            proc.stdin.write('go\n');proc.stdin.flush();proc.stdin.close()
            peak={};guard=None;started=time.monotonic();samples=[];worker_handle=None;worker_pid=proc.pid
            reader=log.open('r',encoding='utf-8');pending=''
            try:
                while proc.poll() is None:
                    pending+=reader.read()
                    lines=pending.split('\n');pending=lines.pop()
                    for line in lines:
                        try:event=json.loads(line)
                        except json.JSONDecodeError:continue
                        if os.name=='nt' and event.get('pid') and event['pid']!=proc.pid and worker_handle is None:
                            # Windows venv python.exe can be a small redirector. Measure its real interpreter.
                            kernel=ctypes.WinDLL('kernel32',use_last_error=True)
                            kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
                            worker_pid=event['pid'];worker_handle=kernel.OpenProcess(0x1000|0x10,False,worker_pid)
                    try:current=memory(worker_handle or int(proc._handle) if os.name=='nt' else proc.pid)
                    except OSError:break
                    for k,v in current.items():peak[k]=max(peak.get(k,0),v)
                    samples.append({'seconds':round(time.monotonic()-started,3),**current})
                    if current['rss']>1.9*1024**3:guard='RSS safety threshold 1.9 GiB';proc.terminate();break
                    if time.monotonic()-started>300:guard='scenario deadline 300 s';proc.terminate();break
                    time.sleep(.02)
                try:code=proc.wait(timeout=10)
                except subprocess.TimeoutExpired:proc.kill();code=proc.wait()
            finally:
                reader.close()
                if worker_handle:
                    kernel=ctypes.WinDLL('kernel32');kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle(worker_handle)
                if job:
                    kernel=ctypes.WinDLL('kernel32');kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle(job)
        events=[]
        for line in log.read_text(encoding='utf-8',errors='replace').splitlines():
            try:event=json.loads(line)
            except json.JSONDecodeError:continue
            if isinstance(event,dict) and 'event' in event:events.append(event)
        for event in events:
            for key in ('rss','os_peak_rss','private_commit','os_peak_commit'):
                if key in event:peak[key]=max(peak.get(key,0),event[key])
        results.append({'scenario':scenario,'exit_code':code,'guard':guard,'limit':limit,'observed_peak':peak,
                        'supervisor_started_monotonic':started,'worker_pid':worker_pid,'events':events,'samples':samples,
                        'completed':any(e['event']=='measure_end' for e in events)})
        (output/'results.json').write_text(json.dumps({'platform':sys.platform,
            'scope':'Synthetic local process; not Render/Linux cgroup measurements','results':results},indent=2,ensure_ascii=False),encoding='utf-8')
        print(scenario,'exit',code,'peak RSS MiB',round(peak.get('os_peak_rss',peak.get('rss',0))/1024**2,1),'guard',guard,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--worker');parser.add_argument('--output',type=Path)
    parser.add_argument('--scenarios',default='preview,xlsx,concurrent,cleanup')
    args=parser.parse_args()
    if args.worker:worker(args.worker)
    elif args.output:supervise(args.output,args.scenarios.split(','))
    else:parser.error('--output is required')
