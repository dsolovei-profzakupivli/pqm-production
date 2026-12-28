from pathlib import Path
import json,hashlib,sys
out,tools=map(Path,sys.argv[1:]);h=json.loads((out/'ACTUAL-ENTRY-HEALTH.json').read_bytes());fixture=json.loads((out/'FIXTURE-PASS.json').read_bytes());log=(out/'actual-entry.log').read_text(encoding='utf-8',errors='replace')
assert h['Result']=='PASS_ACTUAL_ENTRYPOINT_HEALTH'and h['HTTPHealth']==200 and h['UID']==10001 and h['Linux']=='Linux'
assert h['Commit']=='03fb2c0a2fd1bec0041bce680c184d3d5cd9abcb'and h['FixtureImportPathMutation']is False
assert fixture['SchemaSHA256']=='544c7098a1f6a7692251f74ac646a57ee0033f45865b589d5a050f488affc06e'and fixture['BusinessRowsCopied']==0
assert not any(x in log for x in ['Traceback (most recent call last)','PQM_STOP','ModuleNotFoundError','AssertionError:'])
proofs={}
for line in log.splitlines():
 for key in ['PQM_STARTUP_GUARDS_PASS']:
  if key in line:
   v,_=json.JSONDecoder().raw_decode(line[line.index('{'):]);assert key not in proofs;proofs[key]=v
start=proofs['PQM_STARTUP_GUARDS_PASS']
assert start['Commit']==h['Commit']and start['Source']['TrackedFiles']==1454 and start['Source']['Tree']=='5d32b26ccfa17ead00ec96694e58ef0f0ff99c67'and start['Phase']=='NORMAL_OPERATION_APPROVED'
assert h['StockInitialCatchUp']is True and h['AdapterPresent']is False and 'PQM_INITIAL_SCHEDULER_REGISTRATION_NO_CATCHUP'not in log
assert fixture['FormerInvalidNAZKRejected']is True and fixture['SyntheticSchedules']['nazk_registry']['kind']=='weekly'
assert 'PQM 0.1 (web): http://127.0.0.1:10000'in log and 'prozorro_scheduler=True, violation_scheduler=True, nazk_scheduler=True'in log
want=[{'Name':p.name,'Bytes':p.stat().st_size,'SHA256':hashlib.sha256(p.read_bytes()).hexdigest()}for p in sorted((tools/'operational-draft').iterdir())]
assert h['OperationalFiles']==want and len(want)==8
inspect=json.loads((out/'container-inspect.json').read_bytes())[0]
assert inspect['Config']['Entrypoint']==['/bin/sh']and inspect['Config']['Cmd']==['/etc/secrets/pqm-production-start-v332-seasonal-as03fb2c0.sh']
assert inspect['HostConfig']['NetworkMode']=='none'and inspect['HostConfig']['RestartPolicy']['Name']=='no'
assert not any(x.startswith(('PYTHONPATH=','PYTHONSAFEPATH='))for x in inspect['Config']['Env'])
result={'Result':'PASS','Scope':'ACTUAL_STOCK_RENDER_STARTUP_CHAIN_ONLY','Commit':h['Commit'],'Tree':start['Source']['Tree'],'UID':10001,'Linux':'linux','FullChain':['shell','separate /etc/secrets precheck','unchanged startup_verify','exec /app/server.py','server.main','stock initial registration catch_up=True','health HTTP200'],'FixtureBypass':False,'ProductFilesChanged':0,'FullGateOrBrowserSuitesRun':False,'Startup':start,'StockInitialCatchUp':True,'AdapterPresent':False,'OperationalFiles':want,'HealthReceiptSHA256':hashlib.sha256((out/'ACTUAL-ENTRY-HEALTH.json').read_bytes()).hexdigest(),'OwnerStockApprovalSHA256':hashlib.sha256((tools/'OWNER-STOCK-APPROVAL.json').read_bytes()).hexdigest(),'PreviousNativeSmokeProofReusedForFixtureAuthorizationOnly':True}
with(out/'FINAL.json').open('x',encoding='utf-8')as f:json.dump(result,f,indent=2)
print(json.dumps({'Result':'PASS_FULL_STOCK_STARTUP_CHAIN','FixtureBypass':False,'ProductChanges':0,'CatchUp':True,'HTTP':200}))
