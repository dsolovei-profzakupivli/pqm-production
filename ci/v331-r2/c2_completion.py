"""Explicit C2 receipt origins; fresh guards and missing phases remain blocking."""
from pathlib import Path
import json,os,subprocess,sys,time
import c1_prior as C
import c1_completion as C1
import c1_remote as M
import c2_prior as P
H=Path(__file__).resolve().parent
def fresh_phases():return ['resource-category','resource-browser','postidentity']
def settings(S):
 cfg=S.CFG['approvedC2'];assert cfg['version']=='OWNER_APPROVED_H2_C2_V1'and cfg['policySHA256']==C.sha(H/'c2-policy.json'),'C2_POLICY_BINDING'
 return cfg
def admit(record,proof,owner,execution):
 assert record['type']=='C2_PRIOR_ADMISSION_V1'and record['proof']==proof and record['currentOwner']==owner and record['executionSHA256']==execution and record['policySHA256']==C.sha(H/'c2-policy.json'),'C2_ADMISSION_EXACT_BINDINGS'
 f=record['freshFullProviderReadback'];assert f['performed']is True and f['downloadedFullArchive']is True and type(f['observedAt'])is float,'C2_FULL_PROVIDER_READBACK_REQUIRED'
 P.metadata(f['artifactMetadata'],f['runMetadata'])
 assert owner['source']==proof['source']and owner['image']==proof['originalOwner']['image']and owner['attempt']=='1'and owner['run']!=proof['originalOwner']['run']and owner['ciSHA']!=proof['originalOwner']['ciSHA'],'C2_DISTINCT_NEW_OWNER'
 return proof
def read(root,*,fetch=False,fresh=False):
 import r2_host as S
 root=Path(root);S.owned(root);S.initialize_validation(root);settings(S)
 prior=C1.read(root);folder=root/'prior/accepted-completion';pin=P.policy()['origin'];api='repos/'+S.CFG['repository']
 def get(route):return json.loads(S.NATIVE_RUN(['gh','api','--method','GET',api+route],capture_output=True,check=True).stdout)
 if fetch:
  folder.mkdir(parents=True,mode=0o700,exist_ok=False);meta=get('/actions/artifacts/'+str(pin['artifact']));run=get('/actions/runs/'+str(pin['run']));P.metadata(meta,run)
  with(folder/'original.zip').open('xb')as output:S.NATIVE_RUN(['gh','api','--method','GET',api+'/actions/artifacts/'+str(pin['artifact'])+'/zip'],stdout=output,stderr=subprocess.PIPE,check=True)
  (folder/'original.zip').chmod(0o444);S.save(folder/'metadata.json',meta);S.save(folder/'run.json',run)
 elif fresh:meta=get('/actions/artifacts/'+str(pin['artifact']));run=get('/actions/runs/'+str(pin['run']))
 else:meta=S.load(folder/'metadata.json');run=S.load(folder/'run.json')
 P.metadata(meta,run);archive=folder/'original.zip'
 assert archive.is_file()and not archive.is_symlink()and archive.stat().st_mode&0o222==0 and C.sha(archive)==pin['zipSHA256'],'C2_READONLY_EXACT_ORIGINAL_ZIP'
 proof=P.assess(M.Archive(archive,meta,run),prior,folder,root/'source')
 if fetch:
  record={'type':'C2_PRIOR_ADMISSION_V1','currentOwner':S.current(root),'executionSHA256':os.environ['R2_EXECUTION_SHA'],
      'policySHA256':C.sha(H/'c2-policy.json'),'proof':proof,'freshFullProviderReadback':{'performed':True,'downloadedFullArchive':True,
      'observedAt':time.time(),'artifactMetadata':meta,'runMetadata':run}}
  admit(record,proof,S.current(root),os.environ['R2_EXECUTION_SHA']);S.save(root/'evidence/C2-PRIOR.json',record)
 else:admit(S.load(root/'evidence/C2-PRIOR.json'),proof,S.current(root),os.environ['R2_EXECUTION_SHA'])
 return proof
def require(root,owner,execution):
 import r2_host as S
 root=Path(root);S.owned(root);settings(S)
 assert owner==S.current(root)and execution==os.environ['R2_EXECUTION_SHA']==S.sha(H/'execution-manifest.json'),'C2_CURRENT_EXECUTION_OWNER'
 C1.require(root,owner,execution)
 return read(root)
def seed(root):
 import r2_host as S
 root=Path(root);assert os.geteuid()==0 and sys.platform.startswith('linux'),'C2_ACTUAL_LINUX_HOST'
 S.execution(os.environ['R2_EXECUTION_SHA']);S.owned(root);S.verify_preflight_boundary(root);settings(S)
 assert S.load(root/'evidence/host/IMAGE.json')['status']=='PASS'and S.load(root/'evidence/PHASE-retention.json')=={'status':'PASS','owner':S.current(root)},'C2_FRESH_IMAGE_RETENTION'
 from background_closed import read as background
 background(root,fetch=True);C1.read(root,fetch=True);read(root,fetch=True);require(root,S.current(root),os.environ['R2_EXECUTION_SHA'])
def current_union(root,owner,execution):
 proof=require(root,owner,execution)
 return union(proof)
def union(proof):
 assert proof['type']=='C2_EXACT_ACCEPTED_SCOPE_V1'and proof['status']=='PASS_ELIGIBLE_ACCEPTED_SCOPES_ONLY','C2_TYPED_SCOPE'
 original=proof['current495'];assert original['required']==495 and original['priorActualPASS']==358 and original['freshActualPASS']==137 and original['all495Fresh']is False,'C2_ORIGINAL495_ACCOUNTING'
 keys=lambda rows:[(r['ID'],r['occurrence'])for r in rows]
 p=C.policy();wanted=keys(p['selected'])+keys(p['fresh']);actual=keys(original['instances'])
 assert len(actual)==len(set(actual))==495 and set(actual)==set(wanted)and all(r['status']=='PASS'for r in original['instances']),'C2_EXACT495_INVENTORY'
 return {'type':'C2_CURRENT495_DISTINCT_PRIOR_ORIGINS_V1','status':'PASS_ACCEPTED_CURRENT495_PRIOR_ACTUAL_ONLY','required':495,
   'priorActualPASS':495,'freshThisRun':0,'all495Fresh':False,'originalUnion':original,'historical253RelabeledCurrent':False,
   'originArtifact':proof['originArtifact'],'originZIP_SHA256':proof['originZIP_SHA256'],'ownerBindingsRewritten':False}
def prior_listener(root):
 import r2_host as S
 proof=require(root,S.current(root),os.environ['R2_EXECUTION_SHA']);assert proof['E01']['status']=='PASS_PRIOR_ACTUAL_E01'and proof['E01']['owner']==proof['originalOwner'],'C2_PRIOR_LISTENER_SCOPE'
 return proof['E01']

def compose(proof,ui,historical,source,owner,execution,ui_index_sha):
 from rc1_gate import accounting
 assert proof['status']=='PASS_ELIGIBLE_ACCEPTED_SCOPES_ONLY'and proof['resourceFlow']['productOutcome']==proof['resourceFlow']['evidenceOutcome']==proof['resourceFlow']['executionOutcome']=='PASS','C2_PRIOR_RESOURCE_REQUIRED'
 assert ui['status']=='PASS_CURRENT_UI_CONTROLS'and historical==union(proof)and source==P.policy()['source']|{'files':1496,'identitySHA256':P.policy()['sourceIdentitySHA256']},'C2_COMPOSITE_REQUIRED_PARTS'
 assert owner['source']==proof['source']and owner!=proof['originalOwner']and execution!=P.policy()['origin']['executionManifestSHA256'],'C2_COMPOSITE_DISTINCT_OWNER'
 ids=C.load(H/'rc1-approved.json')['mandatoryIDs'];outcomes=[]
 for w in proof['writerOutcomes']:outcomes.append({'id':w['id'],'outcome':w['outcome'],'basis':'C2_PRIOR_ACTUAL_STOCK_HTTP_STORED_READBACK','originalOwner':proof['originalOwner'],'artifact':proof['originArtifact'],'receipt':'containers/resource-flow/gate/writer-results.json'})
 for id in ids:
  if '.N'in id:outcomes.append({'id':id,'outcome':'PASS','basis':'EXACT_PRIOR_NATIVE_AND_FRESH_UI_CHILDREN','priorOwner':proof['originalOwner'],'freshOwner':owner,'freshReceipt':'containers/resource-browser/gate/rc1-ui-index.json','freshReceiptSHA256':ui_index_sha})
 for id in ids:
  if '.M.'in id:outcomes.append({'id':id,'outcome':'PASS','basis':{'resource':proof['resourceFlow']['status'],'browser':ui['status'],'historical':historical['status'],'source':source,'completion':'FRESH_LIFECYCLE_AND_POSTIDENTITY_REQUIRED'},'executionSHA256':execution})
 counts=accounting(outcomes,proof['resourceFlow']['informational']);assert counts['stressOutcome']==proof['resourceFlow']['stressOutcome'],'C2_INFORMATIONAL_RESULT_CHANGED'
 return {'status':'PASS_C2_RC1_PREUPLOAD_ONLY','binding':owner,'productSource':owner['source'],**counts,'outcomes':outcomes,
   'informational':proof['resourceFlow']['informational'],'evidenceOutcome':'PASS','executionOutcome':'PASS','collectionOutcome':'PASS','retentionOutcome':'PASS',
   'historical495':historical,'supersededMapping':proof['superseded'],'originalFailurePreserved':True,'linuxReleaseGO':False,
   'resourceOrigin':{'owner':proof['originalOwner'],'artifact':proof['originArtifact'],'zipSHA256':proof['originZIP_SHA256']}}
def rc1_final(evidence,owner,execution):
 import r2_host as S
 from rc1_gate import verify_ui
 root=Path(evidence).parent;proof=require(root,owner,execution);evidence=Path(evidence)
 assert S.load(evidence/'host/CLEANUP.json')['status']==S.load(evidence/'host/ALWAYS.json')['status']=='PASS','C2_FRESH_RC1_CLEANUP'
 assert S.load(evidence/'PHASE-resource-category.json')['status']==S.load(evidence/'PHASE-postidentity.json')['status']=='PASS','C2_FRESH_RC1_PHASES'
 S.completion_lifecycle(root)
 ui=verify_ui(evidence/'containers/resource-browser/gate',owner)
 return compose(proof,ui,union(proof),S.source(root/'source',posix=False),owner,execution,S.sha(evidence/'containers/resource-browser/gate/rc1-ui-index.json'))
def validate(root,S):
 root=Path(root);S.verify_preflight_boundary(root);S.owned(root);proof=require(root,S.current(root),os.environ['R2_EXECUTION_SHA']);priors=S.verify_priors(root)
 record=S.load(root/'evidence/PRIOR-EVIDENCE.json');assert record['status']=='PASS'and record['currentOwner']==S.current(root)and record['priors']==priors and record['historicalComponentsOnly']is True,'C2_PRIMARY253_REQUIRED'
 assert(root/'OWNER.json').read_bytes()==(root/'evidence/original-run-root/OWNER.json').read_bytes(),'C2_ROOT_OWNER_BYTES'
 d=S.driver(root);platform=S.load(root/'evidence/PLATFORM-PREFLIGHT.json');assert platform['status']=='PASS'and platform['owner']==S.current(root),'C2_FRESH_PLATFORM'
 for name in ['prepare','retention']+fresh_phases():
  row=S.load(root/'evidence'/('PHASE-'+name+'.json'));assert row['status']=='PASS'and row['owner']==S.current(root),('C2_MISSING_FRESH_PHASE',name)
 image=S.load(root/'evidence/host/IMAGE.json');assert image['status']=='PASS'and image['owner']==S.current(root)and image['runtime']==S.CFG['image'],'C2_FRESH_IMAGE'
 assert S.load(root/'evidence/host/ALWAYS.json')['status']=='PASS'and S.load(root/'evidence/host/CLEANUP.json')['status']=='PASS'and not S.load(root/'evidence/host/CLEANUP.json')['errors'],'C2_FRESH_COLLECT_CLEANUP'
 assert S.load(root/'evidence/PHASE-resource-preview-backend.json')['status']=='PASS';d.validate_selfcheck(root/'evidence/containers',S.CFG['image']['image'])
 for name in ['selfcheck-'+s for s in('success','fail','kill','oom')]+fresh_phases()+['resource-preview-backend']:
  folder=root/'evidence/containers'/name;state=S.load(folder/'EXTERNAL-RESULT.json');before=S.load(folder/'container-inspect-always.json')[0];after=S.load(folder/'container-inspect-always-after-logs.json')[0];logs=S.load(folder/'container-always-retrieval.json')
  assessment=d.assess(folder,state,before,after,logs,prior=True);assert assessment['status']=='PASS',('C2_FRESH_RUNTIME',name,assessment)
  if not name.startswith('selfcheck-'):
   assert S.load(root/'evidence'/('PHASE-'+name+'.json'))['external']==state
   group=S.load(folder/'CGROUP-COMPLETION.json');assert group['containerId']==state['containerId']and group['raw']['memory.peak'].strip().isdigit(),'C2_FRESH_CGROUP'
 S.completion_lifecycle(root);assert S.source(root/'source',posix=False)==S.load(root/'evidence/SOURCE-PRE.json'),'C2_POST_SOURCE'
 current=union(proof);rc1=rc1_final(root/'evidence',S.current(root),os.environ['R2_EXECUTION_SHA']);assert rc1['historical495']==current
 return {'status':'PASS','type':'C2_COMPLETION_PREUPLOAD_V1','owner':S.current(root),'currentPhases':fresh_phases(),'coverage':'HISTORICAL253_UNCHANGED_CURRENT495_PRIOR_ACTUAL_FRESH_REMAINING_RC1',
    'current495':current,'RC1':rc1,'historicalComponentEvidence':priors,'closedPrerequisites':proof['closedHistorical'],'originalCI52171449457':'FAILURE_PRESERVED','releaseGO':False,
    'externalCurrentCISuccessArtifactIntegrityOperationalControls':'STILL_REQUIRED'}
if __name__=='__main__':seed(Path(sys.argv[1]))
