"""One exact V33.3 resource-browser completion, not a general continuation API."""
from pathlib import Path
import hashlib,json,os,subprocess,sys,time
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb')as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def settings(S):
 p=load(H/'resource-browser-policy.json');c=S.CFG['approvedResourceBrowserCompletion'];assert c['version']==p['version']=='V333_EXACT_RESOURCE_BROWSER_COMPLETION_V1'and c['policySHA256']==sha(H/'resource-browser-policy.json')
 assert S.CFG['frozenSource']==p['source']and S.CFG['profiles']==p['profiles']and S.CFG['image']==p['image']and S.CFG['phaseDeadlines']==p['phaseDeadlines']and S.CFG['mandatoryPhases']==p['freshPhases']==['resource-browser','postidentity']
 return p
def provider(S,meta,run,pin):
 assert type(meta['id'])is int and meta['id']==pin['artifact']and meta['expired']is False and meta['digest']=='sha256:'+pin['zipSHA256']and meta['workflow_run']['id']==pin['run']
 assert type(run['id'])is int and run['id']==pin['run']and type(run['run_attempt'])is int and run['run_attempt']==1 and run['head_sha']==pin['commit']and run['status']=='completed'and run['conclusion']=='failure'
 from datetime import datetime,timezone
 assert datetime.fromisoformat(meta['expires_at'].replace('Z','+00:00'))>datetime.now(timezone.utc)

def admitted_proof(p,proof,owner):
 assert proof['status']=='PASS_ELIGIBLE_CLOSED_ORIGIN_COMPONENTS'and proof['originOwner']==p['originOwner']and proof['source']==owner['source']==p['source']and proof['originSource']==p['originSource']
 assert proof['priorActualCurrent']==495 and proof['freshCurrent']==0 and proof['historical253']==253 and proof['originalWholeCI']=='FAILURE_PRESERVED'and proof['originalBindingsRewritten']is False and proof['resourceBrowserPriorImported']is False and proof['postidentityPriorImported']is False
 assert owner['run']!=p['originOwner']['run']and owner['ciSHA']!=p['originOwner']['ciSHA']and owner['image']==p['originOwner']['image']and owner['attempt']=='1'
 return True
def original_execution(S,root,p):
 folder=root/'prior/accepted-v333/original-execution'
 if folder.exists():
  assert folder.is_dir()and not folder.is_symlink()
  for n,r in p['originExecutionFiles'].items():assert (folder/n).is_file()and sha(folder/n)==r['sha256']
  return folder
 folder.mkdir(mode=0o700);assert S.git('rev-parse',p['origin']['commit']+':ci/v331-r2').decode().strip()==p['origin']['executionTree'],'EXACT_PARENT_EXECUTION_TREE'
 rows=p['originExecutionFiles'];raw=S.NATIVE_RUN(['git','-c','safe.directory='+str(Path(os.environ['GITHUB_WORKSPACE'])),'cat-file','--batch'],cwd=os.environ['GITHUB_WORKSPACE'],env=S.git_environment(),input=('\n'.join(r['oid']for r in rows.values())+'\n').encode(),capture_output=True,check=True).stdout;at=0
 for n,r in rows.items():
  end=raw.index(b'\n',at);oid,kind,size=raw[at:end].decode().split();size=int(size);b=raw[end+1:end+1+size];at=end+2+size
  assert kind=='blob'and oid==r['oid']and size==r['bytes']and hashlib.sha256(b).hexdigest()==r['sha256'];path=folder/n;assert path.resolve().is_relative_to(folder.resolve());path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b);path.chmod(0o444)
 assert at==len(raw);return folder
def read(S,root,*,fetch=False,fresh=False,observations=None):
 root=Path(root);S.owned(root);S.initialize_validation(root);p=settings(S);folder=root/'prior/accepted-v333'
 if fetch:folder.mkdir(parents=True,mode=0o700,exist_ok=False)
 assert folder.is_dir()and not folder.is_symlink()and folder.resolve().is_relative_to(root.resolve())
 def get(route):return json.loads(S.NATIVE_RUN(['gh','api','--method','GET','repos/'+S.CFG['repository']+route],capture_output=True,text=True,check=True).stdout)
 for label,pin in [('origin',p['origin']),('primary',p['primary'])]:
  if fetch or fresh:meta=get('/actions/artifacts/'+str(pin['artifact']));run=get('/actions/runs/'+str(pin['run']))
  else:meta=load(folder/(label+'-metadata.json'));run=load(folder/(label+'-run.json'))
  provider(S,meta,run,pin)
  if observations is not None:observations[label]={'artifactMetadata':meta,'runMetadata':run,'freshGET':fresh or fetch,'observedAt':time.time()}
  archive=folder/(label+'.zip')
  if fetch:
   with archive.open('xb')as out:S.NATIVE_RUN(['gh','api','--method','GET','repos/'+S.CFG['repository']+'/actions/artifacts/'+str(pin['artifact'])+'/zip'],stdout=out,stderr=subprocess.PIPE,check=True)
   archive.chmod(0o444);S.save(folder/(label+'-metadata.json'),meta);S.save(folder/(label+'-run.json'),run)
  assert archive.is_file()and not archive.is_symlink()and archive.stat().st_mode&0o222==0 and sha(archive)==pin['zipSHA256']
 execution=original_execution(S,root,p);ident=load(H/'source-identity.json');mapping={'trees':p['source'],'entries':ident['productEntries']+ident['validationEntries'],'sourceMapping':{r['path']:str(root/'source'/r['path'])for r in ident['productEntries']+ident['validationEntries']}};S.save(folder/'source-map.json',mapping)
 output=folder/'typed-proof.json';args=[sys.executable,'-B',str(H/'completion_prior_worker.py'),'--policy',str(H/'resource-browser-policy.json'),'--execution',str(execution),'--archive',str(folder/'origin.zip'),'--metadata',str(folder/'origin-metadata.json'),'--run',str(folder/'origin-run.json'),'--source-map',str(folder/'source-map.json'),'--primary',str(folder/'primary.zip'),'--primary-metadata',str(folder/'primary-metadata.json'),'--primary-run',str(folder/'primary-run.json'),'--output',str(output)]
 result=S.NATIVE_RUN(args,capture_output=True,text=True);S.save(root/'evidence/PRIOR-READBACK-PROCESS.json',{'argv':args,'exitCode':result.returncode,'stdout':result.stdout,'stderr':result.stderr,'currentOwner':S.current(root),'primaryOutcomesPreserved':True});assert type(result.returncode)is int and result.returncode==0,'TYPED_PRIOR_READBACK_FAILED';proof=load(output)
 assert proof['policySHA256']==sha(H/'resource-browser-policy.json');admitted_proof(p,proof,S.current(root))
 record_path=root/'evidence/V333-COMPLETION-PRIOR.json'
 if fetch:S.save(record_path,{'type':'V333_EXACT_PRIOR_ADMISSION_V1','currentOwner':S.current(root),'executionSHA256':os.environ['R2_EXECUTION_SHA'],'policySHA256':sha(H/'resource-browser-policy.json'),'proof':proof,'fullProviderArchivesRead':True,'observedAt':time.time(),'originalWholeCI':'FAILURE_PRESERVED'})
 record=load(record_path);assert record['type']=='V333_EXACT_PRIOR_ADMISSION_V1'and record['currentOwner']==S.current(root)and record['executionSHA256']==os.environ['R2_EXECUTION_SHA']and record['policySHA256']==sha(H/'resource-browser-policy.json')and record['proof']==proof and record['fullProviderArchivesRead']is True
 return proof
def prior(S,root,*,fresh=False,observations=None):
 proof=read(S,root,fresh=fresh,observations=observations);return {'primary':proof['components']['historical253']['prior'],'acceptedV333':proof}
def seed(S,root):
 S.verify_preflight_boundary(root);S.owned(root);assert S.load(root/'evidence/host/IMAGE.json')['status']=='PASS'and S.load(root/'evidence/PHASE-retention.json')=={'status':'PASS','owner':S.current(root)}
 proof=read(S,root,fetch=True);S.save(root/'evidence/PRIOR-EVIDENCE.json',{'status':'PASS','currentOwner':S.current(root),'historicalComponentsOnly':True,'priors':{'primary':proof['components']['historical253']['prior'],'acceptedV333':proof},'currentOutcomesImportedByPrimary':0,'acceptedCurrent495SeparateOrigin':True,'originalMetadata':{},'priorZIPRetainedOutsideExportUntilFinal':True})
def lifecycle(S,root,stock):
 proof=read(S,root);assert proof['components']['W01_E01']['status']=='PASS_ORIGINAL_NATIVE_TERMINAL_PRODUCER_AND_KERNEL_LISTENER'
 return stock(root)
def validate(S,root):
 root=Path(root);S.verify_preflight_boundary(root);S.owned(root);p=settings(S);proof=read(S,root);owner=S.current(root);execution=os.environ['R2_EXECUTION_SHA'];record=S.load(root/'evidence/PRIOR-EVIDENCE.json');assert record['status']=='PASS'and record['currentOwner']==owner and record['priors']=={'primary':proof['components']['historical253']['prior'],'acceptedV333':proof}and record['historicalComponentsOnly']is True and record['currentOutcomesImportedByPrimary']==0
 assert(root/'OWNER.json').read_bytes()==(root/'evidence/original-run-root/OWNER.json').read_bytes();d=S.driver(root)
 assert S.load(root/'evidence/PLATFORM-PREFLIGHT.json')['status']=='PASS'and S.load(root/'evidence/PLATFORM-PREFLIGHT.json')['owner']==owner
 for phase in ['prepare','retention','resource-browser','postidentity']:
  r=S.load(root/'evidence'/('PHASE-'+phase+'.json'));assert r['status']=='PASS'and r['owner']==owner
 assert S.load(root/'evidence/host/IMAGE.json')['status']=='PASS'and S.load(root/'evidence/host/IMAGE.json')['owner']==owner and S.load(root/'evidence/host/ALWAYS.json')['status']=='PASS'and S.load(root/'evidence/host/CLEANUP.json')['status']=='PASS'and not S.load(root/'evidence/host/CLEANUP.json')['errors']
 assert S.load(root/'evidence/PHASE-resource-preview-backend.json')['status']=='PASS';d.validate_selfcheck(root/'evidence/containers',S.CFG['image']['image'])
 for name in ['selfcheck-'+s for s in('success','fail','kill','oom')]+['resource-browser','postidentity','resource-preview-backend']:
  folder=root/'evidence/containers'/name;state=S.load(folder/'EXTERNAL-RESULT.json');before=S.load(folder/'container-inspect-always.json')[0];after=S.load(folder/'container-inspect-always-after-logs.json')[0];logs=S.load(folder/'container-always-retrieval.json');assessment=d.assess(folder,state,before,after,logs,prior=True);assert assessment['status']=='PASS',('CURRENT_COMPLETION_RUNTIME',name,assessment)
  if not name.startswith('selfcheck-'):
   assert S.load(root/'evidence'/('PHASE-'+name+'.json'))['external']==state;group=S.load(folder/'CGROUP-COMPLETION.json');assert group['containerId']==state['containerId']and group['raw']['memory.peak'].strip().isdigit()
 S.completion_lifecycle(root);source=S.source(root/'source',posix=False);assert source==S.load(root/'evidence/SOURCE-PRE.json')
 from rc1_gate import verify_ui,accounting
 ui=verify_ui(root/'evidence/containers/resource-browser/gate',owner);assert ui['status']=='PASS_CURRENT_UI_CONTROLS'
 required=S.load(H/'rc1-approved.json')['mandatoryIDs'];outcomes=[]
 for w in proof['writerOutcomes']:outcomes.append({'id':w['id'],'outcome':w['outcome'],'basis':'PRIOR_ACTUAL_STOCK_HTTP_STORED_READBACK','originOwner':proof['originOwner'],'artifact':proof['originArtifact'],'zipSHA256':proof['originZIP_SHA256']})
 for ident in required:
  if '.N'in ident:outcomes.append({'id':ident,'outcome':'PASS','basis':'EXACT_PRIOR_NATIVE_PLUS_FRESH_FULL_UI_CHANGED_CONSUMERS','priorOwner':proof['originOwner'],'freshOwner':owner,'freshUIIndexSHA256':S.sha(root/'evidence/containers/resource-browser/gate/rc1-ui-index.json')})
 for ident in required:
  if '.M.'in ident:outcomes.append({'id':ident,'outcome':'PASS','basis':{'priorResource':proof['components']['resourceFlow']['status'],'freshBrowser':ui['status'],'historical253':'STRICT_PRIOR_COMPONENTS_NEW_SOURCE_APPLICABILITY','current495':'PRIOR_ACTUAL495_NOT_FRESH','freshSource':source,'freshLifecyclePostidentity':'PASS'},'executionSHA256':execution})
 info=proof['components']['resourceFlow']['informational'];counts=accounting(outcomes,info);assert counts['testsRun']==35 and counts['informationalCount']==2
 current={'type':'V333_EXACT_CURRENT495_PRIOR_V1','status':'PASS_ELIGIBLE_PRIOR_ACTUAL495','required':495,'priorActualPASS':495,'freshActualPASS':0,'instances':proof['current495'],'originOwner':proof['originOwner'],'originArtifact':proof['originArtifact'],'originalWholeCI':'FAILURE_PRESERVED','sourceApplicabilityPolicySHA256':sha(H/'resource-browser-policy.json')}
 rc1={'status':'PASS_V333_COMPLETION_RC1_PREUPLOAD_ONLY','binding':owner,'productSource':p['source'],**counts,'outcomes':outcomes,'informational':info,'historical495':current,'evidenceOutcome':'PASS','executionOutcome':'PASS','collectionOutcome':'PASS','retentionOutcome':'PASS','originalFailurePreserved':True,'linuxReleaseGO':False,'supersededMapping':proof['components']['superseded']}
 return {'status':'PASS','type':'V333_EXACT_RESOURCE_BROWSER_COMPLETION_PREUPLOAD_V1','owner':owner,'currentPhases':p['freshPhases'],'coverage':'HISTORICAL253_PRIOR_CURRENT495_PRIOR_FRESH_RESOURCE_BROWSER_RC1_COMPLETION','current495':current,'RC1':rc1,'historicalComponentEvidence':record['priors'],'releaseGO':False,'externalCurrentCISuccessArtifactIntegrityOperationalControls':'STILL_REQUIRED'}
def install(S):
 settings(S);stock=S.completion_lifecycle;stock_phase=S.phase
 S.import_prior=lambda root:seed(S,root)
 S.verify_priors=lambda root,**kw:prior(S,root,**kw)
 S.validate=lambda root:validate(S,root)
 S.completion_lifecycle=lambda root:lifecycle(S,root,stock)
 def admitted_phase(root,name):
  read(S,root) # Closed eligibility is a blocking prerequisite, not a later label.
  return stock_phase(root,name)
 S.phase=admitted_phase
