"""Closed C2 donor assessment. Original failed report never becomes whole PASS."""
from pathlib import Path,PurePosixPath
from contextlib import contextmanager
import ast,hashlib,json,os,shutil,tempfile
import c1_prior as C
import c1_remote as M
H=Path(__file__).resolve().parent
def policy():
 d=C.load(H/'c2-policy.json');assert d['version']=='OWNER_APPROVED_H2_C2_V1'
 return d
def owner():
 p=policy();o=p['origin'];return {'run':str(o['run']),'attempt':'1','ciSHA':o['commit'],'ciTree':o['tree'],'image':p['image']['image'],'source':p['source']}
def metadata(meta,run):
 p=policy();o=p['origin']
 assert type(meta['id'])is int and meta['id']==o['artifact']and meta['expired']is False and meta['digest']=='sha256:'+o['zipSHA256'],'C2_EXACT_PROVIDER_ARTIFACT'
 assert type(run['id'])is int and run['id']==o['run']and type(run['run_attempt'])is int and run['run_attempt']==1,'C2_EXACT_RUN_ATTEMPT'
 assert run['status']=='completed'and run['conclusion']=='failure'and run['head_sha']==o['commit']and run['head_commit']['tree_id']==o['tree']and run['head_branch']==o['branch']and run['event']=='push','C2_ORIGINAL_FAILED_RUN_PINS'
 assert meta['workflow_run']['id']==run['id']and meta['workflow_run']['head_sha']==o['commit'],'C2_ARTIFACT_RUN_BINDING'
def closure():
 p=policy();cfg=C.load(H/'contract.json')
 assert {k:cfg[k]for k in p['producerConfig']}==p['producerConfig'],'C2_PRODUCER_CONFIG_CHANGED'
 for n,digest in p['producerFiles'].items():assert C.sha(H/n)==digest,('C2_PRODUCER_FILE_CHANGED',n)
 for n,functions in p['producerFunctions'].items():
  nodes={x.name:x for x in ast.parse((H/n).read_bytes()).body if isinstance(x,ast.FunctionDef)}
  for symbol,digest in functions.items():assert hashlib.sha256(ast.dump(nodes[symbol],include_attributes=False).encode()).hexdigest()==digest,('C2_PRODUCER_SYMBOL_CHANGED',n,symbol)
 return {'status':'PASS_EXACT_REUSED_PRODUCER_CLOSURE','files':len(p['producerFiles']),'functions':sum(map(len,p['producerFunctions'].values()))}

@contextmanager
def receipt_view(e,parent,prefix):
 """Only immutable JSON/ledger inputs used by unchanged resource validators."""
 parent=Path(parent).resolve(strict=True);assert parent.is_dir()and not parent.is_symlink(),'C2_VIEW_PARENT'
 root=Path(tempfile.mkdtemp(prefix='c2-receipt-view-',dir=parent)).resolve()
 assert prefix in('containers/resource-flow/gate/','containers/resource-browser/gate/'),'C2_VIEW_CLOSED_PREFIX'
 selected={n:b for n,b in e.raw.items()if n.startswith('evidence/'+prefix)}
 assert selected,'C2_FLOW_VIEW_MISSING'
 try:
  for n,b in selected.items():
   relative=PurePosixPath(n).relative_to('evidence');assert '..'not in relative.parts
   path=root.joinpath(*relative.parts);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
   assert hashlib.sha256(b).hexdigest()==e.files[n]['sha256']and len(b)==e.files[n]['bytes'],'C2_VIEW_INPUT_BYTES'
   with path.open('xb')as f:f.write(b)
   path.chmod(0o444)
  yield root/Path(prefix)
 finally:
  assert root.parent==parent and root.name.startswith('c2-receipt-view-')and not root.is_symlink(),'C2_OWN_VIEW_CLEANUP'
  for path in root.rglob('*'):
   assert not path.is_symlink()and path.resolve().is_relative_to(root),'C2_VIEW_ALIAS'
   if path.is_file():path.chmod(0o600)
  shutil.rmtree(root)

def flow_view(e,parent):return receipt_view(e,parent,'containers/resource-flow/gate/')

def current495(e,prior):
 from c1_completion import aggregate,key_rows,T1_ID
 from c1_runtime import verify as verify_t1,verify_home
 from validation.v330_gate_accounting_v3 import actual
 import v332_execution as V
 p=policy();old=owner();execution=p['origin']['executionManifestSHA256']
 admission=e.j('C1-PRIOR.json');assert admission['proof']==prior and admission['currentOwner']==old and admission['executionSHA256']==execution and admission['policySHA256']==C.sha(H/'c1-policy.json'),'C2_ORIGINAL_C1_ADMISSION'
 assert admission['freshFullProviderReadback']['performed']is True and admission['freshFullProviderReadback']['downloadedFullArchive']is True,'C2_ORIGINAL_C1_PROVIDER_PROOF'
 fresh=[];typed=None;ids=C.load(H/'phase-ids.json');hashes={r['path']:r['sha256']for r in C.load(H/'source-identity.json')['productEntries']+C.load(H/'source-identity.json')['validationEntries']}
 with M.view(e)as(root,text):
  for phase in('browser','browser-extra','browser-parent'):
   M.external(e,phase,old,execution);folder=root/'containers'/phase;verify_home(folder,old,read_text=text)
   gate='containers/'+phase+'/gate/';wanted=[T1_ID]if phase=='browser'else ids[phase]
   result=e.j(gate+'phase-outcomes.json');actual(result,wanted,0)
   plan=e.j(gate+'PLAN.json');parent=e.j(gate+'GATE-RESULT.json')
   assert plan['strictLinux']is True and plan['phase']==phase and [(j['name'],j['expected'],j['relativeResult'])for j in plan['jobs']]==[('r2-'+phase,wanted,'phase-outcomes.json')],'C2_ORIGINAL_EXACT_CURRENT_PLAN'
   assert parent['status']=='PASS'and parent['sourceUnchanged']is True and len(parent['jobs'])==1,'C2_ORIGINAL_CURRENT_PARENT'
   j=parent['jobs'][0];C.integer0(j['exitCode']);assert j['status']=='PASS'and all(j[k]==plan['jobs'][0][k]for k in('name','kind','expected','relativeResult')),'C2_ORIGINAL_CURRENT_CHILD'
   if phase=='browser':typed=verify_t1(folder/'gate',old)
   else:
    rows=e.j(gate+'NATIVE-INDEX.json');assert [r['name']for r in rows]==V.spec()['nativeNames'][phase]
    for row in rows:
     assert row['path']=='native/'+row['name'];report=e.j(gate+row['path']+'/results.json');assert report['sourceBinding']==hashes
     V.checks(report,V.spec()[row['kind']][row['mode']])
    if phase=='browser-parent':
     ui=result['currentUIApplicability'];assert ui['type']=='V332_EXACT_CURRENT_UI_REQUIREMENTS_V2'and ui['source']==old['source']and ui['unchangedOriginalPASS']==86 and ui['currentRequirementPASS']==14 and ui['normativeParentSlots']==100 and ui['retiredOriginalPASS']is False
   fresh.extend(dict(r,status='PASS',origin='FRESH_ACTUAL_PASS',owner=old,receipt=gate+'phase-outcomes.json',receiptSHA256=e.files['evidence/'+gate+'phase-outcomes.json']['sha256'])for r in key_rows(wanted))
 return aggregate(prior,fresh,current_owner=old),typed

def listener(e):
 base='containers/resource-flow/';listen=e.j(base+'LISTEN.json');server=e.j(base+'gate/job/resource-flow/SERVER-PROFILE.json');external=e.j(base+'EXTERNAL-RESULT.json')
 assert type(listen['exitCode'])is int and listen['exitCode']==0 and listen['profile']==server and listen['containerId']==external['containerId'],'C2_PRIOR_E01_IDENTITY'
 assert server['requestQueueSize']==128 and server['uid']==10001 and server['constructorOnly']is True and server['class'].endswith('.ExclusiveThreadingHTTPServer'),'C2_PRIOR_E01_PROFILE'
 assert any(':'+str(server['socket'][1])in row and row.split()[2]=='128'for row in listen['stdout'].splitlines()[1:]),'C2_PRIOR_E01_KERNEL_BACKLOG'
 return {'status':'PASS_PRIOR_ACTUAL_E01','owner':owner(),'containerId':external['containerId'],'receiptSHA256':e.files['evidence/'+base+'LISTEN.json']['sha256']}

def assess(e,prior,stage_parent,source):
 p=policy();old=owner();execution=p['origin']['executionManifestSHA256'];pins=closure()
 assert e.receipt['owner']==e.j('MANIFEST.json')['owner']==e.j('original-run-root/OWNER.json')==old,'C2_EXACT_ORIGINAL_OWNER'
 assert e.receipt['status']=='FAIL'and e.j('PREUPLOAD-VERDICT.json')['status']=='FAIL','C2_ORIGINAL_FAILURE_PRESERVED'
 expected=old['source']|{'files':1496,'identitySHA256':p['sourceIdentitySHA256']}
 assert e.j('SOURCE-PRE.json')==expected and e.j('host/CLEANUP.json')=={'status':'PASS','errors':[],'primaryStatusesUnchanged':True,'source':expected},'C2_ORIGINAL_SOURCE_CLEANUP'
 image=e.j('host/IMAGE.json');assert image['status']=='PASS'and image['owner']==old and image['runtime']==p['image'],'C2_ORIGINAL_IMAGE'
 union,t1=current495(e,prior);M.external(e,'resource-flow',old,execution)
 from rc1_gate import verify_resource
 from rc1_binding import superseded
 with flow_view(e,stage_parent)as flow:
  resource=verify_resource(flow,old);mapping=superseded(flow,Path(source))
 assert resource==e.j('containers/resource-flow/gate/scenario.json')['currentRC1'],'C2_RECOMPUTED_RESOURCE_PROOF'
 assert e.j('containers/resource-flow/gate/scenario.json')['status']=='PASS','C2_RESOURCE_SCENARIO'
 writer=e.j('containers/resource-flow/gate/writer-results.json');E01=listener(e)
 return {'type':'C2_EXACT_ACCEPTED_SCOPE_V1','status':'PASS_ELIGIBLE_ACCEPTED_SCOPES_ONLY','originalOwner':old,
  'originArtifact':p['origin']['artifact'],'originZIP_SHA256':p['origin']['zipSHA256'],'source':old['source'],
  'current495':union,'T1':t1,'resourceFlow':resource,'writerOutcomes':writer,'superseded':mapping,'E01':E01,'closure':pins,
  'originalWholeCI':'FAILURE_PRESERVED','originalCollectorExportFinal':'FAIL_PRESERVED',
  'originalResourceCategory':'FAIL_PRESERVED','freshResourceBrowserPostidentity':'NOT_RUN',
  'closedHistorical':prior['closedHistorical'],'newCurrentExecutionsFabricated':False}
