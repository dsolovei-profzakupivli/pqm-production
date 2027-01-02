"""Complete REG08 semantic readback over raw current child evidence."""
from pathlib import Path
from collections import Counter
import hashlib,json
from v334_reg08_common import H,load,sha,verify_cases,verify_roles,transcript,compatibility_inputs
def expected():return [(r['mode'],r['group'],r['count'])for r in load(H/'reg0814/inventory.json')]
def expected_rows():
 rows=load(H/'reg0814/inventory.json');order=[('synthetic-shared',g)for g in ('storage23','initialization15','simultaneous-activation')]+[(m,g)for m in ('production','sandbox')for g in ('http485','http-negative18','browser59','rule-ui11','REG14-12','compatibility11','document-consumer-synthetic')]
 return [next(r for r in rows if (r['mode'],r['group'])==key)for key in order]
def home(folder,owner,source):
 from adapters.v334_home import roles
 folder=Path(folder);d=load(folder/'HOME-RUNTIME.json');t=load(folder/'TRANSPORT-RESULT.json')
 assert d['status']==t['status']=='PASS' and d['context']==t['context']and d['context']['owner']==owner and d['context']['phase']=='reg0814'
 assert d['uid']==d['gid']==10001 and d['childExitCode']==t['nativeExitCode']==0 and not d['cleanupErrors']and d['runtimeRemoved']is True and d['defaultHomeModified']is False
 assert d['command']==['/execution/v334_reg0814.py','--output','/evidence/gate']and d['changedKeys']==['HOME','TEMP','TMP','TMPDIR']
 assert d['home']['uid']==d['home']['gid']==10001 and d['home']['mode']=='0o700'and d['writeProofs']and all(r['status']=='PASS'for r in d['writeProofs'])and d['crashpadWrite']['status']=='PASS'
 assert d['scriptSHA256']==sha(H/'adapters/v334_home.py')and load(folder/'SOURCE-BEFORE.json')==load(folder/'SOURCE-AFTER.json')==source
 rows=[json.loads(line)['process']for line in(folder/'HOME-PROCESSES.jsonl').read_text().splitlines()]
 actual=roles(rows,d['home']['path'],wrapper_pid=d['wrapperPID'],environment=d['environment'])
 assert all(actual.values())and actual==d['effectiveInheritance']and actual['controller']==[d['controllerPID']],'REG08_ACTUAL_HOME_INHERITANCE'
 return {'status':'PASS_ACTUAL_PRIVATE_HOME','observerPID':d['controllerPID']}
def verify(folder,owner,execution,source):
 folder=Path(folder);index=load(folder/'REG08-INDEX.json')
 assert index['status']=='PASS' and index['owner']==owner and index['executionSHA256']==execution and index['source']==source and index['priorLocalPASSImported']is False,'REG08_CURRENT_INDEX'
 from v334_historical_amcu import verify_linux_receipts
 assert index['historicalAMCU']==verify_linux_receipts(folder,owner,execution,source),'HISTORICAL_AMCU_MANDATORY_CURRENT_RECEIPTS'
 from v334_docx_guard import verify_linux_receipt
 assert index['ownedDOCXGuard']==verify_linux_receipt(folder,owner,execution,source),'DOCX_GUARD_MANDATORY_CURRENT_RECEIPT'
 from v334_edr_performance import verify_supplement
 edr=verify_supplement(folder,owner,execution,source);assert index['EDRPerformanceSupplement']==edr,'MANDATORY_EDR_SUPPLEMENT'
 rows=index['groups'];assert Counter((r['mode'],r['group'],r['actualCount'])for r in rows)==Counter(expected()),'REG08_CLOSED_GROUP_UNION'
 private_home=home(folder.parent,owner,source)
 docx_process=load(folder/'owned-docx-guard/RESULT.json')['binding']
 assert docx_process['PPID']==private_home['observerPID']and docx_process['PID']!=private_home['observerPID'],'DOCX_GUARD_ACTUAL_OBSERVER_CHILD'
 assert load(folder/'SOURCE-PRE.json')==load(folder/'SOURCE-POST.json')==source
 assert load(folder/'BINDING.json')=={'phase':'reg0814','source':source,'executionSHA256':execution,'owner':owner}
 assert load(folder/'EXIT.json')=={'exitCode':0,'completedGroups':17,'expectedGroups':17}
 total=0
 for row in rows:
  logical=Path(row['path']);assert not logical.is_absolute()and '..'not in logical.parts
  p=folder/logical;assert p.is_file() and not p.is_symlink() and sha(p)==row['sha256'],'REG08_RAW_RESULT_HASH'
  d=load(p);assert d['status']=='PASS' and d['owner']==owner and d['executionSHA256']==execution and d['source']==source,'REG08_RAW_RESULT_PROVENANCE'
  cases=d['cases'];assert len(cases)==row['actualCount'] and all(r.get('status','PASS')=='PASS'and r.get('PASS',True)is True for r in cases)
  if row['mode']=='synthetic-shared':
   assert d['mode']==row['mode']and d['group']==row['group']and type(d['pid'])is int and d['pid']>0,'REG08_NATIVE_GROUP_PROVENANCE'
   spec=next(r for r in load(H/'reg0814/inventory.json')if r['group']==row['group'])
   if row['group']=='simultaneous-activation':
    required=['simultaneous activation one winner one conflict','only one overlapping rule active']
    assert spec['mode']=='synthetic-shared' and spec['group']=='simultaneous-activation' and type(spec['count'])is int and spec['count']==2 and spec['referenceOrderedIDs']==[] and spec['caseIDs']==required,'REG08_EXACT_SIMULTANEOUS_FAMILY'
    assert row['actualCount']==2 and len(cases)==2 and Counter(r['id']for r in cases)==Counter(required),'REG08_EXACT_SIMULTANEOUS_IDS'
   else:
    assert row['group']in ('storage23','initialization15'),'REG08_EXACT_NATIVE_FAMILY'
    assert Counter(r['id']for r in cases)==Counter(spec['referenceOrderedIDs'])
   process=load(p.parent/'launch/PROCESS.json');assert process['exitCode']==0 and process['source']==owner['source']
   assert process['argv']==['/execution/v334_reg08_native.py','--child',row['group'],str(Path('/evidence/gate')/row['group']/'RESULT.json')],'REG08_NATIVE_COMMAND'
  else:
   events=load(p.parent/'HTTP.json');assert d['eventsSHA256']==hashlib.sha256(json.dumps(events,ensure_ascii=False).encode()).hexdigest()
   roles=load(p.parent/'ACTUAL-KERNEL-ROLES.json');verify_roles(roles['observer'],roles['fixture'],roles['observer']['pid'])
   assert roles['observer']['pid']==private_home['observerPID'],'REG08_OBSERVER_HOME_ROLE_HANDOFF'
   ready=load(p.parent/'READY.json');assert ready['group']==row['group'] and ready['mode']==row['mode'] and ready['PID']==roles['fixture']['pid'] and ready['kernel']==roles['fixture'] and ready['source']==source
   process=load(p.parent/'PROCESS.json');assert process['pid']==ready['PID'] and process['exitCode']==0 and process['source']==owner['source'] and process['group']==row['group'] and process['mode']==row['mode']
   wire=transcript(p.parent,row['mode'],row['group'],ready['PID'],owner['source'],execution)
   packet=next(x for x in wire['packets']if x['_channel']['op']==('http'if row['group'].startswith('http')else'events'))
   assert packet['events']==events,'REG08_ACTUAL_CHANNEL_HTTP_TRACE'
   if row['group'].startswith('http'):assert packet['cases']==cases,'REG08_HTTP_PRODUCER_CASES'
   assert process['argv']==['/usr/local/bin/python','-B','/execution/v334_reg08_fixture.py',row['mode'],row['group']] or process['argv']==['/usr/local/bin/python3.12','-B','/execution/v334_reg08_fixture.py',row['mode'],row['group']],'REG08_FIXTURE_COMMAND'
   clean=load(p.parent/'CLEANUP.json');assert clean['status']=='PASS'and clean['fixtureRemoved']is True and clean['threadStopped']is True and clean['primaryFailure']is None
   if row['group']=='document-consumer-synthetic':
    from v334_documents import verify as documents
    raw=load(p.parent/'RAW-DOCUMENT-RESULT.json');assert raw==next(x for x in wire['packets']if x['_channel']['op']=='documents')and raw['cases']==cases,'REG08_ACTUAL_DOCUMENT_CHANNEL'
    receipt=documents(p.parent,raw,events,row['mode'])
   else:receipt=verify_cases(row['group'],row['mode'],cases,events)
   assert receipt==d['receipt'],'REG08_RECOMPUTED_RECEIPT'
   if row['group']in ('browser59','rule-ui11','REG14-12','compatibility11'):
    b=load(p.parent/'BROWSER.json');assert b['pageErrors']==[]and b['observerPID']==roles['observer']['pid']and b['fixturePID']==ready['PID'] and b['source']==owner['source'] and b['mode']==row['mode'] and b['group']==row['group']
    if row['group']=='browser59':
     observation=load(p.parent/'WHEEL-PASSIVE-OBSERVATIONS.json')
     assert observation['scope']=='PASSIVE_OBSERVATIONS_NOT_ADDITIONAL_TEST_OUTCOMES'and observation['owner']==owner and observation['source']==source and observation['observerPID']==roles['observer']['pid']and observation['fixturePID']==ready['PID']and observation['mode']==row['mode']and observation['group']==row['group']and observation['observerScriptSHA256']==sha(H/'reg0814/wheel_observer.js'),'REG08_WHEEL_PASSIVE_BINDING'
     checkpoint=load(p.parent/'WHEEL-CHECKPOINTS.json')
     assert checkpoint['owner']==owner and checkpoint['source']==source and checkpoint['mode']==row['mode']and checkpoint['group']==row['group']and checkpoint['observerPID']==roles['observer']['pid']and checkpoint['fixturePID']==ready['PID']and checkpoint['collectorSHA256']==sha(H/'wheel_checkpoint.py')and checkpoint['originalSHA256']=='d53041b3a0f379f2e79e2d4a59fae6b05434f6e4121126dace1e5bfd525d1ecc','REG08_EXACT_ORIGINAL_CHECKPOINT_BINDING'
     from wheel_checkpoint import verify_packet
     verify_packet(checkpoint['packet'],expected_count=2,require_pass=True,require_sync=True)
    if row['group']=='rule-ui11':assert load(p.parent/'OWN-CONTROLS.json')==cases
    if row['group']=='REG14-12':assert load(p.parent/'REG14-CONTROLS.json')==cases
    if row['group']=='compatibility11':
     assert load(p.parent/'ROLLBACK-ROW-CONSERVATION.json')['cases']==cases
     spec=compatibility_inputs();asset=next(r for r in spec['assets']if r['path']=='declension_ui.js')
     assert any(e.get('asset')=='declension_ui.js'and e.get('assetSHA256')==asset['sha256']and e.get('assetBytes')==asset['bytes']and e.get('compatibility')is True for e in events),'REG08_ACTUAL_COMPATIBILITY_HTTP_ASSET'
  total+=len(cases)
 assert total==1240,'REG08_TOTAL_ACTUAL_EXECUTIONS'
 return {'status':'PASS_CURRENT_REG0814_SCOPED','groups':17,'actualExecutions':total,'source':source,'owner':owner,'executionSHA256':execution,'priorOutcomesImported':0,'syntheticDocumentsNotWorkingTemplates':True,'EDRPerformanceSupplement':edr,'releaseGO':False}
