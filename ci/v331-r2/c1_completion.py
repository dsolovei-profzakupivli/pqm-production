"""Owner-approved exact C1 proof-origin bridge. Stock guards remain default."""
from pathlib import Path
from collections import Counter
import json,os,subprocess,time
import c1_prior as C
H=Path(__file__).resolve().parent
T1_ID='sandbox|r1_browser|transition:history-resize'
def fresh_phases():return C.policy()['freshPhases']
def key_rows(ids):
 seen=Counter();rows=[]
 for n in ids:seen[n]+=1;rows.append({'ID':n,'occurrence':seen[n]})
 return rows
def admit_record(record,result,current_owner,execution,policy_sha):
 assert record['type']=='C1_PRIOR_ADMISSION_V1'and record['currentOwner']==current_owner and record['executionSHA256']==execution and record['policySHA256']==policy_sha and record['proof']==result,'C1_PRIOR_BINDING_DRIFT'
 proof=record['freshFullProviderReadback'];assert proof['performed']is True and proof['downloadedFullArchive']is True and type(proof['observedAt'])is float,'C1_FRESH_FULL_PROVIDER_READBACK'
 C.metadata(proof['artifactMetadata'],proof['runMetadata'])
 return result
def read(root,*,fetch=False,fresh=False):
 import r2_host as S
 root=Path(root);S.owned(root);S.initialize_validation(root)
 cfg=S.CFG['approvedCompletion'];assert cfg['policySHA256']==S.sha(H/'c1-policy.json') and cfg['version']=='OWNER_APPROVED_T1_C1_N_V1','C1_POLICY_BINDING'
 pin=C.policy()['original'];folder=root/'prior/current-completion';api='repos/'+S.CFG['repository']
 def get(route):return json.loads(S.NATIVE_RUN(['gh','api','--method','GET',api+route],capture_output=True,check=True).stdout)
 if fetch:
  folder.mkdir(parents=True,mode=0o700,exist_ok=False);meta=get('/actions/artifacts/'+str(pin['artifact']));run=get('/actions/runs/'+str(pin['run']));C.metadata(meta,run)
  with(folder/'original.zip').open('xb')as out:S.NATIVE_RUN(['gh','api','--method','GET',api+'/actions/artifacts/'+str(pin['artifact'])+'/zip'],stdout=out,stderr=subprocess.PIPE,check=True)
  (folder/'original.zip').chmod(0o444);S.save(folder/'metadata.json',meta);S.save(folder/'run.json',run)
 elif fresh:meta=get('/actions/artifacts/'+str(pin['artifact']));run=get('/actions/runs/'+str(pin['run']))
 else:meta=S.load(folder/'metadata.json');run=S.load(folder/'run.json')
 archive=folder/'original.zip';assert archive.is_file()and not archive.is_symlink()and archive.stat().st_mode&0o222==0,'C1_READONLY_ORIGINAL_ZIP'
 result=C.verify(C.Archive(archive),meta,run)
 if fetch:
  S.save(root/'evidence/C1-PRIOR.json',{'type':'C1_PRIOR_ADMISSION_V1','currentOwner':S.current(root),'executionSHA256':os.environ['R2_EXECUTION_SHA'],'policySHA256':S.sha(H/'c1-policy.json'),'proof':result,'freshFullProviderReadback':{'performed':True,'downloadedFullArchive':True,'observedAt':time.time(),'artifactMetadata':meta,'runMetadata':run}})
 else:
  admit_record(S.load(root/'evidence/C1-PRIOR.json'),result,S.current(root),os.environ['R2_EXECUTION_SHA'],S.sha(H/'c1-policy.json'))
 return result

def require(root,owner,execution):
 import r2_host as S
 root=Path(root);S.owned(root);assert owner==S.current(root)and execution==os.environ['R2_EXECUTION_SHA']==S.sha(H/'execution-manifest.json'),'C1_CURRENT_OWNER_EXECUTION'
 result=read(root)
 from background_closed import read as closed_background
 b0=closed_background(root);assert b0['currentOwner']==owner and b0['source']==owner['source'],'C1_FRESH_B0'
 assert result['priorCount']==358 and result['closedHistorical']['current178']==178 and result['closedHistorical']['identity2']==2,'C1_CLOSED_SCOPE_REQUIRED'
 return result

def seed(root):
 import r2_host as S
 root=Path(root);assert os.geteuid()==0 and os.sys.platform.startswith('linux'),'C1_ACTUAL_LINUX_HOST'
 S.execution(os.environ['R2_EXECUTION_SHA']);S.owned(root);S.verify_preflight_boundary(root)
 assert S.load(root/'evidence/host/IMAGE.json')['status']=='PASS'and S.load(root/'evidence/PHASE-retention.json')=={'status':'PASS','owner':S.current(root)},'C1_FRESH_IMAGE_RETENTION'
 from background_closed import read as closed_background
 closed_background(root,fetch=True);read(root,fetch=True);require(root,S.current(root),os.environ['R2_EXECUTION_SHA'])

def aggregate(prior,fresh,*,current_owner):
 p=C.policy();assert prior['type']=='C1_EXACT_PRIOR358_RECOMPUTED_V1' and prior['status']=='PASS_ELIGIBLE_PRIOR_ONLY'and prior['source']==p['source']and prior['originalOwner']==C.owner()and prior['artifact']==p['original']['artifact']and prior['zipSHA256']==p['original']['zipSHA256'],'C1_UNION_PRIOR_ORIGIN'
 wanted=[{'ID':r['ID'],'occurrence':r['occurrence']}for r in p['selected']];assert prior['selected']==wanted and len(wanted)==358 and len(fresh)==137,'C1_UNION_COUNTS'
 assert all(isinstance(r['ID'],str)and type(r['occurrence'])is int and r['occurrence']>0 for r in wanted+fresh),'C1_TYPED_INSTANCE_MULTIPLICITY'
 expected_fresh={(r['ID'],r['occurrence'])for r in p['fresh']};assert {(r['ID'],r['occurrence'])for r in fresh}==expected_fresh and len(expected_fresh)==137 and all(r['status']=='PASS'and r['origin']=='FRESH_ACTUAL_PASS'for r in fresh),'C1_FRESH_EXACT137'
 assert current_owner['source']==p['source']and current_owner['image']==p['image']['image']and current_owner['attempt']=='1'and current_owner['run'].isdigit()and current_owner['ciSHA']!=prior['originalOwner']['ciSHA']and all(r['owner']==current_owner for r in fresh),'C1_FRESH_DISTINCT_OWNER_ORIGIN'
 expected_paths={'containers/browser/gate/phase-outcomes.json','containers/browser-extra/gate/phase-outcomes.json','containers/browser-parent/gate/phase-outcomes.json'}
 assert all(r['receipt']in expected_paths and isinstance(r['receiptSHA256'],str)and len(r['receiptSHA256'])==64 and all(c in'0123456789abcdef'for c in r['receiptSHA256'])for r in fresh),'C1_FRESH_RECEIPT_PROVENANCE'
 phases=C.load(H/'phase-ids.json');expected=key_rows(phases['current-oauth']+phases['browser']+phases['browser-extra']+phases['browser-parent'])
 keys=lambda rows:[(r['ID'],r['occurrence'])for r in rows]
 union=keys(wanted)+keys(fresh);assert len(set(union))==len(union)==495 and set(union)==set(keys(expected)),'C1_NORMATIVE495_EXACT_UNION'
 return {'type':'C1_CURRENT495_DISTINCT_ORIGINS_V1','status':'PASS_CURRENT_AFFECTED_495_C1','priorActualPASS':358,'freshActualPASS':137,'required':495,'all495Fresh':False,'historical253RelabeledCurrent':False,'priorOwner':prior['originalOwner'],'priorArtifact':prior['artifact'],'priorZIP_SHA256':prior['zipSHA256'],'instances':[dict(r,status='PASS',origin='PRIOR_ACTUAL_PASS')for r in wanted]+fresh}

def current_union(root,owner,execution):
 import r2_host as S
 root=Path(root);prior=require(root,owner,execution);fresh=[]
 for phase in('browser','browser-extra','browser-parent'):
  folder=root/'evidence/containers'/phase/'gate';S.semantic(folder,phase)
  ids=[T1_ID]if phase=='browser'else S.load(H/'phase-ids.json')[phase]
  result=S.load(folder/'phase-outcomes.json');from validation.v330_gate_accounting_v3 import actual
  actual(result,ids,0);binding=S.load(folder/'BINDING.json');assert binding['owner']==owner and binding['executionSHA256']==execution,'C1_FRESH_UNION_BINDING'
  phase_row=S.load(root/'evidence'/('PHASE-'+phase+'.json'));assert phase_row['status']=='PASS'and phase_row['owner']==owner,'C1_FRESH_PARENT_RECEIPT'
  fresh.extend(dict(r,status='PASS',origin='FRESH_ACTUAL_PASS',owner=owner,receipt='containers/'+phase+'/gate/phase-outcomes.json',receiptSHA256=S.sha(folder/'phase-outcomes.json'))for r in key_rows(ids))
 return aggregate(prior,fresh,current_owner=owner)

def validate(root,S):
 root=Path(root);S.verify_preflight_boundary(root);S.owned(root);prior=require(root,S.current(root),os.environ['R2_EXECUTION_SHA']);priors=S.verify_priors(root)
 record=S.load(root/'evidence/PRIOR-EVIDENCE.json');assert record['status']=='PASS'and record['currentOwner']==S.current(root)and record['priors']==priors and record['historicalComponentsOnly']is True,'C1_PRIMARY253_REQUIRED'
 assert(root/'OWNER.json').read_bytes()==(root/'evidence/original-run-root/OWNER.json').read_bytes(),'C1_ROOT_OWNER_BYTES'
 d=S.driver(root);platform=S.load(root/'evidence/PLATFORM-PREFLIGHT.json');assert platform['status']=='PASS'and platform['owner']==S.current(root),'C1_FRESH_PLATFORM'
 for name in ['prepare','retention']+fresh_phases():
  row=S.load(root/'evidence'/('PHASE-'+name+'.json'));assert row['status']=='PASS'and row['owner']==S.current(root),('C1_MISSING_FRESH_PHASE',name)
 image=S.load(root/'evidence/host/IMAGE.json');assert image['status']=='PASS'and image['owner']==S.current(root)and image['runtime']==S.CFG['image'],'C1_FRESH_IMAGE_BINDING'
 assert S.load(root/'evidence/host/ALWAYS.json')['status']=='PASS'and S.load(root/'evidence/host/CLEANUP.json')['status']=='PASS'and not S.load(root/'evidence/host/CLEANUP.json')['errors'],'C1_FRESH_COLLECT_CLEANUP'
 assert S.load(root/'evidence/PHASE-resource-preview-backend.json')['status']=='PASS';d.validate_selfcheck(root/'evidence/containers',S.CFG['image']['image'])
 for name in ['selfcheck-'+s for s in('success','fail','kill','oom')]+fresh_phases()+['resource-preview-backend']:
  folder=root/'evidence/containers'/name;state=S.load(folder/'EXTERNAL-RESULT.json');before=S.load(folder/'container-inspect-always.json')[0];after=S.load(folder/'container-inspect-always-after-logs.json')[0];logs=S.load(folder/'container-always-retrieval.json')
  assessment=d.assess(folder,state,before,after,logs,prior=True);assert assessment['status']=='PASS',('C1_FRESH_RUNTIME',name,assessment)
  if not name.startswith('selfcheck-'):
   assert S.load(root/'evidence'/('PHASE-'+name+'.json'))['external']==state;group=S.load(folder/'CGROUP-COMPLETION.json');assert group['containerId']==state['containerId']and group['raw']['memory.peak'].strip().isdigit(),'C1_FRESH_CGROUP'
 S.completion_lifecycle(root);assert S.source(root/'source',posix=False)==S.load(root/'evidence/SOURCE-PRE.json'),'C1_POST_SOURCE'
 union=current_union(root,S.current(root),os.environ['R2_EXECUTION_SHA'])
 from rc1_gate import final as current_rc1_final
 rc1=current_rc1_final(root/'evidence',S.current(root),os.environ['R2_EXECUTION_SHA']);assert rc1['historical495']==union,'C1_RC1_UNION_BRIDGE'
 return {'status':'PASS','type':'C1_COMPLETION_PREUPLOAD_V1','owner':S.current(root),'currentPhases':fresh_phases(),'coverage':'HISTORICAL253_UNCHANGED_PLUS_CURRENT358PRIOR_137FRESH_PLUS_CURRENT_RC1','current495':union,'RC1':rc1,'historicalComponentEvidence':priors,'closedPrerequisites':prior['closedHistorical'],'originalCI52154168522':'FAILURE_PRESERVED','releaseGO':False,'externalCurrentCISuccessArtifactIntegrityOperationalControls':'STILL_REQUIRED'}

if __name__=='__main__':
 import sys
 seed(Path(sys.argv[1]))
