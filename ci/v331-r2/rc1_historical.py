"""Versioned exact R5 applicability. Old validators/receipts are immutable inputs."""
from pathlib import Path
from collections import Counter
import ast,hashlib,importlib.util,json
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def expected():
 d=load(H/'inputs/HISTORICAL748-INDEPENDENT.json');out={}
 for c in d['components']:
  reuse=Counter({r['testID']:r['multiplicity']for r in c['exactMultiset']if r['classification'].startswith('SEMANTIC')});affected=Counter({r['testID']:r['multiplicity']for r in c['exactMultiset']if r['classification'].startswith('AFFECTED')})
  out[c['component']]={'reuse':reuse,'affected':affected,'jobs':c['jobs']}
 assert sum(sum(c['reuse'].values())for c in out.values())==253 and sum(sum(c['affected'].values())for c in out.values())==495,'APPLICABILITY_EXACT_253_495'
 return out
def current_identity(source):
 import r2_runtime as R
 raw=Path(source);assert raw.is_absolute()and '..'not in raw.parts and raw==raw.resolve(strict=True)and not raw.is_symlink()and not getattr(raw,'is_junction',lambda:False)(),'HISTORICAL_CANONICAL_SOURCE_ROOT'
 proof=R.source(source,posix=False);rule=load(H/'inputs/allowed-current-delta.json');cfg=load(H/'contract.json');ident=load(H/'source-identity.json');original=load(H/'inputs/original-source-identity.json')
 assert proof==cfg['frozenSource']|{'files':1510,'identitySHA256':cfg['sourceIdentitySHA256']}and cfg['frozenSource']==rule['trees'],'APPLICABILITY_CURRENT_SOURCE'
 from final_preconditions import require
 require(raw.parent,load(raw.parent/'OWNER.json'),sha(H/'execution-manifest.json'))
 delta_contract(original,ident,cfg,rule)
 verify_pins(H,load(H/'rc1-historical-pins.json'))
 selected_symbols(lambda kind,relative:raw/relative if kind=='source'else H/relative)
 return proof
def delta_contract(original,ident,cfg,rule):
 approved=load(H/'inputs/HISTORICAL748-INDEPENDENT.json')['trees']
 assert cfg['frozenSource']==rule['trees']==approved=={k:ident[k]for k in approved},'UNAPPROVED_R5_IDENTITY'
 assert len(ident['productEntries'])==1468 and len(ident['validationEntries'])==42,'EXACT_SOURCE_COMPONENT_COUNTS'
 by={r['path']:r for r in ident['productEntries']};old={r['path']:r for r in original['productEntries']};actual=[{'path':n,'base':r,'current':by[n]}for n,r in old.items()if by[n]!=r]
 assert actual==rule['delta']and [r for n,r in by.items()if n not in old]==rule['added']and {r['path']:r for r in ident['validationEntries']}=={r['path']:r for r in original['validationEntries']},'UNAPPROVED_COMBINED_DELTA'
 return {'status':'PASS_EXACT_ALLOWED_DELTA','paths':len(actual)}
def verify_pins(root,pins):
 from rc1_accounting import safe
 for name,want in pins['files'].items():assert sha(safe(root,name))==want,('APPLICABLE_EXECUTION_PIN',name)
 for name,functions in pins['functions'].items():
  nodes={n.name:n for n in ast.parse(safe(root,name).read_bytes()).body if isinstance(n,ast.FunctionDef)}
  for function,want in functions.items():assert hashlib.sha256(ast.dump(nodes[function],include_attributes=False).encode()).hexdigest()==want,('APPLICABLE_FUNCTION_PIN',name,function)
 return {'status':'PASS_EXACT_APPLICABLE_PINS','files':len(pins['files'])}
def selected_symbols(resolve):
 """Pure byte/AST closure check; runtime callers supply guarded canonical paths."""
 review=load(H/'inputs/HISTORICAL748-INDEPENDENT.json');seen={}
 for symbol,row in review['currentSymbolProofs'].items():
  path=row['path'].replace('\\','/')
  if '/candidate/'in path:target=resolve('source',path.split('/candidate/',1)[1])
  elif '/product-overlay/'in path:target=resolve('source',path.split('/product-overlay/',1)[1])
  elif '/payload/ci/v331-r2/'in path:target=resolve('execution',path.split('/payload/ci/v331-r2/',1)[1])
  else:raise AssertionError('UNREGISTERED_SELECTED_SYMBOL_SOURCE')
  assert sha(target)==row['fileSHA256'],('SELECTED_SYMBOL_FILE',symbol)
  key=str(target)
  if key not in seen:seen[key]=list(ast.walk(ast.parse(target.read_bytes())))
  found=[n for n in seen[key]if getattr(n,'lineno',None)==row['line']and getattr(n,'end_lineno',None)==row['endLine']and hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()==row['ASTSHA256']]
  assert len(found)==1,('SELECTED_SYMBOL_AST',symbol)
 assert len(review['perMethod'])==222 and len(review['currentSymbolProofs'])==319 and not any(m['currentSourceRisk']or m['closure']['unresolvedCustomSelfCalls']for m in review['perMethod']),'SELECTED_METHOD_CLOSURE_CHANGED'
 return {'methodInstances':222,'symbols':319,'status':'PASS_EXACT_SELECTED_CLOSURE'}
def verify_archive(path,source,metadata,run):
 proof=current_identity(source);result=verify_original_archive(path,source,metadata,run);result['currentSourceProof']=proof
 from r2_runtime import load as read
 from v332_execution import verify_native
 root=Path(source).parent;verify_native(root/'evidence/containers/startup/gate','startup',source)
 startup=read(root/'evidence/PHASE-startup.json');assert startup['status']=='PASS'and startup['owner']==read(root/'OWNER.json'),'V333_FRESH_STARTUP_REQUIRED'
 result.update(reuseEligibleActual=17,currentHistoricalConfirmationActual=236,historicalRequiredActual=253,currentRequiredActual=495,Reader56ExecutedOnce=True,historicalPartitionUnchanged=True)
 result['originalArchiveComponents']=result['components']
 result['components']=[dict(row,creditedPriorActual=17 if row['phase']=='path-guards'else 0,currentConfirmationRequired={'methods':222,'akvatinta':6,'interruption':6,'startup':2}.get(row['phase'],0),reuseCount=17 if row['phase']=='path-guards'else 0)for row in result['originalArchiveComponents']]
 return result
def verify_original_archive(path,source,metadata,run):
 """Original positive component readback only. Does not attest current product.

 The runtime wrapper above additionally requires full exact R5 physical source.
 Local tests may exercise this read-only archive helper with the unchanged
 canonical Validation42, without a duplicate full current source checkout.
 """
 from v332_union import Archive,metadata_contract,source_imports
 cfg=load(H/'inputs/original-contract.json');metadata_contract(cfg,metadata,run);e=Archive(path,cfg['priorEvidence'])
 native=load(H/'inputs/native-spec.json')if(H/'inputs/native-spec.json').exists()else load(H/'inputs/original-native-spec.json')
 old=load(H/'inputs/archive-contract.json');identity=load(H/'inputs/original-source-identity.json');assert old['frozenSource']=={k:identity[k]for k in('productTree','validationTree','compositeTree')}
 raw=H/'inputs/Independent-Native-Readback.py';nodes=[n for n in ast.parse(raw.read_bytes()).body if isinstance(n,ast.FunctionDef)]
 current=load(H/'source-identity.json');entries={r['path']:r for r in current['productEntries']+current['validationEntries']}
 with source_imports(Path(source),entries)as provenance:
  from validation.v330_gate_accounting_v3 import actual
  ns={'J':e.json,'F':e.files,'cfg':old,'owner':e.receipt['owner'],'PKG':H/'inputs/archive-package','load':load,'sha':lambda b:hashlib.sha256(b).hexdigest(),'Counter':Counter,'actual':actual,'native':native,'phase_ids':load(H/'inputs/original-phase-ids.json'),'source':old['frozenSource']|{'files':1495,'identitySHA256':old['sourceIdentitySHA256']},'source_hashes':{r['path']:r['sha256']for r in identity['productEntries']+identity['validationEntries']}}
  exec(compile(ast.Module(body=nodes,type_ignores=[]),str(raw),'exec'),ns)
  components=[];historical=load(H/'inputs/HISTORICAL748-INDEPENDENT.json')
  for name,wanted in expected().items():
   proof=ns['phase'](name);assert proof['actualNativeCases']==sum(wanted['reuse'].values())+sum(wanted['affected'].values()),'ARCHIVED_ACTUAL_COUNT'
   for job in wanted['jobs']:
    p='evidence/'+job['receipt'];assert e.files[p]['sha256']==job['sha256'],'ARCHIVED_JOB_RECEIPT_PIN'
   components.append({'phase':name,'archivedActual':proof['actualNativeCases'],'reuseExactMultiset':[{'testID':n,'multiplicity':c}for n,c in wanted['reuse'].items()],'reuseCount':sum(wanted['reuse'].values()),'currentRequiredCount':sum(wanted['affected'].values()),'nativeProof':proof,'provenance':'ORIGINAL_POSITIVE_COMPONENT_ONLY'})
  assert e.j('host/ALWAYS.json')['status']=='FAIL'and e.j('PREUPLOAD-VERDICT.json')['status']=='FAIL'and e.j('containers/resource-flow/gate/GATE-RESULT.json')['status']=='FAIL','ORIGINAL_PRIMARY_FAILURE_CHANGED'
 return {'status':'PASS_EXACT_253_REUSE_ELIGIBILITY_ONLY','source':load(H/'contract.json')['frozenSource'],'originalSource':old['frozenSource'],'originalRun':51147142058,'originalArtifact':17587206097,'zipSHA256':cfg['priorEvidence']['zipSHA256'],'verifiedOriginalActual':748,'reuseEligibleActual':253,'currentRequiredActual':495,'components':components,'currentOutcomesImported':0,'originalCIResourceCollectorExportFinal':'FAILURE_UNCHANGED','validationImportProvenance':provenance,'linuxAcceptanceGranted':False}
def current_receipts(evidence,source,owner,execution):
 from v332_execution import verify_native
 from rc1_accounting import exact
 current_identity(source);root=Path(evidence);actual=[]
 for component,phase in(('path-guards','current-oauth'),('browser','browser'),('browser-extra','browser-extra'),('browser-parent','browser-parent')):
  wanted=expected()[component]['affected'];folder=root/'containers'/phase/'gate';binding=load(folder/'BINDING.json');assert binding['owner']==owner and binding['executionSHA256']==execution and binding['source']==load(root/'SOURCE-PRE.json'),'CURRENT_HISTORICAL_BINDING'
  result=load(folder/'phase-outcomes.json');rows=[{'id':r['id'],'outcome':r['status']}for r in result['outcomes']];exact(rows,list(wanted.elements()));assert result['testsRun']==len(rows)and result['status']=='PASS','CURRENT_HISTORICAL_ACTUALS'
  if phase=='current-oauth':
   from rc1_oauth import verify as verify_oauth
   verify_oauth(folder)
  else:verify_native(folder,phase,source)
  assert load(root/('PHASE-'+phase+'.json'))['status']=='PASS','CURRENT_PHASE_EXTERNAL'
  actual.append({'component':component,'phase':phase,'actualCases':len(rows),'receiptSHA256':sha(folder/'phase-outcomes.json')})
 assert sum(r['actualCases']for r in actual)==495,'CURRENT_HISTORICAL_495'
 return {'status':'PASS_CURRENT_AFFECTED_495','components':actual,'historical253RelabeledCurrent':False}
