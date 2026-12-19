"""Prospective practical-regression proposal. Never issues an automatic overall GO."""
import argparse,json,math,statistics
from pathlib import Path
import evaluate as zero

def native_metrics(row):
 if not row.get('warmup',{}).get('seasonReady')or not row.get('warmup',{}).get('nativeTiming'):raise ValueError('Missing actual warmup readiness')
 out=zero.metrics(row);before=row['before'];after=row['after'];scale=10/row['windowSeconds']
 for snapshot in [before,after]:
  if not snapshot['chromeProcesses']['processInfo']or not snapshot['browserMemory']:raise ValueError('Missing Chromium native processes')
 a={p['id']:p['cpuTime']for p in before['chromeProcesses']['processInfo']};b={p['id']:p['cpuTime']for p in after['chromeProcesses']['processInfo']}
 if any(b[pid]<a[pid]for pid in a):raise ValueError('Chromium CPU counter decreased')
 out['browserCpuMs']*=scale;out['pythonCpuMs']*=scale
 for field,key in [('Rss','VmRSS'),('Pss','Pss')]:
  def browser(s):return sum(zero.kb(v['status'if field=='Rss'else'smaps'][key])for v in s['browserMemory'].values())
  def backend(s):return zero.kb(s['backend']['status'if field=='Rss'else'smaps'][key])
  out['browserSampled'+field+'Bytes']=max(browser(before),browser(after))
  out['backendSampled'+field+'Bytes']=max(backend(before),backend(after))
 if any(not math.isfinite(v)or v<0 for v in out.values()):raise ValueError('Invalid native metric')
 return out

def practical_condition(baseline,candidate,absolute,relative):
 if len(baseline)!=6 or len(candidate)!=6:raise ValueError('Exactly six comparable paired blocks required')
 if any(not math.isfinite(x)or x<0 for x in baseline+candidate):raise ValueError('Invalid values')
 delta=[b-a for a,b in zip(baseline,candidate)];margins=[max(absolute,relative*a)for a in baseline]
 excess=[d-m for d,m in zip(delta,margins)];bounds=[min(excess),max(excess)]
 return dict(baseline=baseline,candidate=candidate,delta=delta,relativePercent=[100*d/a if a else None for a,d in zip(baseline,delta)],margins=margins,excess=excess,medianDifference=statistics.median(delta),medianExcess=statistics.median(excess),medianExcessInterval=bounds,coverageUnderIndependentBlocks=0.96875,status='PASS'if bounds[1]<=0 else'FAIL'if bounds[0]>0 else'INDETERMINATE',scope='Conditional startup per-metric result; not family-wide inference or overall GO')

def session_observation(row):
 if row.get('status')!='OBSERVED'or row.get('fixtureExit')!=0 or row.get('teardown',{}).get('status')!='PASS':return dict(status='FAIL',reason='Incomplete/unclean session')
 checkpoints=row.get('checkpoints',[])
 if len(checkpoints)!=5 or row.get('sessionActualSeconds',0)<3600 or row.get('cyclesCompleted',0)<120:return dict(status='INDETERMINATE',reason='Incomplete session/checkpoints/cycles')
 series={'heap':[x['sample']['heap']['usedSize']for x in checkpoints],'DOM':[x['sample']['dom']['nodes']for x in checkpoints],'listeners':[x['sample']['dom']['jsEventListeners']for x in checkpoints]}
 unexplained=[n for n,values in series.items()if all(b>a for a,b in zip(values[1:],values[2:]))]
 return dict(status='INDETERMINATE'if unexplained else'OBSERVATIONAL_NO_MONOTONIC_SIGNAL',unexplainedMonotonic=unexplained,series=series,claim='No automatic plateau/leak-free PASS; startup tolerances do not authorize hourly accumulation')

def hard_checks(data,criteria):
 checks={};budgets=criteria['absoluteBlockingProposals']
 def latency(name,values,budget,quantile=.95):
  if not values or any(not math.isfinite(v)or v<0 for v in values):checks[name]=dict(status='BLOCKED',reason='Missing/invalid actual samples');return
  ordered=sorted(values);value=ordered[max(0,math.ceil(len(values)*quantile)-1)]
  checks[name]=dict(status='PASS'if value<=budget else'FAIL',raw=values,n=len(values),maximum=max(values),quantile=quantile,nearestRank=value,budget=budget)
 rows=data['f5'];sessions=data.get('sessions',[])
 latency('backendColdReady',[r['backendColdReadySeconds']for r in rows],budgets['backendColdReadyP95Seconds'])
 latency('shell',[r['timing']['marks']['shellMs']for r in rows],budgets['shellP95Ms'])
 latency('data',[r['timing']['marks']['dataMs']for r in rows],budgets['dataP95Ms'])
 latency('API40',[x['seconds']*1000 for r in rows for x in r.get('API40',[])],budgets['API40RowsP95Ms'])
 for workers in ['1','4','8']:
  values=[x['seconds']*1000 for r in sessions for x in r.get('concurrency',{}).get(workers,[])]
  latency('API5000P95Concurrency'+workers,values,budgets['API5000RowsP95Ms'])
  latency('API5000P99Concurrency'+workers,values,budgets['API5000RowsP99Ms'],.99)
 for kind,key in [('docx','DOCX100RowsP95Seconds'),('excel','XLSX5000RowsP95Seconds')]:
  latency(kind,[x['seconds']for r in sessions for op in r.get('operations',[])if op['kind']==kind for x in op['result']['operations']],budgets[key])
 queue=[op['result']for r in sessions for op in r.get('operations',[])if op['kind']=='queue']
 checks['queues']=dict(status='PASS'if len(queue)==2 and all(q['submitted']==q['completed']==8 and len(q['operations'])==8 and q['failed']==q['backlog']==q['inflight']==0 for q in queue)else'FAIL',raw=queue)
 complete=len(sessions)==2 and all(len(r.get('API40',[]))==4 for r in rows)and all(all(len(s.get('concurrency',{}).get(w,[]))==40 for w in ['1','4','8'])and all(len([o for o in s.get('operations',[])if o['kind']==kind])==1 and len(next(o for o in s['operations']if o['kind']==kind)['result']['operations'])==8 for kind in ['docx','excel','queue'])for s in sessions)
 checks['sampleCompleteness']=dict(status='PASS'if complete else'BLOCKED')
 snapshots=[r[k]for r in rows for k in ['before','after']]+[x['sample']for r in sessions for x in r.get('checkpoints',[])]+[r['quiescent']for r in sessions if'quiescent'in r]
 peaks=[];events=[];budgetsVerified=[]
 for snapshot in snapshots:
  cgroup=snapshot['backend']['cgroup'];peaks.append(int(cgroup['memory.peak']));ev={n:int(v)for n,v in [line.split()for line in cgroup['memory.events'].splitlines()]};events.append(ev)
  quota,period=cgroup['cpu.max'].split();budgetsVerified.append(cgroup['memory.max']=='2147483648'and cgroup['memory.swap.max']=='0'and cgroup['cpuset.cpus.effective']=='0'and cgroup['pids.max']=='256'and quota!='max'and int(quota)==int(period))
 checks['backendRAMReserve']=dict(status='PASS'if peaks and max(peaks)<=criteria['serverRAMReserveProposal']['maximumPeakBytes']else'FAIL',peaks=peaks,maximum=max(peaks)if peaks else None,reserveRequired=criteria['serverRAMReserveProposal']['minimumFreeReserveBytes'])
 checks['OOM']=dict(status='BLOCKED'if not events or any(not {'oom','oom_kill'}<=set(e)for e in events)else'PASS'if all(e['oom']==e['oom_kill']==0 for e in events)else'FAIL',raw=events)
 checks['actualKernelBudget']=dict(status='PASS'if budgetsVerified and all(budgetsVerified)else'FAIL')
 allrows=rows+sessions
 checks['cleanupAndRuntimeErrors']=dict(status='PASS'if len(sessions)==2 and not data.get('errors')and all(r.get('fixtureExit')==0 and r.get('teardown',{}).get('status')=='PASS'and not r.get('errors')and not r.get('HTTPFailures')for r in allrows)else'FAIL')
 return checks

def evaluate(data,criteria):
 if len(data.get('f5',[]))!=12:return dict(status='BLOCKED',reason='Incomplete 12-F5 group')
 indexed={}
 for row in data['f5']:
  key=(row['block'],row['version'])
  if key in indexed:raise ValueError('Duplicate paired block/version')
  indexed[key]=native_metrics(row)
 if set(indexed)!={(i,v)for i in range(1,7)for v in ['v328','v329']}:raise ValueError('Wrong paired block identities')
 conditions={}
 for metric,margin in criteria['practicalRegressionProposal']['thresholds'].items():
  baseline=[indexed[i,'v328'][metric]for i in range(1,7)];candidate=[indexed[i,'v329'][metric]for i in range(1,7)]
  conditions[metric]=practical_condition(baseline,candidate,margin['absolute'],margin['relative'])
 sessions=[dict(version=s.get('version'),**session_observation(s))for s in data.get('sessions',[])]
 return dict(status='PENDING_FULL_INDEPENDENT_REVIEW',practicalStartupConditions=conditions,legacyZeroMarginDescriptiveReference=zero.evaluate(data),sessionObservations=sessions,hardAbsoluteBudgets=hard_checks(data,criteria),criteriaStatus=criteria['status'],claim='Per-condition intervals assume independent comparable pairs; single-run/PQM2/Live capacity is not established')

def main():
 p=argparse.ArgumentParser();p.add_argument('results',type=Path);a=p.parse_args()
 try:result=evaluate(json.loads(a.results.read_bytes()),json.loads(Path(__file__).with_name('criteria-proposal.json').read_bytes()))
 except Exception as ex:result=dict(status='BLOCKED',reason=str(ex))
 a.results.with_name('paired-evaluation.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
 if result['status']=='BLOCKED':raise SystemExit(2)
 statuses=[x['status']for key in ['practicalStartupConditions','hardAbsoluteBudgets']for x in result[key].values()]+[x['status']for x in result['sessionObservations']]
 if any(s in ['FAIL','BLOCKED','INDETERMINATE']for s in statuses):raise SystemExit(1)
if __name__=='__main__':main()
