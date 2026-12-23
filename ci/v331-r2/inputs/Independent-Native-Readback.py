"""Independent readback of actual receipts in the one canonical ZIP; no extraction."""
from ops_common import *
from collections import Counter
import runpy,sys,traceback
ns=runpy.run_path(str(ROOT/'Inspect-Artifact.py'));J=ns['jsons'];F=ns['records'];cfg=ns['cfg'];owner=ns['owner'];rid=ns['rid'];head=ns['head']
sys.path.insert(0,str(P/'pqm-v332-r1-local-20261222/candidate'))
from validation.v330_gate_accounting_v3 import actual
native=load(PKG/'payload/ci/v331-r2/native-spec.json');phase_ids=load(PKG/'payload/ci/v331-r2/phase-ids.json');identity=load(PKG/'payload/ci/v331-r2/source-identity.json')
source=cfg['frozenSource']|{'files':1495,'identitySHA256':cfg['sourceIdentitySHA256']};source_hashes={e['path']:e['sha256']for e in identity['productEntries']+identity['validationEntries']}
def data(path):assert path in J,'MISSING_REQUIRED_JSON:'+path;return J[path]
def bound(d):assert d['sourceBinding']==source_hashes,'SOURCE_BINDING_NOT_EXACT1495'
def exact(d,ids,code=0):assert type(code)is int and code==0,'NATIVE_EXIT_NOT_INTEGER_ZERO';return actual(d,ids,code)
def transport_context(path,phase):
 entry=data(path+'CHILD-ENTRY.json');launch=data(path+'LAUNCH-CONTEXT.json');cleanup=data(path+'CLEANUP.json');owned=data(path+'OWNER.json')
 assert entry['owner']==launch['owner']==owner and entry['phase']==launch['phase']==phase and type(entry['pid'])is int and entry['pid']>0
 env=entry['environment'];assert set(env)=={'HOME','PQM_V330_JOB_HOME','TMP','TEMP','TMPDIR'}
 assert env['PQM_V330_JOB_HOME']==launch['base']==launch['jobHome']and env['HOME']==launch['home']and env['TMP']==env['TEMP']==env['TMPDIR']==launch['tmp']
 assert all(v.startswith('/evidence/gate/')for v in env.values())and launch['syntheticOnly']is True
 assert cleanup['status']=='PASS'and cleanup['runtimeRemoved']is True and cleanup['primaryFailure']is None and cleanup['cleanupError']is None and owned['runtimeRemoved']is True and owned['synthetic']is True
 return {'phase':phase,'pid':entry['pid'],'controllerPID':launch['controllerPID'],'environment':env,'runtimeRemoved':True,'ownerCurrentRun':True}

def check_native(folder,phase):
 rows=data(folder+'NATIVE-INDEX.json');assert [r['name']for r in rows]==native['nativeNames'][phase],'NATIVE_CHILD_INVENTORY'
 count=0
 if phase=='methods':
  control=data(folder+'negative-controls.json');assert len(control['actualResultControls'])==10 and all(c['rejected']is True for c in control['actualResultControls'])and control['mandatoryInstances']==222
 for row in rows:
  path=folder+row['path']+'/';d=data(path+'results.json');kind=row['kind']
  if kind=='method':
   ids=cfg['methodIDs'][row['name'].split('-',1)[1]];exact(d,ids);assert d==data(folder+row['name']+'.json');count+=len(ids)
   p=data(path+'process.json');assert p['status']=='PASS'and type(p['exitCode'])is int and p['exitCode']==0;bound(p)
   own=data(path+'OWNER.json');assert own['synthetic']is True and own['runtimeRemoved']is True and own['source']=='/candidate';transport_context(path,phase)
  elif kind=='r1_browser':
   expected=native['r1'][row['mode']];assert d['status']=='PASS'and type(d['fixtureExit'])is int and d['fixtureExit']==0 and not d['scriptErrors'];bound(d)
   assert Counter(x['id']for x in d['matrix'])==Counter(expected['matrix'])and all(x['PASS']is True for x in d['matrix'])
   transitions=[x['module']+'-'+x['kind']+('-'+str(x['notice'])if x['kind']=='notice-transition'else'')for x in d['transitions']]
   assert transitions==expected['transitions']and all(x['PASS']is True for x in d['transitions'])
   assert [x['id']for x in d['dependent']]==expected['dependent']and all(x['status']=='PASS'for x in d['dependent']);count+=len(d['matrix'])+len(d['transitions'])+len(d['dependent'])
  elif kind in('extra_browser','kpi_browser','parent_browser'):
   ids=native[kind][row['mode']];assert Counter(x['id']for x in d['checks'])==Counter(ids)and all(x['status']=='PASS'for x in d['checks'])and d['status']=='PASS';bound(d)
   key='fixtureExit'if 'fixtureExit'in d else'backendExit';assert type(d[key])is int and d[key]==0 and not d.get('scriptErrors',[])and not d.get('pageErrors',[]);count+=len(ids)
  elif kind=='akvatinta':exact(d,native['akvatinta']);bound(data(path+'process.json'));count+=len(native['akvatinta'])
  elif kind=='guard':
   ids=native[phase]if phase=='startup'else native[phase][:-1]if row['name']=='path-guards-sandbox'else native[phase][-1:];assert row['required']==ids;exact(d,ids);transport_context(path,phase);proof=data(path+'GUARDS.json');assert proof['actualLinux']is True and proof['uid']==10001 and proof['sourceReadonly']is True;count+=len(ids)
   if phase=='path-guards':
    proc=data(path+'process.json');assert proc['status']=='PASS'and type(proc['exitCode'])is int and proc['exitCode']==0;bound(proc)
    native_exit=data(folder+'launch/'+row['name']+'/PROCESS.json')['exitCode'];assert type(native_exit)is int and native_exit==0
    if row['name']=='manual-priority-production':
     c=data(path+'classification.json');assert c['status']=='PASS'and c['completedModes']==['sandbox','production']and len(c['cases'])==2 and [x['mode']for x in c['cases']]==c['completedModes']
     assert all(x['csvWidths']==[8,10]and x['csvAllBytesUnchanged']is True and x['filteredMembershipChanged']is True and x['googleBoundaryCalls']==[]for x in c['cases'])
     isolation=data(path+'ISOLATION.json');entry=data(path+'CHILD-ENTRY.json');bound(isolation)
     assert isolation['status']=='PASS'and type(isolation['nativeExit'])is int and isolation['nativeExit']==0 and isolation['expectedIDs']==ids and isolation['logicalMode']=='production'and isolation['controllerPolicy']=='production'and isolation['sourceUnchanged']is True and isolation['actualPlatform'].startswith('linux')
     assert isolation['controllerPID']==entry['pid']and not isolation['primaryException']and not isolation['unittestErrors']and not isolation['unittestFailures']and not isolation['missingMandatoryReports']and not isolation['reportValidationError']
     assert isolation['cleanup']['status']=='PASS'and not isolation['cleanup']['errors']and len(isolation['launches'])==5 and sum(x['bootstrap']for x in isolation['launches'])==2
     for launch in isolation['launches']:
      assert type(launch['exitCode'])is int and launch['exitCode']==0 and launch['controllerPID']==entry['pid']and launch['pid']!=entry['pid']
      env=launch['privateEnvironment'];initial=entry['environment'];assert env['HOME']==initial['HOME']and env['PQM_V330_JOB_HOME']==initial['PQM_V330_JOB_HOME']and env['TMP']==env['TEMP']==env['TMPDIR']and env['TMP'].startswith(initial['TMP'].rstrip('/')+'/')
    else:
     probes=data(path+'destination-probes.json');assert probes['actualLinuxConfirmation']is True and probes['actualOS'].startswith('linux')and probes['probes']and all(x['status']=='PASS'for x in probes['probes'])
   else:s=data(path+'schema.json');assert s['syntheticOnly']is True and s['stockInitRepeated']is True and len(s['actualSchema'])>100
  else:raise AssertionError('UNEXPECTED_NATIVE_KIND')
 if phase=='path-guards':
  assert count==20 and len(rows)==2
  entries=[data(folder+r['path']+'/CHILD-ENTRY.json')for r in rows];assert entries[0]['pid']!=entries[1]['pid']
  for k in('HOME','PQM_V330_JOB_HOME','TMP'):assert entries[0]['environment'][k]!=entries[1]['environment'][k]
 return count
def container(name,probe=None):
 p='evidence/containers/'+name+'/';r=data(p+'EXTERNAL-RESULT.json');a=data(p+'container-inspect-always.json')[0];b=data(p+'container-inspect-always-after-logs.json')[0];logs=data(p+'container-always-retrieval.json')
 code,oom=(0,False)if probe is None or probe=='success'else(7,False)if probe=='fail'else(137,probe=='oom')
 assert r['status']==r['executionStatus']==r['collectionStatus']=='PASS'
 if probe:assert r['retentionStatus']=='PASS'
 assert type(r['waitExitCode'])is int and r['waitExitCode']==code
 for view in(a,b):
  st=view['State'];assert st['Running']is False and type(st['ExitCode'])is int and st['ExitCode']==code and st['OOMKilled']is oom
  assert view['Id']==r['containerId']and view['Name'].lstrip('/')==r['container']and view['Config']['Image']==cfg['image']['image']
  assert view['Created']==r['containerIdentity']['created']and st['StartedAt']==r['containerIdentity']['startedAt']and st['FinishedAt']==r['containerIdentity']['finishedAt']
 assert logs['status']=='PASS'and type(logs['exitCode'])is int and logs['exitCode']==0
 assert F[p+logs['logFile']]['bytes']==logs['bytes']and F[p+logs['logFile']]['sha256']==logs['sha256']
 if not probe:
  cg=data(p+'CGROUP-COMPLETION.json');assert cg['containerId']==r['containerId'];raw=cg['raw'];assert raw['memory.swap.max'].strip()=='0'and raw['memory.swap.current'].strip()=='0'
  assert all(int(line.split()[1])==0 for line in raw['memory.events'].splitlines()if line.split()[0]in('oom','oom_kill'))
  profile=cfg['profiles']['target'if name in('resource-flow','resource-category','resource-preview-backend')else'browser'if name=='resource-browser'else'technical'];memory={'2g':2,'4g':4,'12g':12}[profile['memory']]*1024**3
  assert int(raw['memory.max'])==memory;quota,period=map(int,raw['cpu.max'].split());assert quota/period==float(profile['cpus'])
  assert b['Config']['User']=='10001:10001'and b['HostConfig']['ReadonlyRootfs']is True
 return {'status':'PASS','exitCode':code,'OOMKilled':oom,'containerId':r['containerId']}
def phase(name):
 folder='evidence/containers/'+name+'/gate/';p=data(folder+'PLAN.json');g=data(folder+'GATE-RESULT.json');art=data(folder+'ARTIFACTS.json')
 if name=='methods':required=[('r2-'+mode+'-'+group,ids)for mode in('production','sandbox')for group,ids in cfg['methodIDs'].items()]
 else:required=[('r2-'+name,phase_ids[name])]
 assert p['phase']==name and[(x['name'],x['expected'])for x in p['jobs']]==required and g['status']=='PASS'and g['sourceUnchanged']is True
 assert len(g['jobs'])==len(required)and [x['name']for x in g['jobs']]==[x[0]for x in required]
 for job,(n,ids),plan in zip(g['jobs'],required,p['jobs']):
  assert job['name']==n and job['kind']==plan['kind']=='unittest'and job['expected']==ids and job['status']=='PASS';exact(data(folder+plan['relativeResult']),ids,job['exitCode']);assert folder+n+'.log'in F
 assert art['complete']is True
 actual_files={n.removeprefix(folder)for n in F if n.startswith(folder)and not n.endswith('/ARTIFACTS.json')and not n.endswith('.writing')}
 assert actual_files=={x['path']for x in art['files']}
 for row in art['files']:assert F[folder+row['path']]['sha256']==row['sha256']and F[folder+row['path']]['bytes']==row['bytes']
 binding=data(folder+'BINDING.json');assert binding['phase']==name and binding['source']==source and binding['owner']==owner and binding['executionSHA256']==sha((PKG/'payload/ci/v331-r2/execution-manifest.json').read_bytes())
 assert data(folder+'SOURCE-PRE.json')==data(folder+'SOURCE-POST.json')==source
 count=check_native(folder,name)if name in native['nativeNames']else sum(len(ids)for _,ids in required)
 if name=='interruption':
  for mode in('production','sandbox'):
   for kind in('refresh','reconciliation','reader'):
    q=folder+mode+'-'+kind+'/';k=data(q+'KILLED.json');ready=data(q+'READY.json');rb=data(q+'READBACK.json')
    assert k['exitCode']==-9 and k['readySHA256']==F[q+'READY.json']['sha256']and rb['status']=='PASS'and rb['freshPID']!=ready['pid']and rb['killedPID']==ready['pid']
    assert all(rb[x]is True for x in('committedBusinessPreserved','previousLastSuccessPreserved','noticeRevisionsPreserved','readerNoReplay','foreignOwnerRejected'))
 if name in('resource-flow','resource-category','resource-browser'):
  scenario=data(folder+'scenario.json');assert scenario['status']=='PASS'and scenario['id']==name
  if name=='resource-flow':
   n=scenario['native'];assert n['rows']==10000 and n['registryRows']==50000 and n['dependentTasks']is True and n['result']['successful']==10000 and n['result']['errors']==0 and n['result']['manager_updates']==10000
   w=n['phaseWriter'];assert w['status']=='PASS'and w['readiness']is True and w['applySamples']>0 and w['windowIncludesCollectorWait']is False and w['ledgerSHA256']==F[folder+w['ledger']]['sha256']==scenario['ledgerSHA256'];assert n['actualOfficerHTTPWrites']['status']=='PASS'and n['actualOfficerHTTPWrites']['actualWrites']>0 and not n['actualOfficerHTTPWrites']['errors']
  elif name=='resource-category':assert scenario['rows']==10000 and scenario['nonexistent']==1000 and scenario['registry']==50000 and scenario['xlsxRows']==10000 and scenario['primaryRowsPreserved']is True
  else:
   n=scenario['native'];assert n['rows']==10000 and n['targetCgroupVerified']is True and n['separateBackendCgroup']is True and not n['pageErrors']and not n['metricErrors']and F[folder+'first-preview/first-preview.png']['bytes']>0
 return {'status':'PASS','actualNativeCases':count,'parentChildInventory':'EXACT','outcomes':'ALL_PASS_NO_UNAPPROVED_SKIP','container':container(name)}
journal=ns['texts'].get('evidence/PREPARE-PROGRESS.jsonl','');events=[];invalid=[]
for index,line in enumerate(journal.splitlines(),1):
 try:events.append(json.loads(line))
 except ValueError:invalid.append({'line':index,'bytes':len(line.encode())})
save(E/'PREPARE-TIMING-READBACK.json',{'UTC':utc(),'journalSHA256':F.get('evidence/PREPARE-PROGRESS.jsonl',{}).get('sha256'),'eventCount':len(events),'invalidLines':invalid,'endEvents':[x for x in events if x.get('event')=='END'],'lastEvent':events[-1]if events else None,'scope':'original current-run durable timings; incomplete events stay incomplete'})
resources=[];homes=[]
for name,d in J.items():
 if name.endswith('CGROUP-COMPLETION.json'):
  raw=d['raw'];resources.append({'path':name,'containerId':d['containerId'],'observedAt':d['observedAt'],'cpuMax':raw['cpu.max'],'memoryMax':raw['memory.max'],'memoryPeak':raw['memory.peak'],'memoryPeakMiB':int(raw['memory.peak'])/1024**2,'swapMax':raw['memory.swap.max'],'swapCurrent':raw['memory.swap.current'],'memoryEvents':raw['memory.events']})
 if name.endswith('HOME-RUNTIME.json'):homes.append({'path':name,**{k:d.get(k)for k in('status','context','changedKeys','home','runtimeRemoved','cleanupErrors','effectiveInheritance','primaryError','childExitCode')}})
save(E/'ACTUAL-RESOURCE-HOME-SUMMARY.json',{'resources':resources,'HOME':homes,'backendLifecycle':J.get('evidence/host/BROWSER-LIFECYCLE.json'),'actualSource':cfg['frozenSource']})
entry_summaries=[]
for name,value in J.items():
 if name.endswith('CHILD-ENTRY.json'):entry_summaries.append({'path':name,'ownerMatchesCurrentRun':value.get('owner')==owner,'phase':value.get('phase'),'pid':value.get('pid'),'environment':value.get('environment')})
save(E/'ACTUAL-CHILD-ENTRY-READBACK.json',{'currentOwner':owner,'children':entry_summaries,'specialPathGuardsControllerBoundary':True if any(x['phase']=='path-guards'for x in entry_summaries)else 'NOT_CONFIRMED','NoPriorPASSImported':True})
results=[]
for p in ns['phases']:
 name=p['phase'];row=dict(p)
 if p['status']=='PASS':
  try:
   if name in cfg['mandatoryPhases']:row['independentReadback']=phase(name)
   elif name=='retention':row['independentReadback']={'status':'PASS','cases':[container('selfcheck-'+s,s)for s in('success','fail','kill','oom')]}
   elif name=='prepare':assert data('evidence/PHASE-prepare.json')['owner']==owner and data('evidence/SOURCE-PRE.json')==source;row['independentReadback']={'status':'PASS','sourceFiles':1495}
   elif name=='verify-image':assert data('evidence/host/IMAGE.json')['runtime']==cfg['image'];row['independentReadback']={'status':'PASS','runtime':cfg['image']}
  except Exception:row.update(status='FAIL_INDEPENDENT_READBACK',readbackError=traceback.format_exc())
 results.append(row)
overall=load(E/'RUN-FINAL.json')['conclusion'];always=J.get('evidence/host/ALWAYS.json');cleanup=J.get('evidence/host/CLEANUP.json');export=ns['receipt'];issues=[]
for label,value in [('OriginalCI',overall=='success'),('AllMandatoryPhases',all(r['status']=='PASS'for r in results)),('Collector',isinstance(always,dict)and always.get('status')=='PASS'),('Cleanup',isinstance(cleanup,dict)and cleanup.get('status')=='PASS'),('Export',export.get('status')=='PASS'),('ActualFinal',ns['actual_final']=='PASS')]:
 if not value:issues.append(label)
if not issues:
 try:phase('resource-preview-backend');assert data('evidence/PHASE-resource-preview-backend.json')['owner']==owner
 except Exception:issues.append('ResourcePreviewBackendReadback')
report={'Result':'PASS_LINUX_NATIVE_SCOPE'if not issues else'NO_GO_LINUX_ACCEPTANCE','UTC':utc(),'RunId':rid,'Attempt':1,'Head':head,'Tree':TREE,'Source':cfg['frozenSource'],'OriginalCI':overall,'ActualFinal':ns['actual_final'],'Phases':results,'Issues':issues,'OriginalFailures':ns['failures'],'OriginalExportReceiptStatus':export.get('status'),'Integrity':'PASS','PostCIOperationalGuards':'SEPARATE_REQUIRED','Release':'NO_GO','Rerun':0}
save(E/'INDEPENDENT-NATIVE-READBACK.json',report)
print(json.dumps({'Result':report['Result'],'OriginalCI':overall,'ActualFinal':ns['actual_final'],'Issues':issues,'Phases':[(r['phase'],r['status'])for r in results]},ensure_ascii=False))
