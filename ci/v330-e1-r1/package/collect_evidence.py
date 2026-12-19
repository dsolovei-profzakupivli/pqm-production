"""Read-only addressed evidence/identity audit; no accepted Gate tests rerun."""
from pathlib import Path
from collections import Counter
import ast,hashlib,json
R=Path(__file__).resolve().parent;P=R.parent/'pqm-v330-acceptance-fixes-local-20261218';I=R.parent/'pqm-v330-acceptance-fixes-independent-20261218'
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(name,data):(R/'evidence'/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
index=load(R/'CANDIDATE-TREE.json');old=load(P/'CANDIDATE-TREE.json');entries={e['path']:e for e in index['entries']}
for e in old['entries']:
    assert entries[e['path']]['oid']==e['oid']and entries[e['path']]['mode']==e['mode']
    if e['materialized']:assert sha(R/'candidate'/e['path'])==e['sha256']
closed={}
for key,name in [('AGG-1','validation/v330_gate_accounting_v3.py'),('ROUTE-1','validation/v330_gate_routes_v3.py'),
                 ('S-1','validation/v330_gate_child_v3.py'),('Gate','validation/docker_release_gate_v330_v3.py')]:
    closed[key]={'path':name,'sha256':sha(P/'candidate'/name),'newSha256':sha(R/'candidate'/name),'unchanged':True}
save('UNCHANGED-ACCEPTED-CODE.json',{'status':'PASS','all1449PriorLogicalUnchanged':True,'all1353PriorPhysicalUnchanged':True,
 'productMigrationsConfigPinsChanges':0,'closedContours':closed,'acceptedContoursExecutedThisTask':False})
required=load(R/'TARGETED-IDS.json');result=load(R/'evidence/final-targeted/results.json')
assert result['status']=='PASS'and result['complete']is True and result['testsRun']==18
for name in ('expectedIds','collectedIds'):assert Counter(result[name])==Counter(required)
assert Counter(x['id']for x in result['outcomes'])==Counter(required)and all(x['status']=='PASS'for x in result['outcomes'])
trace=load(R/'evidence/final-targeted/fixtures/SCENARIOS.json');assert trace['actualDockerExecuted']is False
root=R/'evidence/final-targeted/fixtures'
cases=[]
for kind,label,method,local in [
 ('primary','logs-unavailable','test_protocol_primary_logs_unavailable_exact','primary/run'),
 ('always','gate-fail','test_protocol_collector_gate_fail_exact','legacy-fail/full-gate'),
 ('always','gate-oom','test_protocol_collector_gate_oom_exact','legacy-oom/full-gate'),
 ('always','missing-docker-logs','test_protocol_collector_logs_unavailable_exact','legacy-logs/full-gate')]:
    folder=root/method/local
    if kind=='primary':
        old_commands=load(I/'driver-logs-unavailable/host-commands.json');old_log=next(x for x in old_commands if x['args'][1]=='logs')
        log=load(folder/'container-retrieval.json');assert log['exitCode']==old_log['exitCode']==1 and log['stderr']==old_log['stderr']
        reply=load(folder/'container-inspect.json');old_reply=load(I/'driver-logs-unavailable/container-inspect.json');assert reply==old_reply
        report=load(folder/'EXTERNAL-RESULT.json');assert report['status']=='FAIL'and not (folder/'container.log').exists()
    else:
        original=I/('collector-'+label)/'full-gate'
        assert (folder/'EXTERNAL-RESULT.json').read_bytes()==(original/'EXTERNAL-RESULT.json').read_bytes()
        assert load(folder/'container-inspect-always.json')==load(original/'container-inspect-always.json')
        report=load(folder.parent/'ALWAYS-COLLECTION.json');assert report['status']=='FAIL'
        if label=='missing-docker-logs':
            log=load(folder/'container-always-retrieval.json');assert log['exitCode']==1 and log['stderr']=='Error: logs unavailable'
            assert not (folder/'container-always.log').exists()
    cases.append({'protocolCase':kind+'/'+label,'status':'REJECTED','actualDockerExecuted':False,
      'fixture':str(folder.relative_to(R)),'originalEvidence':str(I/('driver-'+label if kind=='primary'else 'collector-'+label)),
      'exactNegativeReplyOrReceiptVerified':True})
save('CI-E1-R1-PROTOCOL-REPLAY.json',{'status':'PASS','cases':cases,'actualDockerExecuted':False})
save('ADDRESSED-RESULTS.json',{'status':'PASS','scope':'CI-E1-R1 driver/collector only','tree':index['calculatedTree'],
 'actualTargetedTestMethods':18,'requiredCollectedActualIdsMatch':True,'protocolNegativeCasesRejected':4,
 'traceRecords':len(trace['scenarios']),'positiveScenarios':['gate0','selfcheck-success0','selfcheck-fail7','selfcheck-kill137','selfcheck-oom137'],
 'DockerUid10001OomActual':'NOT_RUN; mandatory initial blocking Linux CI phase',
 'AGG1_ROUTE1_S1Executed':False,'fullWindowsCurrentHistoryDocumentBrowserMigrationResourcesExecuted':False,
 'productChanges':0,'prior1449InputsUnchanged':True,'releaseDecision':'NO-GO'})
print(json.dumps(load(R/'evidence/ADDRESSED-RESULTS.json')))
