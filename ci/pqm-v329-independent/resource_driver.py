"""Linux-only paired native measurements. Missing data is BLOCKED, never invented."""
import argparse,base64,json,os,platform,subprocess,time,urllib.request,statistics,hashlib,socket,sys,uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from cohort_contract import (make_context,save_context,ClockGuard,API,collect_api_cohorts,compare_cohorts,observe_response,ready_module,apply_statistics_period,preflight_extra_ui,require)
from driver_support import bind_mount,read_control,validate_setup,validate_cpu,finish_profile,validate_native_pair

def docker_command(image,name,here,out,theme,records):
 return ['docker','run','--rm','-i','--name',name,'--network','host','--cpuset-cpus','0','--cpus','1','--memory','2g','--memory-swap','2g','--pids-limit','256','--mount',bind_mount(here,'/ci',True),'--mount',bind_mount(out,'/evidence'),'-e','PQM_CI_RECORDS='+str(records),'-e','PYTHONDONTWRITEBYTECODE=1','-e','TZ=Europe/Kyiv','-e','PQM_COHORT_CONTEXT=/evidence/cohort-context.json','--entrypoint','python',image,'-B','/ci/fixture.py','/app','/evidence',theme,'none']
def exec_json(name,kind,count=4):
 r=subprocess.run(['docker','exec',name,'python','-B','/ci/workload.py','--kind',kind,'--count',str(count),*(['--context','/evidence/cohort-context.json']if kind!='sample'else[])],capture_output=True,text=True,timeout=180)
 if r.returncode:raise RuntimeError('Workload '+kind+' failed; exit='+str(r.returncode)+'; stderr='+r.stderr[-4000:]+'; stdout='+r.stdout[-4000:])
 return json.loads(r.stdout)
def browser_memory(processes):
 out={}
 for item in processes['processInfo']:
  pid=item['id'];root=Path('/proc')/str(pid);status={}
  for line in(root/'status').read_text().splitlines():
   if ':'in line:k,v=line.split(':',1);status[k]=v.strip()
  smaps={}
  for line in(root/'smaps_rollup').read_text().splitlines():
   if ':'in line:k,v=line.split(':',1);smaps[k]=v.strip()
  out[str(pid)]=dict(status=status,smaps=smaps)
 return out
def browser_flags(blocked_proxy_port):
 # Routing/interception disables HTTP cache. Use a reserved non-listening local
 # proxy for non-loopback URLs instead; keep Chromium's native cache untouched.
 return ['--no-sandbox','--proxy-server=http://127.0.0.1:'+str(blocked_proxy_port),'--proxy-bypass-list=127.0.0.1;localhost;[::1]','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost, EXCLUDE [::1]']

def calendar_script():
 return """(()=>{window.ciTasks=[];window.ciMarks={};const readiness=new MutationObserver(()=>{if(document.querySelector('#mainNav button')?.getClientRects().length>0&&window.ciMarks.shellMs===undefined)window.ciMarks.shellMs=performance.now();if(document.querySelector('#applicationsTable [data-column-key=participant] .cell-main')&&window.ciMarks.dataMs===undefined)window.ciMarks.dataMs=performance.now();if(window.ciMarks.shellMs!==undefined&&window.ciMarks.dataMs!==undefined)readiness.disconnect()});readiness.observe(document,{subtree:true,childList:true,attributes:true});if(PerformanceObserver.supportedEntryTypes.includes('longtask'))new PerformanceObserver(l=>window.ciTasks.push(...l.getEntries().map(x=>({startTime:x.startTime,duration:x.duration})))).observe({type:'longtask',buffered:true})})()"""
def main():
 p=argparse.ArgumentParser();p.add_argument('--theme',choices=['light','dark'],required=True);p.add_argument('--winter',choices=['on','off'],required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--baseline-image',default='pqm-ci:baseline');p.add_argument('--candidate-image',default='pqm-ci:tested');p.add_argument('--session-seconds',type=int,default=3600);p.add_argument('--cycles',type=int,default=120);p.add_argument('--criteria-sha');p.add_argument('--plan',action='store_true');p.add_argument('--preflight-only',action='store_true');a=p.parse_args();a.out=a.out.resolve();a.out.mkdir(parents=True,exist_ok=True);here=Path(__file__).resolve().parent
 if any(a.out.iterdir()):raise SystemExit('BLOCKED: resource output must be new/empty; preserve previous evidence')
 if a.session_seconds!=3600 or a.cycles<120:raise SystemExit('Approved session requires 3600 seconds and >=120 cycles')
 if a.plan:print(json.dumps(dict(command=docker_command('IMAGE','NAME',here,a.out,a.theme,5000),F5=12,sessionSeconds=a.session_seconds,cycles=a.cycles)));return
 if not a.criteria_sha or hashlib.sha256((here/'criteria-proposal.json').read_bytes()).hexdigest()!=a.criteria_sha:raise SystemExit('BLOCKED: exact approved criteria SHA256 is required')
 if platform.system()!='Linux'or(os.cpu_count()or 0)<2:raise SystemExit('BLOCKED: Linux and >=2 CPUs required')
 # Keep Chromium/load driver outside the backend cgroup and off its reserved CPU.
 allowed=os.sched_getaffinity(0)
 if 0 not in allowed or not (allowed-{0}):raise SystemExit('BLOCKED: CPU0 backend and separate driver CPUs must be available')
 os.sched_setaffinity(0,allowed-{0})
 from playwright.sync_api import sync_playwright
 context=make_context();clock=ClockGuard(context);save_context(context,a.out/'cohort-context.json');preflight={}
 results=dict(cohortContext=context,theme=a.theme,winter=a.winter,platform=platform.platform(),hostCPUs=os.cpu_count(),driverAllowedCPUs=sorted(os.sched_getaffinity(0)),criteriaSHA256=a.criteria_sha,f5=[],sessions=[],errors=[])
 def persist():(a.out/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
 def run_profile(pw,version,image,records,label,soak=False,preflight_only=False):
  clock.check();out=a.out/label;out.mkdir();save_context(context,out/'cohort-context.json');(out/'phase.txt').write_text(label);name='pqm-v329-'+uuid.uuid4().hex+'-'+label.replace('_','-');log=(out/'backend.log').open('w');start=time.monotonic();process=None;row=dict(version=version,records=records,label=label,image=image,containerName=name)
  try:
   command=docker_command(image,name,here,out,a.theme,records);row['dockerCommand']=command;process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=log,text=True,bufsize=1)
   setup=validate_setup(read_control(process));row['backendColdReadySeconds']=time.monotonic()-start;origin=setup['origin'];auth='Basic '+base64.b64encode(('sandbox.admin:'+setup['password']).encode()).decode();isolation=socket.socket()
   try:isolation.bind(('127.0.0.1',0))
   except BaseException:isolation.close();raise
   try:browser=pw.chromium.launch(headless=True,args=browser_flags(isolation.getsockname()[1]))
   except BaseException:isolation.close();raise
   row['browserVersion']=browser.version;row['networkIsolation']='Reserved non-listening loopback proxy; local bypass; no Playwright routes/cache override'
   try:
    ctx=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1.25,timezone_id='Europe/Kyiv',locale='uk-UA',extra_http_headers={'Authorization':auth});page=ctx.new_page();errors=[];HTTPFailures=[];observed={};page.on('response',lambda r:observe_response(r,origin,observed));page.on('pageerror',lambda e:errors.append(str(e)));page.on('response',lambda r:HTTPFailures.append(dict(url=r.url,status=r.status))if r.url.startswith(origin)and r.status>=400 else None);page.add_init_script(calendar_script());cdp=ctx.new_cdp_session(page);cdp.send('Performance.enable');system=browser.new_browser_cdp_session()
    page.goto(origin+'/?view=applications');page.wait_for_function("typeof currentMe!=='undefined'&&currentMe&&typeof currentAccount!=='undefined'&&currentAccount");page.wait_for_load_state('networkidle');page.evaluate("x=>{currentAccount.color_scheme=x.theme;PqmThemeUI.apply(x.theme);const i=document.querySelector('#pqmWinterEnabled');i.checked=x.winter;i.dispatchEvent(new Event('change',{bubbles:true}))}",dict(theme=a.theme,winter=a.winter=='on'));page.wait_for_load_state('networkidle');page.mouse.move(0,0)
    if a.winter=='on':
     # A technical warmup timeout is incomplete measurement, not a 15-second product SLA.
     page.wait_for_function("document.querySelector('#winter-snowman')?.dataset.frame==='1'",timeout=90000)
    row['warmup']=dict(nativeTiming=True,seasonReady=a.winter=='off'or page.locator('#winter-snowman').get_attribute('data-frame')=='1')
    longTaskFile=out/'long-tasks.jsonl'
    def drain_tasks():
     batch=page.evaluate('()=>window.ciTasks.splice(0)')
     with longTaskFile.open('a',encoding='utf-8')as evidence:
      evidence.write(json.dumps(dict(hostMonotonic=time.monotonic(),entries=batch))+'\n')
     return batch
    def sample():
     cdp.send('HeapProfiler.collectGarbage');process.stdin.write('cpu\n');process.stdin.flush();python=read_control(process,20);validate_cpu(python);chrome=system.send('SystemInfo.getProcessInfo');return dict(monotonic=time.monotonic(),pythonCPU=python['cpu'],heap=cdp.send('Runtime.getHeapUsage'),dom=cdp.send('Memory.getDOMCounters'),metrics=cdp.send('Performance.getMetrics'),chromeProcesses=chrome,browserMemory=browser_memory(chrome),backend=exec_json(name,'sample'))
    if preflight_only:
     row['cohorts']=collect_api_cohorts(API(origin,auth),context,records)
     row['UIReadiness']=[]
     for module in ['applications','workQueue','frameworks','references','history']:
      page.locator('#'+module+'Nav').click();page.wait_for_load_state('networkidle')
      if module=='workQueue':
       page.wait_for_function('typeof renderedWorkQueue!=="undefined"&&renderedWorkQueue!==null&&!workQueueUnavailable');apply_statistics_period(page,context)
      row['UIReadiness'].append(ready_module(page,module,context,records,observed));clock.check()
     row['richUI']=preflight_extra_ui(page,context,records,observed)
     if a.preflight_only:
      # Disposable setup checks; never enter F5/session samples or scoring.
      row['nativeBefore']=sample();page.wait_for_timeout(200);row['nativeAfter']=sample();validate_native_pair(row['nativeBefore'],row['nativeAfter'])
      row['operationSmoke']=[dict(kind=kind,result=exec_json(name,kind,2))for kind in ['docx','excel','queue']]
      require(page.evaluate("PerformanceObserver.supportedEntryTypes.includes('longtask')"),'Native longtask measurement unavailable')
     row['preflightOnly']=True
    elif not soak:
     before=sample();deadline=time.monotonic()+10;page.reload(wait_until='commit')
     while time.monotonic()<deadline:page.wait_for_timeout(min(1000,max(1,int((deadline-time.monotonic())*1000))))
     taskBatch=drain_tasks();after=sample();row.update(before=before,after=after,windowSeconds=after['monotonic']-before['monotonic'],timing=page.evaluate("()=>({marks:window.ciMarks,navigation:performance.getEntriesByType('navigation').map(x=>x.toJSON()),resources:performance.getEntriesByType('resource').map(x=>x.toJSON()),longtaskSupported:PerformanceObserver.supportedEntryTypes.includes('longtask'),longTasks:window.ciTasks})"))
     row['timing']['longTasks']=taskBatch+drain_tasks()
     # Outside the fixed CPU window; do not mix backend API load into F5 CPU.
     row['API40']=[]
     for _ in range(4):
      began=time.monotonic()
      with urllib.request.urlopen(urllib.request.Request(origin+'/api/applications?size=50',headers={'Authorization':auth}),timeout=30)as response:
       payload=json.loads(response.read());elapsed=time.monotonic()-began;assert payload['total']==40
       from cohort_contract import digest
       require(digest([x['id']for x in payload['items']])==preflight[(version,records)]['registry']['idsSHA256'],'F5 membership changed')
       row['API40'].append(dict(status=response.status,seconds=elapsed,idsSHA256=digest([x['id']for x in payload['items']])))
    else:
     drain_tasks();began=time.monotonic();row['checkpoints']=[dict(cycle=0,targetSeconds=0,sample=sample())];row['operations']=[];row['cyclesCompleted']=0;checkpointCycles={round(a.cycles*m/60):m*60 for m in [5,15,30,60]}
     for cycle in range(1,a.cycles+1):
      for module in ['applications','workQueue','frameworks','references','history']:
       clock.check();page.locator('#'+module+'Nav').click();page.wait_for_load_state('networkidle')
       if module=='workQueue'and cycle==1:
        page.wait_for_function('typeof renderedWorkQueue!=="undefined"&&renderedWorkQueue!==null&&!workQueueUnavailable');apply_statistics_period(page,context)
       ready_module(page,module,context,records,observed)
      target=began+cycle*a.session_seconds/a.cycles
      while time.monotonic()<target:page.wait_for_timeout(min(1000,max(1,int((target-time.monotonic())*1000))))
      clock.check();drain_tasks();row['cyclesCompleted']=cycle
      if cycle in checkpointCycles:row['checkpoints'].append(dict(cycle=cycle,targetSeconds=checkpointCycles[cycle],sample=sample()));(out/'progress.json').write_text(json.dumps(row,indent=2))
     row['sessionActualSeconds']=time.monotonic()-began
     def http(_):
      t=time.monotonic()
      with urllib.request.urlopen(urllib.request.Request(origin+'/api/applications?size=50',headers={'Authorization':auth}),timeout=30)as response:raw=response.read();return dict(status=response.status,seconds=time.monotonic()-t,bytes=len(raw))
     row['concurrency']={}
     for workers in [1,4,8]:
      with ThreadPoolExecutor(max_workers=workers)as pool:row['concurrency'][str(workers)]=list(pool.map(http,range(40)))
     for kind in ['docx','excel','queue']:row['operations'].append(dict(kind=kind,result=exec_json(name,kind,8)))
     page.wait_for_timeout(3000);drain_tasks();row['quiescent']=sample();row['longTaskEvidence']='long-tasks.jsonl';drain_tasks()
    clock.check()
    if not preflight_only and soak:
     row['postCohorts']=collect_api_cohorts(API(origin,auth),context,records)
     compare_cohorts(preflight[(version,records)],row['postCohorts'])
    row['errors']=errors;row['HTTPFailures']=HTTPFailures
    if errors or HTTPFailures:raise RuntimeError('Browser runtime or unexpected HTTP errors')
    ctx.close()
   finally:
    active=sys.exception()
    try:browser.close()
    except Exception as ex:
     row['browserCleanupError']=repr(ex)
     if active is None:raise
     active.add_note('Secondary browser cleanup error: '+repr(ex))
    finally:isolation.close()
   row['status']='OBSERVED'
  except Exception as ex:row['status']='ERROR';row['error']=repr(ex);raise
  finally:
   finish_profile(process,name,log,out,row,sys.exception())
  return row
 with sync_playwright()as pw:
  try:
   results['preflight']=[]
   for records in [40,5000]:
    for version,image in [('v328',a.baseline_image),('v329',a.candidate_image)]:
     proof=run_profile(pw,version,image,records,f'preflight-{records}-{version}',preflight_only=True)
     preflight[(version,records)]=proof['cohorts'];results['preflight'].append(proof);persist()
    compare_cohorts(preflight[('v328',records)],preflight[('v329',records)])
   if a.preflight_only:
    results['verdict']='PREFLIGHT_PASS_NOT_RESOURCE_ACCEPTANCE';persist();return
   for block in range(6):
    order=[('v328',a.baseline_image),('v329',a.candidate_image)]
    if block%2:order.reverse()
    for version,image in order:
     row=run_profile(pw,version,image,40,f'f5-{block+1}-{version}');row['block']=block+1;results['f5'].append(row);persist()
   for version,image in [('v328',a.baseline_image),('v329',a.candidate_image)]:results['sessions'].append(run_profile(pw,version,image,5000,'session-'+version,True));persist()
  except Exception as ex:results['errors'].append(repr(ex));persist();raise
 # No final PASS until approved criteria, paired analysis and owner-independent review.
 results['verdict']='PENDING_INDEPENDENT_EVALUATION';persist()
if __name__=='__main__':main()


