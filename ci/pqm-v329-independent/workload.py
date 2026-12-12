"""Actual product DOCX/XLSX and an isolated internal document-worker queue."""
import argparse,os,sys,json,time,tempfile,hashlib,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
def sample():
 root=Path('/sys/fs/cgroup');proc=Path('/proc/1');status={}
 for line in(proc/'status').read_text().splitlines():
  if ':'in line:k,v=line.split(':',1);status[k]=v.strip()
 smaps={}
 for line in(proc/'smaps_rollup').read_text().splitlines():
  if ':'in line:k,v=line.split(':',1);smaps[k]=v.strip()
 files={n:(root/n).read_text().strip()for n in ['memory.current','memory.peak','memory.max','memory.events','memory.swap.max','cpu.stat','cpu.max','cpuset.cpus.effective','pids.current','pids.max','pids.events']}
 assert files['memory.max']=='2147483648','Unexpected memory cgroup limit'
 quota,period=files['cpu.max'].split();assert quota!='max'and int(quota)==int(period),'Unexpected CPU quota'
 assert files['memory.swap.max']=='0'and files['cpuset.cpus.effective']=='0','Unexpected swap/cpuset budget'
 assert files['pids.max']=='256','Unexpected PID budget'
 return dict(pid=1,executable=os.readlink(proc/'exe'),status=status,smaps=smaps,cgroup=files,threads=len(list((proc/'task').iterdir())))
def operations(root,kind,count,context):
 from cohort_contract import ClockGuard
 guard=ClockGuard(context);guard.check()
 sys.path.insert(0,str(root));results=[]
 with tempfile.TemporaryDirectory(prefix='pqm-ci-documents-')as folder:
  data=Path(folder);os.environ.update(PQM_DATA_DIR=folder,PQM_PROTOCOL_ENGINE='template_only',PQM_TEST_NETWORK_ISOLATION='1')
  import shutil,socket
  shutil.copytree(root/'templates',data/'templates',dirs_exist_ok=True)
  native=socket.socket.connect
  def local(sock,address):
   if isinstance(address,tuple)and address[0]not in ['127.0.0.1','localhost','::1']:raise RuntimeError('Outbound forbidden')
   return native(sock,address)
  socket.socket.connect=local
  import protocol_docx,supplier_xlsx
  lock=threading.Lock();pending=0;peak=0
  def one(index):
   nonlocal pending,peak
   with lock:pending+=1;peak=max(peak,pending)
   guard.check();start=time.monotonic();operation='docx'if kind=='docx'or kind=='queue'and index%2==0 else'excel'
   try:
    if operation=='docx':
     payload=dict(protocol_number='SYNTHETIC',protocol_date=context['businessDay'],date_from=context['statisticsFrom'],date_to=context['statisticsTo'],officer='Синтетична УО',items=[dict(id=f'synthetic-{i}',supplier_name=f'SYNTHETIC {i}',supplier_code=str(70000000+i),protocol_decision='admit'if i%2 else'reject',pretty_id='UA-F-SYNTHETIC',date_published=context['currentStamp'],protocol_remarks='')for i in range(100)])
     output=data/f'{index}.docx';protocol_docx.build_protocol_docx(payload,output);raw=output.read_bytes();output.unlink()
    else:raw=supplier_xlsx.workbook([dict(values=[str(70000000+i),f'SYNTHETIC {i}',context['currentStamp'],'Активний','synthetic@example.invalid','000000000'])for i in range(5000)])
    assert raw[:2]==b'PK';return dict(index=index,kind=operation,seconds=time.monotonic()-start,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
   finally:
    with lock:pending-=1
  if kind=='queue':
   with ThreadPoolExecutor(max_workers=2)as pool:results=list(pool.map(one,range(count)))
  else:results=[one(i)for i in range(count)]
  assert pending==0
  peak_rss=None
  if os.name=='posix':
   import resource
   peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
  return dict(operations=results,submitted=count,completed=len(results),failed=0,backlog=0,inflight=pending,peakInflight=peak,workerMaxRSSKiB=peak_rss)
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,default=Path('/app'));p.add_argument('--kind',choices=['sample','docx','excel','queue'],required=True);p.add_argument('--count',type=int,default=4);p.add_argument('--context',type=Path);a=p.parse_args();context=None
 if a.kind!='sample':
  from cohort_contract import load_context
  if not a.context:raise SystemExit('BLOCKED: cohort context required')
  context=load_context(a.context)
 print(json.dumps(sample()if a.kind=='sample'else operations(a.root,a.kind,a.count,context)))
if __name__=='__main__':main()
