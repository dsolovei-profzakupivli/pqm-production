"""Observed process RSS/HWM, not ru_maxrss-only phase sampling on Linux."""
from pathlib import Path
import ctypes,os,sys

def process_memory(pid=None):
    pid=pid or os.getpid()
    if sys.platform.startswith('linux'):
        fields={line.split(':',1)[0]:line.split(':',1)[1].strip() for line in Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in line}
        result={target:int(fields[name].split()[0])*1024 for name,target in (('VmRSS','rss'),('VmHWM','peakRSS'))}
        result['method']='procfs-status-kB-times-1024'
        for name in ('memory.current','memory.max','memory.peak','cpu.max'):
            file=Path('/sys/fs/cgroup')/name
            if file.exists():result['cgroup_'+name]=file.read_text().strip()
        return result
    if sys.platform=='win32':
        class Memory(ctypes.Structure):
            _fields_=[('cb',ctypes.c_ulong),('faults',ctypes.c_ulong),*[(n,ctypes.c_size_t) for n in ('peak','rss','p1','p2','p3','p4','p5','p6')]]
        data=Memory();data.cb=ctypes.sizeof(data)
        kernel=ctypes.windll.kernel32;kernel.OpenProcess.restype=ctypes.c_void_p
        handle=kernel.OpenProcess(0x410,False,pid)
        if not handle:raise OSError('Cannot observe owned process RSS')
        try:
            get=ctypes.windll.psapi.GetProcessMemoryInfo;get.argtypes=[ctypes.c_void_p,ctypes.POINTER(Memory),ctypes.c_ulong]
            if not get(handle,ctypes.byref(data),data.cb):raise OSError('RSS read failed')
            return {'peakRSS':data.peak,'rss':data.rss,'method':'GetProcessMemoryInfo'}
        finally:
            kernel.CloseHandle.argtypes=[ctypes.c_void_p];kernel.CloseHandle(handle)
    raise RuntimeError('Unsupported RSS sampler; gate must not silently report zero')

def descendant_rss(parent):
    if not sys.platform.startswith('linux'):return {'status':'NOT_MEASURED','reason':'Linux /proc tree required'}
    graph={}
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():continue
        try:
            stat=(path/'stat').read_text();ppid=int(stat.rsplit(')',1)[1].split()[1]);graph[int(path.name)]=ppid
        except (OSError,ValueError):continue
    children={parent};changed=True
    while changed:
        old=len(children);children.update(pid for pid,ppid in graph.items() if ppid in children);changed=len(children)!=old
    samples={}
    for pid in children:
        try:samples[pid]=process_memory(pid)['rss']
        except (OSError,KeyError):pass
    return {'status':'MEASURED','summedRSS':sum(samples.values()),'pids':samples,'sharedPagesMayBeCountedMoreThanOnce':True}
