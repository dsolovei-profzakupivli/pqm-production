"""Deterministic paired descriptive intervals; no tolerance turns FAIL into PASS."""
import argparse,json,statistics,math
from pathlib import Path
def interval(values):
 seed=85881;draws=[]
 for _ in range(2000):
  sample=[]
  for _ in values:
   seed=(1664525*seed+1013904223)&0xffffffff;sample.append(values[int(seed/4294967296*len(values))])
  draws.append(statistics.median(sample))
 draws.sort();return [draws[50],draws[1949]]
def kb(value):return int(value.split()[0])*1024
def metrics(row):
 if row['status']!='OBSERVED'or not row['teardown']or row['teardown']['status']!='PASS':raise ValueError('Incomplete/unclean sample')
 if abs(row['windowSeconds']-10)>0.3:raise ValueError('Window drift >300ms')
 before=row['before'];after=row['after'];a={v['id']:v for v in before['chromeProcesses']['processInfo']};b={v['id']:v for v in after['chromeProcesses']['processInfo']}
 if set(a)!=set(b):raise ValueError('Chromium PID churn')
 if not row['timing']['longtaskSupported']:raise ValueError('Missing native Long Tasks')
 if not row['timing'].get('navigation')or not row['timing'].get('resources')or not isinstance(row['timing'].get('longTasks'),list):raise ValueError('Missing native Timing entries')
 marks=row['timing'].get('marks',{})
 if any(not isinstance(marks.get(k),(int,float))or not math.isfinite(marks[k])for k in ['shellMs','dataMs']):raise ValueError('Missing actual UI readiness marks')
 rss=[]
 for snapshot in [before,after]:rss.append(kb(snapshot['backend']['status']['VmRSS'])+sum(kb(v['status']['VmRSS'])for v in snapshot['browserMemory'].values()))
 out=dict(browserCpuMs=sum(b[pid]['cpuTime']-a[pid]['cpuTime']for pid in a)*1000,pythonCpuMs=(after['pythonCPU']-before['pythonCPU'])*1000,peakSampledRssBytes=max(rss),retainedJsHeapBytes=after['heap']['usedSize'])
 if any(not math.isfinite(x)or x<0 for x in out.values()):raise ValueError('Invalid native metric')
 return out
def evaluate(data):
 if len(data['f5'])!=12:return dict(status='BLOCKED',reason='Incomplete 12-F5 group')
 conditions={}
 for name in ['browserCpuMs','pythonCpuMs','peakSampledRssBytes','retainedJsHeapBytes']:
  diffs=[];baseline=[];candidate=[]
  for block in range(1,7):
   a=metrics(next(r for r in data['f5']if r['block']==block and r['version']=='v328'))[name];b=metrics(next(r for r in data['f5']if r['block']==block and r['version']=='v329'))[name];diffs.append(b-a);baseline.append(a);candidate.append(b)
  bounds=interval(diffs);conditions[name]=dict(values=diffs,baseline=baseline,candidate=candidate,medianDifference=statistics.median(diffs),descriptive95=bounds,status='PASS'if bounds[1]<=0 else'MEASURED_WORSENING'if bounds[0]>0 else'INDETERMINATE')
 return dict(status='PENDING_FULL_INDEPENDENT_REVIEW',pairedConditions=conditions,scope='Startup paired conditions only; absolute/session criteria require review of all raw evidence; no automatic overall GO')
def main():
 p=argparse.ArgumentParser();p.add_argument('results',type=Path);a=p.parse_args()
 try:result=evaluate(json.loads(a.results.read_bytes()))
 except(Exception,StopIteration)as ex:result=dict(status='BLOCKED',reason=str(ex))
 a.results.with_name('paired-evaluation.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
if __name__=='__main__':main()
