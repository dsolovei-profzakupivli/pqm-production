"""Test infrastructure identity and measurement protocol. No PQM runtime imports."""
import argparse
import base64
import ctypes
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import time

VERSION='v3132-resource-evidence-v3'
CONTEXT=None
MEASUREMENT_FOLDER=None


def require(ok,reason):
    if not ok:raise ValueError(reason)


def strict_json(text):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('duplicate evidence JSON key: '+key)
            result[key]=value
        return result
    def constant(value):raise ValueError('nonfinite evidence value: '+value)
    return json.loads(text,object_pairs_hook=pairs,parse_constant=constant)


def identity_id(context):
    data={key:value for key,value in context.items() if key!='id'}
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def process(pid, self_process=False, smoke=False):
    if smoke:
        from ctypes import wintypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];kernel.OpenProcess.restype=wintypes.HANDLE
        kernel.GetProcessTimes.argtypes=[wintypes.HANDLE,*([ctypes.POINTER(wintypes.FILETIME)]*4)]
        kernel.CloseHandle.argtypes=[wintypes.HANDLE]
        handle=kernel.OpenProcess(0x1000,False,pid);require(bool(handle),'smoke process missing')
        values=[wintypes.FILETIME() for _ in range(4)]
        try:require(kernel.GetProcessTimes(handle,*[ctypes.byref(value) for value in values]),'process times unavailable')
        finally:kernel.CloseHandle(handle)
        return {'pid':pid,'start_ticks':(values[0].dwHighDateTime<<32)|values[0].dwLowDateTime,
                'pid_ns':0,'time_ns':0,'boot_id':'SMOKE','cgroup_dev':0,'cgroup_ino':0,'cgroup_path':'SMOKE'}
    proc=Path('/proc/self' if self_process else f'/proc/{pid}')
    stat=(proc/'stat').read_text();ticks=int(stat[stat.rindex(')')+2:].split()[19])
    status=(proc/'status').read_text()
    ns_pid=int(next(line for line in status.splitlines() if line.startswith('NSpid:')).split()[-1])
    root=Path('/sys/fs/cgroup') if self_process else proc/'root/sys/fs/cgroup'
    st=root.stat()
    return {'pid':os.getpid() if self_process else pid,'namespace_pid':ns_pid,'start_ticks':ticks,
        'pid_ns':(proc/'ns/pid').stat().st_ino,'time_ns':(proc/'ns/time').stat().st_ino,
        'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
        'cgroup_dev':st.st_dev,'cgroup_ino':st.st_ino,'cgroup_path':(proc/'cgroup').read_text().strip()}


def observed(context, role):
    smoke=context['mode']=='smoke';pid=os.getpid() if role=='server' else context['host_pid']
    value=process(pid,self_process=role=='server',smoke=smoke)
    expected_pid=context['namespace_pid'] if role=='server' else context['host_pid']
    require(value['pid']==expected_pid,'server PID changed')
    for key in ('start_ticks','pid_ns','time_ns','boot_id','cgroup_dev','cgroup_ino'):
        require(value[key]==context[key],'server identity changed: '+key)
    expected_path=context['namespace_cgroup_path'] if role=='server' else context['host_cgroup_path']
    require(value['cgroup_path']==expected_path,'cgroup membership changed')
    return value


def bind(context):
    global CONTEXT
    require(context['contract']==VERSION and context['id']==identity_id(context),'invalid context identity')
    observed(context,'server');CONTEXT=context


def load_context(folder):
    deadline=time.monotonic()+60
    while not (folder/'resource-context.json').exists():
        if time.monotonic()>deadline:raise ValueError('verified host context missing')
        time.sleep(.05)
    global MEASUREMENT_FOLDER
    MEASUREMENT_FOLDER=folder
    context=json.loads((folder/'resource-context.json').read_text());bind(context)
    return context


def sample(context, role, folder=None):
    wall_start=time.time()
    before=observed(context,role)
    start=time.monotonic_ns()
    if context['mode']=='smoke':
        from validation.v313_resources import memory
        value=memory();lo=time.monotonic_ns();hi=time.monotonic_ns()
        result={'current':None,'peak':None,'max':None,'swap_max':None,'swap_current':None,'events':{},'stat':{},
                'VmRSS':value['rss'],'VmHWM':value['os_peak_rss']}
    else:
        root=Path('/sys/fs/cgroup') if role=='server' else Path(f"/proc/{context['host_pid']}/root/sys/fs/cgroup")
        def number(name):return int((root/name).read_text().strip())
        def pairs(name):return dict((key,int(value)) for key,value in (line.split() for line in (root/name).read_text().splitlines()))
        current=number('memory.current')
        import fcntl
        lockpath=(folder or MEASUREMENT_FOLDER)/'peak-read.lock'
        with lockpath.open('rb') as lock:
            require(os.fstat(lock.fileno()).st_ino==context['peak_lock_ino'],'measurement lock identity changed')
            fcntl.flock(lock,fcntl.LOCK_EX)
            try:lo=time.monotonic_ns();peak=number('memory.peak');hi=time.monotonic_ns()
            finally:fcntl.flock(lock,fcntl.LOCK_UN)
        proc=Path('/proc/self/status') if role=='server' else Path(f"/proc/{context['host_pid']}/status")
        status={key:int(value.split()[0])*1024 for key,value in (line.split(':',1) for line in proc.read_text().splitlines() if line.startswith(('VmRSS:','VmHWM:')))}
        result={'current':current,'peak':peak,'max':number('memory.max'),'swap_max':number('memory.swap.max'),
            'swap_current':number('memory.swap.current'),'events':pairs('memory.events'),'stat':pairs('memory.stat'),**status}
    after=observed(context,role);require(before==after,'process changed during sample')
    return {**result,'identity_id':context['id'],'observed':after,'source':role,'time':time.time(),
            'peak_lock_ino':context['peak_lock_ino'],'read_started':wall_start,'read_finished':time.time(),'read_started_ns':start,'peak_before_ns':lo,'peak_after_ns':hi,'read_finished_ns':time.monotonic_ns()}


def http_header():
    require(CONTEXT is not None,'context not bound')
    return base64.urlsafe_b64encode(json.dumps({'identity_id':CONTEXT['id'],'observed':observed(CONTEXT,'server')},separators=(',',':')).encode()).decode()


def capture(container,sha,tree,run_id,attempt,group,folder,github_output):
    require(subprocess.check_output(['git','-c','safe.directory='+os.getcwd(),'rev-parse','HEAD']).decode().strip()==sha,'checkout SHA mismatch')
    require(subprocess.check_output(['git','-c','safe.directory='+os.getcwd(),'rev-parse','HEAD^{tree}']).decode().strip()==tree,'checkout tree mismatch')
    docker=json.loads(subprocess.check_output(['docker','inspect',container]))[0]
    require(docker['State']['Running'] and docker['RestartCount']==0,'server not a fresh running container')
    labels={'pqm.sha':sha,'pqm.tree':tree,'pqm.run':str(run_id),'pqm.attempt':str(attempt),'pqm.scenario':group}
    require(all(docker['Config']['Labels'].get(key)==value for key,value in labels.items()),'container labels mismatch')
    pid=docker['State']['Pid'];actual=process(pid)
    require(actual['time_ns']==Path('/proc/self/ns/time').stat().st_ino,'incomparable monotonic clocks')
    context={'contract':VERSION,'mode':'linux','sha':sha,'tree':tree,'run_id':str(run_id),'attempt':str(attempt),
        'scenario':group,'session':secrets.token_hex(16),'container_id':docker['Id'],'image_id':docker['Image'],
        'docker_started_at':docker['State']['StartedAt'],'host_pid':pid,'namespace_pid':actual['namespace_pid'],
        **{key:actual[key] for key in ('start_ticks','pid_ns','time_ns','boot_id','cgroup_dev','cgroup_ino')},
        'host_cgroup_path':actual['cgroup_path'],'namespace_cgroup_path':'0::/'}
    lock=folder/'peak-read.lock'
    with lock.open('xb') as handle:handle.write(b'peak counter reads only; no workload lock')
    context['peak_lock_ino']=lock.stat().st_ino
    context['id']=identity_id(context)
    temp=folder/'resource-context.new';temp.write_text(json.dumps(context));temp.replace(folder/'resource-context.json')
    with github_output.open('a') as handle:handle.write('context='+json.dumps(context,separators=(',',':'))+'\n')
    return context


def smoke_context(pid,group):
    value=process(pid,smoke=True)
    context={'contract':VERSION,'mode':'smoke','sha':'0'*40,'tree':'0'*40,'run_id':'0','attempt':'0','scenario':group,
        'session':secrets.token_hex(16),'container_id':'SMOKE','image_id':'SMOKE','docker_started_at':'SMOKE',
        'host_pid':pid,'namespace_pid':pid,**{key:value[key] for key in ('start_ticks','pid_ns','time_ns','boot_id','cgroup_dev','cgroup_ino')},
        'host_cgroup_path':'SMOKE','namespace_cgroup_path':'SMOKE','peak_lock_ino':0}
    context['id']=identity_id(context);return context

if __name__=='__main__':
    import sys
    if '--record-final' in sys.argv:
        parser=argparse.ArgumentParser();parser.add_argument('--record-final',action='store_true');parser.add_argument('--output',type=Path,required=True)
        args=parser.parse_args();context=json.loads(os.environ['PQM_RESOURCE_EXPECTED_CONTEXT'])
        (args.output/'collector-final.json').write_text(json.dumps(sample(context,'external',folder=args.output)))
    else:
        parser=argparse.ArgumentParser()
        for name in ('container','sha','tree','run-id','attempt','group','output','github-output'):parser.add_argument('--'+name,required=True)
        args=parser.parse_args();capture(args.container,args.sha,args.tree,args.run_id,args.attempt,args.group,Path(args.output),Path(args.github_output))
