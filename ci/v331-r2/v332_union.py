"""V33.2-R1 exact historical component union on the accepted r2_prior pattern.

Read-only original ZIP, no extraction or fabricated current phase receipts.
Native validators/accounting are the unchanged process-isolation implementation.
"""
from pathlib import Path,PurePosixPath
from collections import Counter
from contextlib import contextmanager
import ast,hashlib,json,tarfile,zipfile
HERE=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def digest(b):return hashlib.sha256(b).hexdigest()
def file_digest(p):
 h=hashlib.sha256()
 with Path(p).open('rb')as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def integer0(n):assert type(n)is int and n==0,'NATIVE_EXIT_NOT_INTEGER_ZERO'

def applicability(cfg):
 pins=cfg['unionApplicabilityPins']
 for key,want in pins['contractInputs'].items():assert cfg[key]==want,('HISTORICAL_CONTRACT_INPUT_CHANGED',key)
 for name,want in pins['unchangedFiles'].items():
  if name=='r2_scenarios.py'and cfg.get('diagnosticOnly')is True:
   raw=(HERE/name).read_text(encoding='utf8')
   routed="   if mode=='resource-flow':\n    from adapters.resource_diagnostic import main as diagnostic_main\n    diagnostic_main(out)\n   else:category(out)\n   after=R.source();"
   original="   (resource_flow if mode=='resource-flow'else category)(out);after=R.source();"
   assert raw.count(routed)==1,'EXACT_DIAGNOSTIC_ROUTE'
   # All bytes except this exact versioned diagnostic dispatch must retain the
   # accepted historical dependency hash. Original pins remain unchanged.
   assert digest(raw.replace(routed,original).encode())==want,('HISTORICAL_SCENARIOS_EXCEPT_EXACT_ROUTE',name)
  else:assert file_digest(HERE/name)==want,('HISTORICAL_EXECUTION_DEPENDENCY_CHANGED',name)
 nodes={n.name:n for n in ast.parse((HERE/'r2_host.py').read_bytes()).body if isinstance(n,ast.FunctionDef)}
 for name,want in pins['hostFunctions'].items():assert digest(ast.dump(nodes[name],include_attributes=False).encode())==want,('HISTORICAL_HOST_LAUNCH_FUNCTION_CHANGED',name)
 if cfg.get('diagnosticOnly')is True:
  assert cfg.get('resourceAcceptanceEligible')is False and cfg['mandatoryPhases']==['compatibility','resource-flow','postidentity'],'DIAGNOSTIC_SCOPE_IS_NOT_ACCEPTANCE'
  assert set(cfg['diagnosticAdapters'])=={'sqlite_observer.py','resource_diagnostic.py'},'EXACT_DIAGNOSTIC_ADAPTER_SET'
  assert {p.name for p in(HERE/'adapters').glob('*diagnostic*')}=={'resource_diagnostic.py'},'UNREGISTERED_DIAGNOSTIC_ADAPTER'
  for name,want in cfg['diagnosticAdapters'].items():assert file_digest(HERE/'adapters'/name)==want,('DIAGNOSTIC_ADAPTER_PIN',name)
 else:
  assert not list((HERE/'adapters').glob('*diagnostic*'))and not(HERE/'adapters/sqlite_observer.py').exists(),'DIAGNOSTIC_OBSERVER_PRESENT'

def metadata_contract(cfg,metadata,run):
 pin=cfg['priorEvidence']
 assert type(run['id'])is int and run['id']==pin['run']and type(run['run_attempt'])is int and run['run_attempt']==1,'ORIGINAL_RUN_ATTEMPT'
 assert run['head_sha']==pin['ciSHA']and run['head_commit']['tree_id']==pin['ciTree'],'ORIGINAL_HEAD_TREE'
 assert run['status']=='completed'and run['conclusion']=='failure'and run['workflow_id']==pin['workflowID']and run['event']=='workflow_dispatch'and run['head_branch']==pin['branch'],'ORIGINAL_FAILURE_WORKFLOW'
 assert metadata['id']==pin['artifact']and metadata['workflow_run']['id']==pin['run']and metadata['workflow_run']['head_sha']==pin['ciSHA']and metadata['digest']=='sha256:'+pin['zipSHA256']and metadata['expired']is False,'ORIGINAL_ARTIFACT_BINDING'

class Archive:
 def __init__(self,path,pin):
  path=Path(path);assert not path.is_symlink()and file_digest(path)==pin['zipSHA256'],'ORIGINAL_ZIP_IDENTITY'
  self.files={};self.json={};self.text={}
  with zipfile.ZipFile(path)as z:
   assert len(z.namelist())==3 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256','export-receipt.json'},'ORIGINAL_ZIP_MEMBERS'
   self.receipt=json.loads(z.read('export-receipt.json'));assert self.receipt['status']=='FAIL','ORIGINAL_EXPORT_FAILURE_CHANGED'
   h=hashlib.sha256()
   with z.open('evidence.tar.gz')as f:
    for b in iter(lambda:f.read(1024**2),b''):h.update(b)
   assert h.hexdigest()==pin['tarSHA256']==self.receipt['archiveSHA256'],'ORIGINAL_TAR_DIGEST'
   assert z.read('evidence.tar.gz.sha256').decode().split()==[pin['tarSHA256'],'evidence.tar.gz']
   with z.open('evidence.tar.gz')as stream,tarfile.open(fileobj=stream,mode='r|gz')as t:
    for m in t:
     parts=PurePosixPath(m.name).parts
     assert not m.issym()and not m.islnk()and parts and parts[0]=='evidence'and '..'not in parts and not PurePosixPath(m.name).is_absolute(),'UNSAFE_ORIGINAL_MEMBER'
     if m.isdir():continue
     assert m.isfile()and m.name not in self.files,'DUPLICATE_OR_SPECIAL_ORIGINAL_MEMBER'
     h=hashlib.sha256();size=0;keep=m.name.endswith(('.json','.sha256'));chunks=[]
     with t.extractfile(m)as f:
      for b in iter(lambda:f.read(1024**2),b''):
       h.update(b);size+=len(b)
       if keep:assert size<=128*1024**2,'OVERSIZED_JSON_RECEIPT';chunks.append(b)
     assert size==m.size;self.files[m.name]={'bytes':size,'sha256':h.hexdigest()}
     if keep:
      raw=b''.join(chunks)
      if m.name.endswith('.json'):self.json[m.name]=json.loads(raw)
      else:self.text[m.name]=raw.decode()
  manifest=self.j('MANIFEST.json');wanted={'evidence/'+e['path']:e for e in manifest['files']}
  assert len(wanted)==len(manifest['files'])==self.receipt['members']==pin['members'],'ORIGINAL_MANIFEST_COUNT'
  assert set(self.files)==set(wanted)|{'evidence/MANIFEST.json','evidence/SEAL.sha256'},'ORIGINAL_INVENTORY'
  assert self.files['evidence/MANIFEST.json']['sha256']==self.receipt['manifestSHA256']==pin['manifestSHA256'],'ORIGINAL_MANIFEST_PIN'
  assert self.text['evidence/SEAL.sha256'].split()==[pin['manifestSHA256'],'MANIFEST.json']
  for n,e in wanted.items():assert self.files[n]=={'bytes':e['bytes'],'sha256':e['sha256']},('ORIGINAL_MEMBER_BYTES',n)
 def j(self,n):return self.json['evidence/'+n]
 def has(self,n):return 'evidence/'+n in self.files

@contextmanager
def native_receipts(archive):
 # A read-only JSON view lets the unchanged native verifiers inspect the original
 # archive without hydrating files, changing their assertions, or rerunning tests.
 import r2_runtime as R
 root=Path('/__pqm_v332_original_evidence_view__').resolve();original=R.load
 def reader(path):
  p=Path(path).resolve()
  if p.is_relative_to(root):return archive.j(p.relative_to(root).as_posix())
  return original(path)
 R.load=reader
 try:yield root
 finally:R.load=original

def verify_components(e,source,cfg):
 import v332_execution as V
 from validation.v330_gate_accounting_v3 import actual
 pin=cfg['priorEvidence'];owner={'run':str(pin['run']),'attempt':'1','ciSHA':pin['ciSHA'],'ciTree':pin['ciTree'],'image':cfg['image']['image'],'source':cfg['frozenSource']}
 proof=cfg['frozenSource']|{'files':1495,'identitySHA256':cfg['sourceIdentitySHA256']}
 assert e.j('original-run-root/OWNER.json')==e.receipt['owner']==e.j('MANIFEST.json')['owner']==owner,'ORIGINAL_OWNER'
 assert e.j('SOURCE-PRE.json')==e.j('host/CLEANUP.json')['source']==proof,'ORIGINAL_SOURCE'
 clean=e.j('host/CLEANUP.json');assert clean['status']=='PASS'and not clean['errors']and clean['primaryStatusesUnchanged']is True,'ORIGINAL_CLEANUP'
 image=e.j('host/IMAGE.json');assert image['status']=='PASS'and image['owner']==owner and image['runtime']==cfg['image']and image['inspect']['Id']==cfg['image']['configDigest'],'ORIGINAL_RUNTIME_IMAGE'
 assert e.j('host/ALWAYS.json')['status']=='FAIL'and e.j('PREUPLOAD-VERDICT.json')['status']=='FAIL'and e.j('containers/resource-flow/gate/GATE-RESULT.json')['status']=='FAIL','ORIGINAL_FAILURES_MUST_REMAIN'
 phases=load(HERE/'phase-ids.json');out=[]
 with native_receipts(e)as virtual:
  for component in pin['components']:
   phase=component['phase'];p='containers/'+phase+'/gate/';plan=e.j(p+'PLAN.json');gate=e.j(p+'GATE-RESULT.json');binding=e.j(p+'BINDING.json')
   expected=[('r2-'+mode+'-'+group,ids)for mode in('production','sandbox')for group,ids in cfg['methodIDs'].items()]if phase=='methods'else[('r2-'+phase,phases[phase])]
   assert plan['phase']==phase and plan.get('strictLinux')is True and [(r['name'],r['expected'])for r in plan['jobs']]==expected,'HISTORICAL_EXACT_PLAN'
   assert gate['status']=='PASS'and gate['sourceUnchanged']is True and len(gate['jobs'])==len(expected),'HISTORICAL_GATE_INCOMPLETE'
   counts=0
   for job,wanted in zip(gate['jobs'],plan['jobs']):
    assert job['status']=='PASS'and all(job[k]==wanted[k]for k in('name','kind','expected','relativeResult')),'HISTORICAL_PARENT_CHILD_ROUTING'
    integer0(job['exitCode']);relative=PurePosixPath(wanted['relativeResult']);assert not relative.is_absolute()and '..'not in relative.parts,'HISTORICAL_RESULT_PATH'
    report=actual(e.j(p+str(relative)),wanted['expected'],job['exitCode']);assert report['allowedHistoricalSkips']==0;counts+=report['actualCases']
    assert e.has(p+job['name']+'.log'),'HISTORICAL_JOB_LOG_MISSING'
   assert counts==component['actualCount'],'HISTORICAL_COMPONENT_COUNT'
   assert binding=={'phase':phase,'source':proof,'executionSHA256':pin['executionManifestSHA256'],'owner':owner},'HISTORICAL_BINDING'
   assert e.j(p+'SOURCE-PRE.json')==e.j(p+'SOURCE-POST.json')==proof,'HISTORICAL_SOURCE_PRE_POST'
   artifacts=e.j(p+'ARTIFACTS.json');assert artifacts['complete']is True
   files={n[len('evidence/'+p):]:v for n,v in e.files.items()if n.startswith('evidence/'+p)and not n.endswith('ARTIFACTS.json')and not n.endswith('.writing')}
   assert len(artifacts['files'])==len(files)and {r['path']for r in artifacts['files']}==set(files),'HISTORICAL_REQUIRED_ARTIFACTS'
   for row in artifacts['files']:assert files[row['path']]=={'bytes':row['bytes'],'sha256':row['sha256']},'HISTORICAL_ARTIFACT_BYTES'
   for r in component['requiredReceipts']:assert e.files[r['path']]=={'bytes':r['bytes'],'sha256':r['sha256']},'HISTORICAL_RECEIPT_PIN'
   if phase!='interruption':
    V.verify_native(virtual/('containers/'+phase+'/gate'),phase,source)
    if phase in('methods','akvatinta','path-guards','startup'):
     for child in e.j(p+'NATIVE-INDEX.json'):
      context='jobs/akvatinta-'+child['name']if phase=='akvatinta'else child['path']
      V.verify_child_context(virtual/p/context,phase,owner)
   else:
    for mode in('production','sandbox'):
     for kind in('refresh','reconciliation','reader'):
      n=p+mode+'-'+kind+'/';ready=e.j(n+'READY.json');killed=e.j(n+'KILLED.json');read=e.j(n+'READBACK.json')
      assert ready['ownerContext']['owner']==read['ownerContext']['owner']==owner and ready['ownerContext']['role']=='worker'and read['ownerContext']['role']=='readback','INTERRUPTION_OWNER_ROLE'
      assert type(killed['exitCode'])is int and killed['exitCode']==-9 and killed['pid']==ready['pid']and killed['readySHA256']==e.files['evidence/'+n+'READY.json']['sha256']
      assert read['status']=='PASS'and read['killedPID']==ready['pid']and type(read['freshPID'])is int and read['freshPID']!=ready['pid']
      assert all(read[k]is True for k in('previousLastSuccessPreserved','noticeRevisionsPreserved','readerNoReplay','foreignOwnerRejected','committedBusinessPreserved'));integer0(e.j(n+'readback/PROCESS.json')['exitCode'])
   for name,data in e.json.items():
    if name.startswith('evidence/'+p)and name.endswith(('/PROCESS.json','/process.json'))and 'exitCode'in data:integer0(data['exitCode'])
   c='containers/'+phase+'/';external=e.j(c+'EXTERNAL-RESULT.json');parent=e.j('PHASE-'+phase+'.json')
   assert parent=={'status':'PASS','owner':owner,'external':external}and external['status']==external['executionStatus']==external['collectionStatus']=='PASS','ORIGINAL_EXTERNAL_RECEIPT'
   before=e.j(c+'container-inspect-always.json')[0];after=e.j(c+'container-inspect-always-after-logs.json')[0];logs=e.j(c+'container-always-retrieval.json')
   from validation.v330_ci_driver_v4 import identity
   assert identity(before)==identity(after)==external['containerIdentity']and after['Id']==external['containerId']and after['Name'].lstrip('/')==external['container'],'ORIGINAL_CONTAINER_IDENTITY'
   for info in(before,after):
    integer0(info['State']['ExitCode']);assert info['State']['OOMKilled']is False and info['State']['Running']is False and info['Config']['User']=='10001:10001'and info['Config']['Image']==cfg['image']['image']and info['HostConfig']['ReadonlyRootfs']is True
   integer0(external['waitExitCode']);integer0(external['containerExitCode']);integer0(logs['exitCode'])
   assert logs['status']=='PASS'and e.files['evidence/'+c+logs['logFile']]=={'bytes':logs['bytes'],'sha256':logs['sha256']},'ORIGINAL_LOG_EVIDENCE'
   cg=e.j(c+'CGROUP-COMPLETION.json');assert cg['containerId']==after['Id']and int(cg['raw']['memory.peak'])>0
   assert int(cg['raw']['memory.swap.current'])==0 and all(int(s.split()[1])==0 for s in cg['raw']['memory.events'].splitlines()if s.split()[0]in('oom','oom_kill'))
   out.append({'phase':phase,'actualOutcomes':counts,'provenance':'IMPORTED_HISTORICAL_COMPONENT','originalRun':pin['run'],'originalOwner':owner})
 assert len(out)==8 and sum(x['actualOutcomes']for x in out)==748,'HISTORICAL_TOTAL_748'
 return out

def module_origin(name,module,source,expected):
 if name=='validation'and getattr(module,'__file__',None)is None:
  paths=list(getattr(module,'__path__',[]));assert paths and all(Path(p)==source/'validation'for p in paths),'FOREIGN_VALIDATION_NAMESPACE'
  return None
 path=Path(getattr(module,'__file__',''))
 assert path.is_absolute()and path==path.resolve(strict=True)and path.is_relative_to(source),'FOREIGN_VALIDATION_MODULE'
 relative=path.relative_to(source).as_posix();assert relative in expected,'UNREGISTERED_VALIDATION_MODULE'
 assert Path(module.__spec__.origin)==path and file_digest(path)==expected[relative]['sha256'],'VALIDATION_ORIGIN_HASH'
 return {'module':name,'canonicalPath':str(path),'sourceRelativePath':relative,'sha256':expected[relative]['sha256']}

@contextmanager
def source_imports(source,expected):
 # Same guarded import contract for library and CLI calls. Isolate namespace
 # caches and restore them exactly; never depend on cwd/installed validation.
 import importlib.util,importlib.machinery,sys,types
 directory=source/'validation';assert directory==directory.resolve(strict=True)and not directory.is_symlink()and not getattr(directory,'is_junction',lambda:False)(),'VALIDATION_PACKAGE_PATH'
 before_path=list(sys.path);cached={n:m for n,m in sys.modules.items()if n=='validation'or n.startswith('validation.')}
 for name,module in cached.items():module_origin(name,module,source,expected)
 proof={'packagePath':str(source/'validation'),'modules':[]}
 try:
  for name in cached:sys.modules.pop(name,None)
  sys.path[:0]=[str(source),str(source/'validation')]
  package=types.ModuleType('validation');package.__path__=[str(source/'validation')]
  package.__package__='validation';package.__spec__=importlib.machinery.ModuleSpec('validation',loader=None,is_package=True);package.__spec__.submodule_search_locations=list(package.__path__)
  sys.modules['validation']=package
  for short in('v330_gate_accounting_v3','v330_gate_artifacts_v3','v330_ci_driver_v4'):
   name='validation.'+short;path=source/'validation'/(short+'.py');relative=path.relative_to(source).as_posix()
   assert path==path.resolve(strict=True)and not path.is_symlink()and relative in expected and file_digest(path)==expected[relative]['sha256'],'UNREGISTERED_IMPORT_INPUT'
   spec=importlib.util.spec_from_file_location(name,path);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;spec.loader.exec_module(module)
   module_origin(name,module,source,expected);setattr(package,short,module)
  yield proof
  proof['modules']=[module_origin(n,m,source,expected)for n,m in sorted(sys.modules.items())if n.startswith('validation.')]
 finally:
  for name in list(sys.modules):
   if name=='validation'or name.startswith('validation.'):sys.modules.pop(name,None)
  sys.modules.update(cached);sys.path[:]=before_path

def verify(path,source,metadata,run):
 cfg=load(HERE/'contract.json');applicability(cfg);metadata_contract(cfg,metadata,run)
 raw_source=Path(source);source=raw_source.resolve(strict=True);assert raw_source.is_absolute()and '..'not in raw_source.parts and raw_source==source and not raw_source.is_symlink()and not getattr(raw_source,'is_junction',lambda:False)(),'UNION_CANONICAL_SOURCE_ROOT'
 ident=load(HERE/'source-identity.json');expected={r['path']:r for r in ident['productEntries']+ident['validationEntries']}
 assert len(expected)==1495 and file_digest(HERE/'source-identity.json')==cfg['sourceIdentitySHA256']
 assert {p.relative_to(source).as_posix()for p in source.rglob('*')if p.is_file()}==set(expected),'UNION_SOURCE_INVENTORY'
 for name,row in expected.items():assert not(source/name).is_symlink()and file_digest(source/name)==row['sha256'],'UNION_SOURCE_CHANGED'
 evidence=Archive(path,cfg['priorEvidence'])
 with source_imports(source,expected)as imports:components=verify_components(evidence,source,cfg)
 pin=cfg['priorEvidence']
 return {'status':'PASS_APPLICABLE_HISTORICAL_COMPONENTS_ONLY','run':pin['run'],'attempt':1,'ciSHA':pin['ciSHA'],'ciTree':pin['ciTree'],'artifact':pin['artifact'],'zipSHA256':pin['zipSHA256'],'executionTree':pin['executionTree'],'executionManifestSHA256':pin['executionManifestSHA256'],'source':cfg['frozenSource'],'runtime':cfg['image'],'components':components,'actualOutcomes':748,'verifiedMembers':len(evidence.files)-2,'originalCI':'FAILURE_UNCHANGED','originalResourceFlow':'FAIL_UNCHANGED','originalCollectorExportFinal':'FAIL_UNCHANGED','currentPhaseReceiptsCreated':False,'diagnosticRun51173303789Imported':False,'linuxAcceptanceGranted':False,'validationImportProvenance':imports}

if __name__=='__main__':
 import argparse,sys
 p=argparse.ArgumentParser(description='Read-only verification of historical component applicability; never full Linux GO.')
 for name in('zip','source','metadata','run'):p.add_argument('--'+name,required=True)
 a=p.parse_args();sys.dont_write_bytecode=True;sys.path[:0]=[str(HERE),str(HERE/'adapters')]
 print(json.dumps(verify(a.zip,a.source,load(a.metadata),load(a.run)),ensure_ascii=False))
