"""Read-only applicability verifier for the immutable FAILED primary run.

Only named completed phases are reused. No old owner is relabeled as current.
"""
from pathlib import Path
from collections import Counter
import ast,hashlib,importlib.util,json,tarfile,zipfile
HERE=Path(__file__).resolve().parent
def digest(b):return hashlib.sha256(b).hexdigest()
def integer0(value):assert type(value)is int and value==0,'NATIVE_EXIT_NOT_INTEGER_ZERO'
def verify(path,source,metadata,run):
 cfg=json.loads((HERE/'contract.json').read_bytes());pin=cfg['priorEvidence'];path=Path(path)
 nodes={n.name:n for n in ast.parse((HERE/'r2_runtime.py').read_text(encoding='utf8')).body if isinstance(n,ast.FunctionDef)}
 for name,expected in cfg['applicabilityPins']['runtimeFunctions'].items():assert digest(ast.dump(nodes[name],include_attributes=False).encode())==expected,'COMPLETED_RUNTIME_CONTRACT_CHANGED:'+name
 for name,expected in cfg['applicabilityPins']['unchangedFiles'].items():assert digest((HERE/name).read_bytes())==expected,'COMPLETED_EXECUTION_INPUT_CHANGED:'+name
 assert not path.is_symlink()and digest(path.read_bytes())==pin['zipSHA256'],'PRIOR_ZIP_IDENTITY'
 assert run['id']==pin['run']and run['run_attempt']==1 and run['head_sha']==pin['ciSHA']and run['conclusion']=='failure'and run['status']=='completed','PRIMARY_FAILURE_IDENTITY'
 assert run['workflow_id']==363427182 and run['event']=='workflow_dispatch'and run['head_branch']=='codex/v331-r2-addressed-linux-20261221','PRIMARY_WORKFLOW_BINDING'
 assert metadata['id']==pin['artifact']and metadata['workflow_run']['id']==pin['run']and metadata['workflow_run']['head_sha']==pin['ciSHA']and metadata['digest']=='sha256:'+pin['zipSHA256']and metadata['expired']is False,'PRIOR_ARTIFACT_BINDING'
 files={};data={};text={}
 with zipfile.ZipFile(path)as z:
  assert len(z.namelist())==3 and set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256','export-receipt.json'},'PRIOR_ZIP_MEMBERS'
  receipt=json.loads(z.read('export-receipt.json'));assert receipt['status']=='FAIL','PRIMARY_EXPORT_MUST_REMAIN_FAIL'
  tarbytes=z.read('evidence.tar.gz');assert digest(tarbytes)==pin['tarSHA256']==receipt['archiveSHA256']
  assert z.read('evidence.tar.gz.sha256').decode().split()==[pin['tarSHA256'],'evidence.tar.gz']
  import io
  with tarfile.open(fileobj=io.BytesIO(tarbytes),mode='r:gz')as t:
   for m in t:
    assert not m.issym()and not m.islnk()and '..'not in Path(m.name).parts
    if not m.isfile():continue
    assert m.name.startswith('evidence/')and m.name not in files
    raw=t.extractfile(m).read();files[m.name]={'bytes':len(raw),'sha256':digest(raw)}
    if m.name.endswith('.json'):data[m.name]=json.loads(raw)
    elif m.name.endswith('.sha256'):text[m.name]=raw.decode()
 def j(n):return data['evidence/'+n]
 manifest=j('MANIFEST.json');assert files['evidence/MANIFEST.json']['sha256']==pin['manifestSHA256']==receipt['manifestSHA256']
 assert text['evidence/SEAL.sha256'].split()==[pin['manifestSHA256'],'MANIFEST.json']
 assert len(manifest['files'])==receipt['members']==625 and len({x['path']for x in manifest['files']})==625
 assert set(files)=={'evidence/'+x['path']for x in manifest['files']}|{'evidence/MANIFEST.json','evidence/SEAL.sha256'}
 for x in manifest['files']:assert files['evidence/'+x['path']]=={'bytes':x['bytes'],'sha256':x['sha256']},'PRIOR_MEMBER_HASH'
 owner={'run':str(pin['run']),'attempt':'1','ciSHA':pin['ciSHA'],'ciTree':pin['ciTree'],'image':cfg['image']['image'],'source':cfg['frozenSource']}
 assert j('original-run-root/OWNER.json')==receipt['owner']==manifest['owner']==owner
 sourceproof=cfg['frozenSource']|{'files':1485,'identitySHA256':cfg['sourceIdentitySHA256']}
 assert j('SOURCE-PRE.json')==j('host/CLEANUP.json')['source']==sourceproof
 ident=json.loads((HERE/'source-identity.json').read_bytes());allbindings={x['path']:x['sha256']for x in ident['productEntries']+ident['validationEntries']};bindings={n:h for n,h in allbindings.items()if Path(n).suffix in('.py','.js','.json','.html','.css')}
 account=Path(source)/'validation/v330_gate_accounting_v3.py'
 assert digest(account.read_bytes())==bindings['validation/v330_gate_accounting_v3.py']
 spec=importlib.util.spec_from_file_location('prior_actual_accounting',account);a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
 plans={};method_ids=[];checked=[]
 for mode in('production','sandbox'):
  for group,ids in cfg['methodIDs'].items():
   if mode=='sandbox'and group=='classification':continue
   n=mode+'-'+group;plans['r2-'+n]=ids;p='containers/methods/gate/'
   report=j(p+n+'.json');native=p+'native/'+n+'/'
   process=j(native+'process.json');integer0(process['exitCode']);assert process['status']=='PASS'and process['sourceBinding']==bindings
   assert j(native+'results.json')==report
   assert j(native+'OWNER.json')['synthetic']is True and j(native+'OWNER.json')['runtimeRemoved']is True
   a.actual(report,ids,process['exitCode']);method_ids+=report['expectedIds']
  ids=['test_v330_reader_current.ReaderCurrent.'+n for n in('test_active_manager_dependents_share_supplier_savepoint','test_notice_marker_rolls_back_with_supplier')]
  plans['r2-reader-exact-'+mode]=ids;r=j('containers/methods/gate/reader-exact-'+mode+'.json');a.actual(r,ids,0);method_ids+=r['expectedIds']
 assert len(method_ids)==301 and len(set(method_ids))==151
 controls=j('containers/methods/gate/negative-controls.json')['actualResultControls'];assert len(controls)==10 and all(x['rejected']is True for x in controls)
 browser_ids=[]
 for mode in('production','sandbox'):
  for prefix,ids in((mode,cfg['browserIDs'][mode]),('positive-'+mode,cfg['positiveBrowserIDs'])):
   r=j('containers/browser/gate/native/'+prefix+'/results.json');integer0(r['backendExit']);assert r['status']=='PASS'and not r['scriptErrors']
   assert Counter(x['id']for x in r['checks'])==Counter(ids)and all(x['status']=='PASS'for x in r['checks'])
   assert r['sourceBinding']and all(allbindings[n]==h for n,h in r['sourceBinding'].items())
   integer0(j('containers/browser/gate/launch/'+prefix+'/PROCESS.json')['exitCode']);browser_ids += [prefix+':'+x for x in ids]
  assert j('containers/browser/gate/native/'+mode+'/backend/OWNER.json')['runtimeRemoved']is True
  for phase in('historical','upgrade','idempotence'):
   n='containers/upgrade/gate/native/upgrade-'+mode+'-'+phase+'-linux/'
   r=j(n+'results.json');integer0(j(n+'PROCESS.json')['exitCode']);assert r['status']=='PASS'and not r['manualV33SchemaCalls']and r['after']['integrity']==[['ok']]and not r['after']['foreignKeys']
   if r['before']:
    for table,rows in r['before']['rows'].items():assert len(rows)==len(r['after']['rows'][table])and all(all(b[k]==v for k,v in old.items())for old,b in zip(rows,r['after']['rows'][table]))
   if phase=='idempotence':assert r['before']==r['after']
  r=j('containers/rollback/gate/'+mode+'.json');assert r['status']=='PASS'and all(r[k]is True for k in('onlyDerivedIndexRemoved','rowsPreserved','stockR2RecreatedExactSchema'))
  assert (r['beforeError']is not None)==(mode=='production')
 for phase in('compatibility','upgrade','methods','browser','rollback'):
  p='containers/'+phase+'/gate/';plan=j(p+'PLAN.json');gate=j(p+'GATE-RESULT.json');binding=j(p+'BINDING.json')
  if phase=='methods':want=plans
  elif phase=='browser':want={'r2-browser':browser_ids}
  else:
   ids={'compatibility':['r2-runtime-compatibility'],'upgrade':[m+'-'+n for m in('production','sandbox')for n in('historical','upgrade','idempotence')],'rollback':[m+'-derived-index-compatibility'for m in('production','sandbox')]}[phase];want={'r2-'+phase:ids}
  assert {x['name']:x['expected']for x in plan['jobs']}==want and len(plan['jobs'])==len(want)
  assert {x['name']:x['expected']for x in gate['jobs']}==want and gate['status']=='PASS'and gate['sourceUnchanged']is True
  for job in gate['jobs']:integer0(job['exitCode']);a.actual(j(p+job['relativeResult']),want[job['name']],job['exitCode'])
  assert binding=={'phase':phase,'source':sourceproof,'executionSHA256':pin['executionManifestSHA256'],'owner':owner}
  assert j(p+'SOURCE-PRE.json')==j(p+'SOURCE-POST.json')==sourceproof
  external=j('containers/'+phase+'/EXTERNAL-RESULT.json');assert j('PHASE-'+phase+'.json')['external']==external
  info=j('containers/'+phase+'/container-inspect-always-after-logs.json')[0]
  assert external['status']=='PASS'and external['containerId']==info['Id']and info['Config']['Image']==cfg['image']['image']and info['Config']['User']=='10001:10001'and info['HostConfig']['ReadonlyRootfs']is True
  integer0(info['State']['ExitCode']);assert info['State']['OOMKilled']is False
  checked.append(phase)
 for case,code,oom in(('success',0,False),('fail',7,False),('kill',137,False),('oom',137,True)):
  p='containers/selfcheck-'+case+'/';s=j(p+'container-inspect-always-after-logs.json')[0]['State'];r=j(p+'EXTERNAL-RESULT.json')
  assert type(s['ExitCode'])is int and s['ExitCode']==code and s['OOMKilled']is oom and r['executionStatus']==r['collectionStatus']==r['retentionStatus']=='PASS'
  assert all('evidence/'+p+'probe/'+n in files for n in('PROBE-MANIFEST.json','READY.json','outcomes.json','resources.json','screenshot.png'))
 image=j('host/IMAGE.json');assert image['status']=='PASS'and image['owner']==owner and image['runtime']==cfg['image']and image['inspect']['Id']==cfg['image']['configDigest']
 return {'status':'PASS_APPLICABLE_COMPLETED_PRIOR_SCOPE','run':pin['run'],'attempt':1,'ciSHA':pin['ciSHA'],'ciTree':pin['ciTree'],'originalCI':'FAILURE','originalFinal':'FAIL','artifact':pin['artifact'],'zipSHA256':pin['zipSHA256'],'manifestSHA256':pin['manifestSHA256'],'verifiedMembers':625,'source':cfg['frozenSource'],'image':cfg['image'],'completedPhases':checked,'methodInstances':301,'uniqueMethodIDs':151,'controlsRejected':10,'browserChecks':88,'positiveBrowserChecks':18,'upgradeCases':6,'rollbackModes':2,'oldRetentionCases':4,'oldOwner':owner,'notReused':['interruption','resource-flow','resource-category','resource-browser','postidentity','collector','preupload','actual-final']}
