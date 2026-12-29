"""Exact single-origin V33.3 typed readback in its immutable original execution."""
from pathlib import Path,PurePosixPath
from collections import Counter
import argparse,ast,hashlib,importlib.util,json,os,shutil,sys,tarfile,tempfile,zipfile
from completion_archive import Archive,sha
def load(p):return json.loads(Path(p).read_bytes())
def digest(b):return hashlib.sha256(b).hexdigest()
def origin_guards(policy,H,meta,runmeta):
 pin=policy['origin']
 assert meta['id']==pin['artifact']and meta['digest']=='sha256:'+pin['zipSHA256']and meta['expired']is False
 assert runmeta['id']==pin['run']and runmeta['run_attempt']==1 and runmeta['conclusion']=='failure'and runmeta['head_sha']==pin['commit']and runmeta['head_branch']==pin['branch']and runmeta['head_commit']['tree_id']==pin['tree']
 assert sha(H/'execution-manifest.json')==pin['executionManifestSHA256']
 for n,r in policy['originExecutionFiles'].items():assert (H/n).is_file()and not(H/n).is_symlink()and(H/n).stat().st_size==r['bytes']and sha(H/n)==r['sha256']
 return True
def methods_readback(e,H,owner,source_mapping):
 proof=load(H/'final-historical-proof.json');accounting=Path(source_mapping['validation/v330_gate_accounting_v3.py']);node=next(n for n in ast.parse(accounting.read_bytes()).body if isinstance(n,ast.FunctionDef)and n.name=='actual');ns={'Counter':Counter};exec(compile(ast.Module(body=[node],type_ignores=[]),'pinned-accounting','exec'),ns)
 spec=importlib.util.spec_from_file_location('exact_origin_f03',H/'f03_identity.py');F=importlib.util.module_from_spec(spec);spec.loader.exec_module(F);F.__file__='/execution/f03_identity.py'
 def archived(p):
  s=str(p);prefix='/evidence/gate/'
  if s=='/evidence/gate':return 'evidence/containers/methods/gate'
  return 'evidence/containers/methods/gate/'+s[len(prefix):]if s.startswith(prefix)else None
 def executable(p):
  s=str(p);assert s.startswith('/execution/');q=H/s[len('/execution/'):];assert q.resolve().is_relative_to(H.resolve());return q
 class ArchivedPath(PurePosixPath):
  def is_file(self):
   n=archived(self)
   return n in e.files if n else executable(self).is_file()
  def resolve(self,strict=False):
   assert '..'not in self.parts
   if strict:
    n=archived(self);assert n in e.files or n in e.directories,'ARCHIVE_MISSING_PATH'
   return self
  def is_symlink(self):return False # Archive rejected all special members before this view.
  def stat(self):
   from types import SimpleNamespace
   return SimpleNamespace(st_size=e.files[archived(self)]['bytes'])
 F.Path=ArchivedPath
 F.load=lambda p:json.loads(e.raw[archived(p)])if archived(p)else load(executable(p))
 F.file_sha=lambda p:e.files[archived(p)]['sha256']if archived(p)else sha(executable(p))
 inspect=e.j('containers/methods/container-inspect.json');assert len(inspect)==1
 ctx=F.archive_context(PurePosixPath('/evidence/gate'),owner,e.j('containers/methods/CONTEXT.json'),inspect[0],e.j('original-run-root/OWNER.json'))
 for n in ('container-inspect-after-logs.json','container-inspect-always.json','container-inspect-always-after-logs.json'):
  after=e.j('containers/methods/'+n);assert len(after)==1 and F.mount_mapping(owner,ctx['context'],after[0],ctx['rootOwner'])==F.mount_mapping(owner,ctx['context'],inspect[0],ctx['rootOwner'])
 import validation.v330_gate_artifacts_v3 as artifacts
 original_inventory=artifacts.inventory
 def archived_inventory(folder):
  prefix=archived(str(folder)+'/');assert prefix
  return [{'path':n[len(prefix):],'bytes':r['bytes'],'sha256':r['sha256']}for n,r in sorted(e.files.items())if n.startswith(prefix)and PurePosixPath(n).name!='ARTIFACTS.json'and not n.endswith('.writing')]
 artifacts.inventory=archived_inventory
 try:full=F.verify_methods(PurePosixPath('/evidence/gate'),proof,owner,path_context=ctx)
 finally:artifacts.inventory=original_inventory
 assert full==e.j('FINAL-PRECONDITIONS.json')['confirmations']['methods']['F1'],'ORIGINAL_FULL_METHODS_TYPED_PROOF_CHANGED'
 identities=[];counts=Counter()
 for group in proof['groups']:
  name=group['mode']+'-'+group['group'];report=e.j('containers/methods/gate/native/'+name+'/results.json');counts.update(r['status']for r in report['outcomes'])
  if group['group']=='current':
   treated=F.verify_group(PurePosixPath('/evidence/gate/native')/name,group,owner,path_context=ctx);assert treated==e.j('containers/methods/gate/'+group['mode']+'-current.json');identities.append(treated['identityConfirmationID'])
  else:ns['actual'](report,group['requiredIDs'],0)
 assert counts==Counter({'PASS':222})and identities==proof['F1']['identityConfirmationIDs'];pre=e.j('FINAL-PRECONDITIONS.json');assert pre['owner']==owner and pre['confirmations']['methods']['F1']['currentCounts']==dict(counts)and pre['confirmations']['methods']['F1']['identityConfirmations']==2
 return {'status':'PASS_ORIGINAL222_AND_F1_IDENTITY2','actual':222,'identityConfirmations':2,'source':owner['source'],'owner':owner,'originalFullTypedProof':full}
def external(e,phase,owner,execution,source):
 from validation.v330_ci_driver_v4 import identity
 p='containers/'+phase+'/';before=e.j(p+'container-inspect-always.json')[0];after=e.j(p+'container-inspect-always-after-logs.json')[0];state=e.j(p+'EXTERNAL-RESULT.json');logs=e.j(p+'container-always-retrieval.json')
 assert state['status']==state['executionStatus']==state['collectionStatus']=='PASS'and identity(before)==identity(after)==state['containerIdentity']
 for name in ('waitExitCode','containerExitCode'):assert type(state[name])is int and state[name]==0
 assert state['OOMKilled']is False and after['State']['OOMKilled']is False and after['Config']['User']=='10001:10001'and after['Config']['Image']==owner['image']and after['HostConfig']['ReadonlyRootfs']is True and after['HostConfig']['NetworkMode']=='none'
 assert type(logs['exitCode'])is int and logs['exitCode']==0 and logs['status']=='PASS'and e.files['evidence/'+p+logs['logFile']]['sha256']==logs['sha256']
 if phase in ('methods','akvatinta','interruption'):
  pre=e.j('FINAL-PRECONDITIONS.json');assert pre['owner']==owner and pre['executionSHA256']==execution and pre['confirmations'][phase]['actualCount']=={'methods':222,'akvatinta':6,'interruption':6}[phase]
  for row in pre['confirmations'][phase]['files']:assert e.files['evidence/'+p+row['path']]['sha256']==row['sha256']
 else:assert e.j('PHASE-'+phase+'.json')=={'status':'PASS','owner':owner,'external':state}
 assert e.j(p+'CONTEXT.json')['owner']==owner and e.j(p+'CONTEXT.json')['phase']==phase
 assert e.j(p+'gate/BINDING.json')=={'phase':phase,'owner':owner,'source':source,'executionSHA256':execution}
 assert e.j(p+'gate/SOURCE-PRE.json')==e.j(p+'gate/SOURCE-POST.json')==source
 return state
def run(a):
 policy=load(a.policy);H=Path(a.execution).resolve();assert H.is_dir()and not H.is_symlink();oldSI=load(H/'source-identity.json');cfg=load(H/'contract.json');pin=policy['origin'];meta=load(a.metadata);runmeta=load(a.run)
 origin_guards(policy,H,meta,runmeta);assert sha(Path(a.archive))==pin['zipSHA256']
 e=Archive(a.archive,meta,runmeta);owner=e.receipt['owner'];assert owner==policy['originOwner']and e.j('MANIFEST.json')['owner']==e.j('original-run-root/OWNER.json')==owner and e.receipt['status']=='FAIL'and e.j('PREUPLOAD-VERDICT.json')['status']=='FAIL'and e.receipt['members']==2439
 expected=owner['source']|{'files':1510,'identitySHA256':pin['sourceIdentitySHA256']};assert e.j('SOURCE-PRE.json')==expected and e.j('host/CLEANUP.json')=={'status':'PASS','errors':[],'primaryStatusesUnchanged':True,'source':expected}
 current=load(a.source_map);mapping=current['sourceMapping'];newentries={r['path']:r for r in current['entries']};oldentries={r['path']:r for r in oldSI['productEntries']+oldSI['validationEntries']};assert current['trees']==policy['source']and oldSI['productTree']==owner['source']['productTree']and newentries.keys()==oldentries.keys()
 changed=[]
 for n,r in newentries.items():
  p=Path(mapping[n]);b=p.read_bytes();assert not p.is_symlink()and len(b)==r['bytes']and digest(b)==r['sha256']
  if r!=oldentries[n]:changed.append(n)
 assert sorted(changed)==['app.js','pqm-public-assets.json'],'CLOSED_TWO_PATH_SOURCE_AMENDMENT'
 for n,row in policy['sourceChanges'].items():assert newentries[n]['sha256']==row['afterSHA256']and oldentries[n]['sha256']==row['beforeSHA256']
 stage=Path(tempfile.mkdtemp(prefix='own-origin-typed-',dir=Path(a.output).parent)).resolve()
 try:
  overrides={};newapp=Path(mapping['app.js']).read_bytes();token=b"protocolOfficerStored:x.protocol_officer_stored??'',";assert newapp.count(token)==1
  oldapp=newapp.replace(token,b'',1);oldassets=Path(mapping['pqm-public-assets.json']).read_bytes().replace(digest(newapp).encode(),digest(oldapp).encode())
  for n,b in [('app.js',oldapp),('pqm-public-assets.json',oldassets)]:
   assert digest(b)==oldentries[n]['sha256'];p=stage/'original-source-two-inputs'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);p.chmod(0o444);overrides[n]=p
  class File:
   def __init__(self,n):self.n=n
   def __fspath__(self):return str(overrides.get(self.n,mapping[self.n]))
   def is_file(self):return True
   def relative_to(self,root):assert root is sourceview;return PurePosixPath(self.n)
  class View:
   def rglob(self,p):assert p=='*';return [File(n)for n in oldentries]
  sourceview=View();validation_root=Path(mapping['validation/v330_gate_accounting_v3.py']).parent.parent
  sys.path[:0]=[str(H),str(validation_root)];import r2_runtime as R,v332_execution as V,rc1_gate as G,rc1_historical as HIST
  for module in (R,V,G,HIST):assert Path(module.__file__).resolve().is_relative_to(H),'ORIGIN_MODULE_SHADOW'
  from validation.v330_gate_accounting_v3 import actual
  assert sha(sys.modules['validation.v330_gate_accounting_v3'].__file__)==oldentries['validation/v330_gate_accounting_v3.py']['sha256']
  prefixes=['containers/'+x+'/'for x in policy['acceptedPhases']];e.stage(stage,prefixes)
  # Original required PNG bytes, not substitutes. No DB/source/full extraction.
  with zipfile.ZipFile(a.archive)as z,z.open('evidence.tar.gz')as stream,tarfile.open(fileobj=stream,mode='r|gz')as tar:
   for m in tar:
    if m.isfile()and m.name.startswith('evidence/containers/v333-contracts/')and m.name.endswith('.png'):
     b=tar.extractfile(m).read();assert digest(b)==e.files[m.name]['sha256'];p=stage/m.name.removeprefix('evidence/');p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
  phaseids=load(H/'phase-ids.json');components={};coverage=[]
  for phase in policy['acceptedPhases']:
   external(e,phase,owner,pin['executionManifestSHA256'],expected);folder=stage/'containers'/phase/'gate'
   if phase not in ('methods','akvatinta','interruption'):actual(e.j('containers/'+phase+'/gate/phase-outcomes.json'),phaseids[phase],0)
   if phase in('browser','browser-extra','browser-parent','startup','akvatinta'):V.verify_native(folder,phase,sourceview)
   if phase in('browser','browser-extra','browser-parent','current-oauth'):
    count=Counter()
    for ident in phaseids[phase]:count[ident]+=1;coverage.append({'ID':ident,'occurrence':count[ident],'phase':phase,'outcome':'PASS','originOwner':owner,'originArtifact':pin['artifact'],'originalReceiptSHA256':e.files['evidence/containers/'+phase+'/gate/phase-outcomes.json']['sha256']})
   if phase=='browser':
    from v333_t1 import verify as t1
    t1(folder,owner,{n:r['sha256']for n,r in oldentries.items()},expected)
   elif phase=='current-oauth':
    from rc1_oauth import verify
    verify(folder)
   elif phase=='v333-background':
    from v333_verify import verify_background
    components['background']=verify_background(folder,owner)
   elif phase=='v333-contracts':
    from v333_verify import verify_contracts
    from v333_current import verify
    components['existing182_12']=verify_contracts(folder,owner);components['REG091012']=verify(folder,owner)
   elif phase=='interruption':
    for mode in ('production','sandbox'):
     for kind in ('refresh','reconciliation','reader'):
      p=folder/(mode+'-'+kind);ready=load(p/'READY.json');killed=load(p/'KILLED.json');back=load(p/'READBACK.json');assert type(killed['exitCode'])is int and killed['exitCode']==-9 and killed['readySHA256']==sha(p/'READY.json')and ready['ownerContext']['owner']==back['ownerContext']['owner']==owner and back['freshPID']!=ready['pid']and back['killedPID']==ready['pid']and back['status']=='PASS'and all(back[k]is True for k in('previousLastSuccessPreserved','noticeRevisionsPreserved','readerNoReplay','foreignOwnerRejected','committedBusinessPreserved'))
   elif phase=='resource-flow':components['resourceFlow']=G.verify_resource(folder,owner)
   elif phase=='resource-category':
    d=load(folder/'scenario.json');assert d['status']=='PASS'and d['id']==phase and d['rows']==10000 and d['nonexistent']==1000 and d['registry']==50000 and d['xlsxRows']==10000 and d['primaryRowsPreserved']is True and all(m['sqlStatements']>0 and m['seconds']>=0 for m in d['measurements'].values());components['resourceCategory']=d
  assert len(coverage)==495 and Counter(r['phase']for r in coverage)==Counter({'browser':356,'browser-extra':36,'browser-parent':100,'current-oauth':3})
  components['methodsF1']=methods_readback(e,H,owner,mapping)
  HIST.verify_pins(H,load(H/'rc1-historical-pins.json'));HIST.selected_symbols(lambda kind,n:Path(mapping[n])if kind=='source'else H/n)
  primaryMeta=load(a.primary_metadata);primaryRun=load(a.primary_run);primary=HIST.verify_original_archive(Path(a.primary),validation_root,primaryMeta,primaryRun);assert primary['status']=='PASS_EXACT_253_REUSE_ELIGIBILITY_ONLY'
  prior=e.j('PRIOR-EVIDENCE.json');assert prior['status']=='PASS'and prior['currentOwner']==owner and prior['historicalComponentsOnly']is True;primaryOriginal=prior['priors']['primary'];assert primaryOriginal['reuseEligibleActual']==17 and primaryOriginal['currentHistoricalConfirmationActual']==236 and primaryOriginal['Reader56ExecutedOnce']is True and primaryOriginal['originalRun']==primary['originalRun']and primaryOriginal['originalArtifact']==primary['originalArtifact']and primaryOriginal['zipSHA256']==primary['zipSHA256']and primaryOriginal['originalArchiveComponents']==primary['components']
  components['historical253']={'status':'PASS_17_PRIMARY_PLUS_236_ORIGIN','prior':primaryOriginal,'freshCurrentExecutions':0}
  flow=stage/'containers/resource-flow/gate';components['superseded']=__import__('rc1_binding').superseded(flow,validation_root)
  n=e.j('containers/resource-flow/gate/apply-native-terminal.json');poll=e.j('containers/resource-flow/gate/apply-poll-return.json');observations=e.j('containers/resource-flow/gate/note-producer-observations.json');wf=e.j('containers/resource-flow/gate/writer-report.json')['windows']['apply'];sf=e.j('containers/resource-flow/gate/stress-report.json')['applyWindow']
  assert n['owner']==owner and n['actualCommitObserved']is True and n['state']==poll['state']=='completed'and n['processOwner']==n['expectedProcessOwner']and n['cycleID']==poll['cycleID']==wf['cycleID']and n['at_ns']==wf['end_ns']==sf['end_ns']==poll['nativeTerminal_ns']and poll['observed_ns']>=n['at_ns']and poll['pollDidNotSetWindowEnd']is True
  assert observations and all(type(d['processed'])is int and type(d['total'])is int and 0<=d['processed']<=d['total']==10000 and d['cycleID']==n['cycleID']and (not d['eligible']or d['state']=='applying'and d['total']-d['processed']>100)for d in observations)
  listen=e.j('containers/resource-flow/LISTEN.json');server=e.j('containers/resource-flow/gate/job/resource-flow/SERVER-PROFILE.json');assert type(listen['exitCode'])is int and listen['exitCode']==0 and listen['profile']==server and server['requestQueueSize']==128 and server['uid']==10001 and server['constructorOnly']is True and any(':'+str(server['socket'][1])in l and l.split()[2]=='128'for l in listen['stdout'].splitlines()[1:])
  components['W01_E01']={'status':'PASS_ORIGINAL_NATIVE_TERMINAL_PRODUCER_AND_KERNEL_LISTENER','listener':listen,'server':server,'owner':owner}
  output={'type':'V333_EXACT_RESOURCE_BROWSER_PRIOR_V1','status':'PASS_ELIGIBLE_CLOSED_ORIGIN_COMPONENTS','source':policy['source'],'originSource':owner['source'],'originOwner':owner,'originArtifact':pin['artifact'],'originZIP_SHA256':pin['zipSHA256'],'policySHA256':sha(a.policy),'components':components,'current495':coverage,'writerOutcomes':e.j('containers/resource-flow/gate/writer-results.json'),'historical253':253,'priorActualCurrent':495,'freshCurrent':0,'sourceAmendmentAppliedToEligibilityOnly':True,'originalBindingsRewritten':False,'originalWholeCI':'FAILURE_PRESERVED','resourceBrowserPriorImported':False,'postidentityPriorImported':False}
  Path(a.output).write_text(json.dumps(output,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(json.dumps({'status':output['status'],'currentPrior':495,'historicalPrior':253,'components':list(components),'localReadbackNotNewLinuxExecution':True}))
 finally:
  assert stage.parent==Path(a.output).parent.resolve()and stage.name.startswith('own-origin-typed-')
  for p in stage.rglob('*'):
   assert not p.is_symlink()and p.resolve().is_relative_to(stage)
   if p.is_file():p.chmod(0o600)
  shutil.rmtree(stage)
if __name__=='__main__':
 p=argparse.ArgumentParser()
 for n in ('policy','execution','archive','metadata','run','source-map','primary','primary-metadata','primary-run','output'):p.add_argument('--'+n,required=True)
 run(p.parse_args())
