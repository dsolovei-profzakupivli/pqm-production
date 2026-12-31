"""Typed native/background proof, used by primary, always and remote readback."""
from pathlib import Path,PurePosixPath
from collections import Counter
import base64,hashlib,json
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def exact(rows,ids):
 assert len(rows)==len(ids)and Counter(r['id']for r in rows)==Counter(ids),'V333_ACTUAL_INVENTORY'
 assert all(r['outcome']=='PASS'for r in rows),'V333_ACTUAL_FAILURE'
def verify_contracts(out,owner):
 out=Path(out);cfg=load(H/'contract.json');spec=load(H/'v333-lanes.json');identity=load(H/'source-identity.json');entries={r['path']:r for r in identity['productEntries']+identity['validationEntries']}
 assert owner['source']==cfg['frozenSource'],'V333_SOURCE_OWNER'
 actual=[];browser_count=0;original_variants=[]
 for mode in('production','sandbox'):
  for lane,want in spec['lanes'].items():
   root=out/'native'/(mode+'-'+lane);binding=load(root/'NATIVE-BINDING.json');process=load(root/'PROCESS.json');launch=load(root/'LAUNCH-CONTEXT.json');entry=load(root/'CHILD-ENTRY.json')
   assert binding['owner']==launch['owner']==entry['owner']==process['owner']==owner,'V333_NATIVE_OWNER'
   assert binding['mode']==mode and binding['lane']==lane and binding['UID']==10001 and binding['startupT0Rows']==0
   assert binding['source']==cfg['frozenSource']|{'files':1517,'identitySHA256':cfg['sourceIdentitySHA256']}and binding['executionSHA256']==sha(H/'execution-manifest.json'),'V333_NATIVE_SOURCE'
   assert type(process['pid'])is int and process['pid']==binding['PID']==entry['pid']and type(process['exitCode'])is int and process['exitCode']==0,'V333_NATIVE_PROCESS'
   assert process['argv'][1:3]==['-B','/execution/adapters/transport_child.py']and process['argv'][-3:]==['/execution/adapters/v333_native.py',mode,lane],'V333_EXACT_NATIVE_LAUNCH'
   outcome=load(root/'NATIVE-OUTCOMES.json');assert outcome['expected']==want and type(outcome['testsRun'])is int and outcome['testsRun']==len(want);exact(outcome['outcomes'],want)
   result=load(root/'NATIVE-RESULT.json');assert result['status']=='PASS'and result['expected']==want and result['owner']==owner and result['actualLinux']is True
   schema=load(root/'SCHEMA-READBACK.json');assert schema['delta0']is True and schema['before']==schema['after'],'V333_SCHEMA_DELTA'
   cleanup=load(root/'NATIVE-CLEANUP.json');transport=load(root/'CLEANUP.json');assert cleanup['owner']==owner and cleanup['PID']==binding['PID']and cleanup['HTTPClosed']is True and cleanup['fixtureRemoved']is True
   assert transport['status']=='PASS'and transport['runtimeRemoved']is True and transport['primaryFailure']is None and transport['cleanupError']is None,'V333_NATIVE_CLEANUP'
   origins=load(root/'MODULE-ORIGINS.json');assert origins and any(r['module']=='server'for r in origins)
   for row in origins:
    assert row['path'].startswith('/candidate/');n=row['path'][len('/candidate/'):];assert n in entries and row['sha256']==entries[n]['sha256'],'V333_MODULE_ORIGIN'
   if lane=='reg04to06':
    adaptation=load(root/'DOCX-FIXTURE-ADAPTATION.json')
    assert adaptation=={'version':'V334_DOCX_IDENTIFIER_TEXT_1','status':'APPLIED_EXECUTION_FIXTURE_NOT_TEST_OUTCOME','path':'/candidate/validation/test_production_restoration_v333.py','frozenSHA256':'5ae323f1fca306db0b984c987f166ce7a38ca57e08a78064b1550a16a904a545','originalASTSHA256':'ef55a0b34f7e9ca56ed755e80f7b2b827bd9c0a5217fed7bb250598ae735012b','adaptedASTSHA256':'c6709cb18e531ef7ac189d62f24242c5b6b587d8e1a86bab8a9f9ae11c3aff4a','target':'CivilCode.actual_docx.shared_callback','keyword':'identifier_text','default':None,'mode':mode,'lane':lane,'PID':binding['PID'],'owner':owner,'source':binding['source'],'executionSHA256':sha(H/'execution-manifest.json')},'V334_DOCX_EXACT_FIXTURE_ADAPTATION'
   if lane=='reg04to06':
    context=load(root/'DOCX-FIXTURE-CONTEXT.json')
    assert context['version']=='V334_DOCX_CURRENT_SQLITE_FIXTURE_1'and context['scope']=='OWN_SYNTHETIC_SETUP_NOT_A_BUSINESS_OUTCOME'and context['owner']==owner and context['source']==binding['source']and context['mode']==mode and context['PID']==binding['PID']and context['database']==binding['database'],'V334_DOCX_SQLITE_CONTEXT_BINDING'
    assert len(context['invocations'])==2 and {x['shifted']for x in context['invocations']}=={True,False},'V334_DOCX_EXACT_TWO_INVOCATIONS'
    for invocation in context['invocations']:
     assert [r['role']for r in invocation['records']]==['customer','supplier']and[r['code']for r in invocation['records']]==['99000001','99000002'],'V334_DOCX_EXACT_SUBJECTS'
     expected=[{'full.genitive':'Замовника','full.accusative':'Замовника'},{'full.genitive':'Постачальника','full.dative':'Постачальнику','full.accusative':'Постачальника','short.nominative':'Постачальник'}]
     for record,fields in zip(invocation['records'],expected):
      assert record['nameVersionID']and set(record['fields'])==set(fields)and all(record['fields'][k]['value_text']==v and record['fields'][k]['verification_state']=='confirmed'for k,v in fields.items()),'V334_DOCX_CONFIRMED_REQUIRED_FIELDS'
   if lane=='original6':
    subs=outcome['subtests'];assert Counter(r['params'].get('variant')for r in subs)==Counter(['missing','malformed','foreign'])and all(r['outcome']=='PASS'for r in subs)
    original_variants.extend(mode+':'+r['params']['variant']for r in subs)
    trace=[json.loads(line)for line in(root/'OWN-TRACES.jsonl').read_text().splitlines()];assert len(trace)==3 and {r['label']for r in trace}=={'missing','malformed','foreign'}
   if lane in('reg07','read'):
    request=load(root/'BROWSER-REQUEST.json');receipt=load(root/'BROWSER-EXTERNAL-RECEIPT.json');browser=load(root/'BROWSER-INDEPENDENT.json')
    assert receipt['status']=='PASS'and receipt['owner']==owner and receipt['source']==receipt['sourceTrees']==cfg['frozenSource'],'V333_BROWSER_OWNER'
    assert receipt['nativePID']==request['pid']==binding['PID']and type(receipt['observerPID'])is int and receipt['observerPID']!=binding['PID'],'V333_BROWSER_PID'
    assert receipt['nonce']==request['nonce']and hashlib.sha256(request['nonce'].encode()).hexdigest()==process['nonceSHA256'],'V333_BROWSER_NONCE'
    assert receipt['appSHA256']==request['appSHA256']==browser['appSHA256']==entries['app.js']['sha256']and receipt['credentialsPersisted']is False,'V333_BROWSER_SOURCE'
    home=load(root/'BROWSER-HOME.json');hp=PurePosixPath(home['home']);tp=PurePosixPath(home['tmp'])
    assert home['owner']==owner and home['observerPID']==receipt['observerPID']and home['UID']==home['GID']==10001,'V333_OBSERVER_HOME_OWNER'
    assert hp.is_absolute()and hp.name=='home'and hp.parent.parent==PurePosixPath('/tmp')and hp.parent.name.startswith('pqm-v330-home-')and '..'not in hp.parts and tp==hp/'tmp','V333_OBSERVER_HOME_BOUNDARY'
    assert home['privateModes']=='0700'and home['cleanupComplete']is True and home['changedKeys']==['HOME','TEMP','TMP','TMPDIR'],'V333_OBSERVER_HOME_CLEANUP'
    assert home['environment']=={'HOME':str(hp),'TEMP':str(tp),'TMP':str(tp),'TMPDIR':str(tp)},'V333_OBSERVER_HOME_ENVIRONMENT'
    ids=['REG01-seasonal-light','actual-native-profile-light','REG01-seasonal-dark','actual-native-profile-dark']if lane=='reg07'else['actual-native-profile-light','actual-native-profile-dark']
    exact(browser['outcomes'],ids);assert not browser['errors'];browser_count+=len(ids)
   actual.extend(mode+':'+lane+':'+n for n in want)
 activation=load(out/'t0-cli/RESULTS.json');exact(activation['outcomes'],spec['activationIDs']);assert activation['workingDBAccess']is False
 assert len(original_variants)==6 and browser_count==12
 assert set(activation['outcomes'][0])>= {'id','outcome','before','after','expectedExit','exit'}
 for row in activation['outcomes']:
  assert type(row['exit'])is int and row['exit']==row['expectedExit']and row['before']['schema']==row['after']['schema']and row['before']['business']==row['after']['business']
  if row['expectedExit']!=0:assert row['before']==row['after']
 actual.extend('T0CLI:'+n for n in spec['activationIDs']);assert actual==spec['originalPhaseIDs'],'V333_EXACT_ORIGINAL182_PHASE_INVENTORY'
 from v333_current import verify as verify_current
 fresh=verify_current(out,owner);assert actual+fresh['phaseIDs']==spec['phaseIDs'],'V333_EXACT_COMPLETE_PHASE_INVENTORY'
 return {'status':'PASS','actualNativeMethods':sum(len(w)for w in spec['lanes'].values())*2,'originalMarkerScenarios':original_variants,'browserChildOutcomes':browser_count,'T0CLI':32,'Reader56':'same actual methods prerequisite, not executed twice','source':cfg['frozenSource']}
def verify_background(out,owner):
 gate=Path(out)/'diagnostic';cfg=load(H/'v333-background.json');main=load(H/'contract.json')
 result=load(gate/'DIAGNOSTIC-RESULT.json');health=load(gate/'OBSERVATION-HEALTH.json')
 assert result['evidenceOutcome']=='COMPLETE'and result['backgroundOutcome']=='complete'and health['status']=='PASS'and not health['errors'],'V333_BACKGROUND_PRIMARY'
 for n in cfg['requiredEvidence']:assert(gate/n).is_file(),'V333_BACKGROUND_MISSING:'+n
 entry=load(gate/'ENTRY.json');assert entry['owner']==owner and entry['source']==main['frozenSource']|{'files':1517,'identitySHA256':main['sourceIdentitySHA256']}and entry['UID']==10001
 start=load(gate/'START.json');terminal=load(gate/'TERMINAL.json');binding=load(gate/'BINDING.json');runtime=load(gate/'RUNTIME.json')
 assert runtime['SANDBOX_MODE']is True and runtime['SAFE_MODE']is True and runtime['modules']['server']['sha256']==cfg['serverSHA256']
 assert start['status']==202 and start['selection']=={'0':['mvs']}and terminal['jobID']==binding['requestedJobID']==start['body']['job_id']
 assert terminal['status']==binding['terminalStatus']=='complete'and binding['newCompletedResult']is True and binding['HTTP202CountedAsSuccess']is False and binding['priorResultCountedAsSuccess']is False
 events=[json.loads(n)for n in(gate/'observation.jsonl').read_text().splitlines()];assert [e['seq']for e in events]==list(range(1,len(events)+1))
 starts=[e for e in events if e['kind']=='worker-start'];returns=[e for e in events if e['kind']=='worker-return'];assert len(starts)==len(returns)==1 and starts[0]['jobID']==returns[0]['jobID']==terminal['jobID']
 assert load(gate/'ANALYSIS-RETURNED.json')==load(gate/'ANALYSIS-BEFORE-GUARD.json');analysis=load(gate/'ANALYSIS-BEFORE-GUARD.json');assert analysis['selected_categories']==['mvs']and len(analysis['files'])==1
 item=analysis['files'][0];pdf=load(gate/'PDF-BYTES.json');b=base64.b64decode(pdf['base64'],validate=True)
 assert item['index']==0 and item['url']=='https://example.invalid/rc1/document'and item['downloaded']is True
 assert type(cfg['pdfBytes'])is int and len(b)==pdf['bytes']==cfg['pdfBytes']==item['size']and hashlib.sha256(b).hexdigest()==pdf['sha256']==cfg['pdfSHA256']==item['content_sha256'],'V333_EXACT_POSITIVE_PDF'
 text=[e['output']for e in events if e['kind']=='return'and e['function']=='pdf_text'];assert text and any(r.get('length',0)>0 and r.get('text','').strip()for r in text),'V333_ACTUAL_TEXT_EXTRACTION'
 before=load(gate/'STORED-BEFORE.json');after=load(gate/'STORED-AFTER.json');stored=json.loads(after['document_check_result_json']);old=json.loads(before['document_check_result_json']or'{}')
 assert stored.get('document_check_job_id')==terminal['jobID']!=old.get('document_check_job_id')and after['updated_by']=='PQM manual document check','V333_BACKGROUND_COMMITTED_NEW_JOB_ACTOR'
 cleanup=load(gate/'CLEANUP.json');assert cleanup['ownedFixtureRemoved']is True and cleanup['serverStopped']is True and not cleanup['errors']and cleanup['primaryPreserved']is None
 assert load(gate/'SOURCE-POST.json')==entry['source']
 return {'status':'PASS','jobID':terminal['jobID'],'source':main['frozenSource'],'primaryOutcome':'ACTUAL_NEW_SOURCE_BACKGROUND_COMPLETE','oldB0Imported':False}


def verify_browser_home(home,owner,pid):
 hp=PurePosixPath(home['home']);tp=PurePosixPath(home['tmp'])
 assert home['owner']==owner and home['observerPID']==pid and home['UID']==home['GID']==10001,'CURRENT_BROWSER_HOME_OWNER'
 assert hp.is_absolute()and hp.name=='home'and hp.parent.parent==PurePosixPath('/tmp')and hp.parent.name.startswith('pqm-v330-home-')and '..'not in hp.parts and tp==hp/'tmp','CURRENT_BROWSER_HOME_BOUNDARY'
 assert home['privateModes']=='0700'and home['cleanupComplete']is True and home['changedKeys']==['HOME','TEMP','TMP','TMPDIR'],'CURRENT_BROWSER_HOME_CLEANUP'
 assert home['environment']=={'HOME':str(hp),'TEMP':str(tp),'TMP':str(tp),'TMPDIR':str(tp)},'CURRENT_BROWSER_HOME_ENVIRONMENT'
 return True
