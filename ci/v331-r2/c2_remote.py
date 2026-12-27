"""Independent current completion readback using explicit immutable prior origin."""
from pathlib import Path,PurePosixPath
import ast,json,re
import c1_prior as C
import c1_remote as M
import c2_prior as P
import c2_completion as X
def check(e,proof,owner,execution,stage_parent):
 assert e.receipt['status']=='PASS'and e.receipt['owner']==e.j('MANIFEST.json')['owner']==e.j('original-run-root/OWNER.json')==owner,'C2_REMOTE_CURRENT_OWNER_PASS'
 verdict=e.j('PREUPLOAD-VERDICT.json');assert verdict['status']=='PASS'and verdict['type']=='C2_COMPLETION_PREUPLOAD_V1'and verdict['owner']==owner,'C2_REMOTE_TYPED_COMPLETION'
 X.admit(e.j('C2-PRIOR.json'),proof,owner,execution)
 p=P.policy();source=p['source']|{'files':1496,'identitySHA256':p['sourceIdentitySHA256']}
 assert owner['source']==p['source']and owner['image']==p['image']['image']and e.j('SOURCE-PRE.json')==source,'C2_REMOTE_EXACT_SOURCE'
 assert e.j('PLATFORM-PREFLIGHT.json')['status']=='PASS'and e.j('PLATFORM-PREFLIGHT.json')['owner']==owner and e.j('PHASE-prepare.json')['owner']==owner and e.j('PHASE-retention.json')=={'status':'PASS','owner':owner},'C2_REMOTE_FRESH_PLATFORM_PREPARE_RETENTION'
 assert e.j('host/CLEANUP.json')=={'status':'PASS','errors':[],'primaryStatusesUnchanged':True,'source':source}and e.j('host/ALWAYS.json')['status']=='PASS','C2_REMOTE_FRESH_COLLECT_CLEANUP'
 image=e.j('host/IMAGE.json');assert image['status']=='PASS'and image['owner']==owner and image['runtime']==p['image']and image['inspect']['Id']==p['image']['configDigest'],'C2_REMOTE_FRESH_IMAGE'
 M.retention(e,owner)
 from validation.v330_gate_accounting_v3 import actual
 for phase in X.fresh_phases()+['resource-preview-backend']:
  M.external(e,phase,owner,execution)
  gate='containers/'+phase+'/gate/';ids=['r2-source-postidentity']if phase=='postidentity'else[phase]
  if phase!='resource-preview-backend':
   actual(e.j(gate+'phase-outcomes.json'),ids,0);parent=e.j(gate+'GATE-RESULT.json');plan=e.j(gate+'PLAN.json')
   assert parent['status']=='PASS'and parent['sourceUnchanged']is True and plan['strictLinux']is True and plan['phase']==phase and len(plan['jobs'])==len(parent['jobs'])==1,'C2_REMOTE_FRESH_PLAN_PARENT'
   job=parent['jobs'][0];C.integer0(job['exitCode']);assert job['status']=='PASS'and job['expected']==ids and job['relativeResult']=='phase-outcomes.json'and all(job[k]==plan['jobs'][0][k]for k in('name','kind','expected','relativeResult')),'C2_REMOTE_FRESH_CHILD'
 category=e.j('containers/resource-category/gate/scenario.json')
 assert category['status']=='PASS'and category['id']=='resource-category'and category['rows']==10000 and category['nonexistent']==1000 and category['registry']==50000 and category['xlsxRows']==10000 and category['primaryRowsPreserved']is True and all(r['seconds']>=0 and r['sqlStatements']>0 for r in category['measurements'].values()),'C2_REMOTE_FULL_CATEGORY'
 from h2_payload import verify as verify_h2
 verify_h2(e.j('containers/resource-category/gate/H2-REQUEST-BINDING.json'))
 inventory=e.j('containers/postidentity/gate/SOURCE-INVENTORY.json');wanted=C.load(P.H/'source-identity.json');rows=wanted['productEntries']+wanted['validationEntries']
 assert inventory==[{'path':r['path'],'sha256':r['sha256'],'uid':0,'mode':oct(0o555 if r['mode']=='100755'else 0o444)}for r in rows],'C2_REMOTE_POSTIDENTITY1496'
 scenario=e.j('containers/resource-browser/gate/scenario.json');native=scenario['native']
 assert scenario['status']=='PASS'and scenario['id']=='resource-browser'and native['status']=='PASS'and native['rows']==10000 and native['targetCgroupVerified']is True and native['separateBackendCgroup']is True and not native['pageErrors']and not native['metricErrors']and e.files['evidence/containers/resource-browser/gate/first-preview/first-preview.png']['bytes']>0,'C2_REMOTE_RESOURCE_BROWSER'
 lifecycle=e.j('host/BROWSER-LIFECYCLE.json');assert lifecycle['owner']==owner and lifecycle['primaryError']is None and lifecycle['stopError']is None and lifecycle['backendErrors']==[]and lifecycle['backendThreadStopped']is True,'C2_REMOTE_CURRENT_BACKEND_LIFECYCLE'
 base='containers/resource-preview-backend/';listen=e.j(base+'LISTEN.json');server=e.j(base+'gate/job/preview-backend/SERVER-PROFILE.json');external=e.j(base+'EXTERNAL-RESULT.json');ready=e.j(base+'gate/SERVER-READY.json')
 C.integer0(listen['exitCode']);assert listen['profile']==server and listen['containerId']==external['containerId']and server['requestQueueSize']==128 and server['uid']==10001 and server['constructorOnly']is True and server['class'].endswith('.ExclusiveThreadingHTTPServer'),'C2_REMOTE_FRESH_E01'
 assert any(':'+str(server['socket'][1])in row and row.split()[2]=='128'for row in listen['stdout'].splitlines()[1:])and ready['listenerBound']is True and ready['ownerContext']['owner']==owner and ready['ownerContext']['role']=='preview-backend','C2_REMOTE_BACKEND_KERNEL_READY'
 assert e.j('host/PREVIEW-BACKEND.json')=={'containerId':external['containerId'],'owner':owner},'C2_REMOTE_BACKEND_CONTAINER'
 resource_home(e,owner)
 with P.receipt_view(e,stage_parent,'containers/resource-browser/gate/')as folder:
  from rc1_gate import verify_ui
  ui=verify_ui(folder,owner)
 union=X.union(proof);rc1=X.compose(proof,ui,union,source,owner,execution,e.files['evidence/containers/resource-browser/gate/rc1-ui-index.json']['sha256'])
 assert verdict['current495']==union and verdict['RC1']==rc1,'C2_REMOTE_RECOMPUTED_FULL_RC1_495'
 return {'status':'PASS_C2_SEALED_COMPLETION_READBACK','current495':union,'members':e.receipt['members'],
   'resourceOrigin':rc1['resourceOrigin'],'originalCI52171449457':'FAILURE_PRESERVED','all495Fresh':False,
   'newLinuxVerdictRequiresOriginalCurrentFinalAndProviderSuccess':True}

def resource_home(e,owner):
 base='containers/resource-browser/';home=e.j(base+'HOME-RUNTIME.json');transport=e.j(base+'TRANSPORT-RESULT.json');ctx=e.j(base+'CONTEXT.json')
 assert home['context']==transport['context']==ctx and ctx['owner']==owner and ctx['phase']=='resource-browser'and ctx['role']=='browser'and ctx['case']['id']=='r2-first-preview-10000-reg50000','C2_REMOTE_RESOURCE_HOME_CONTEXT'
 assert home['status']==transport['status']=='PASS'and type(home['childExitCode'])is int and home['childExitCode']==0 and type(transport['nativeExitCode'])is int and transport['nativeExitCode']==0 and home['runtimeRemoved']is True and home['cleanupErrors']==[]and home['defaultHomeModified']is False,'C2_REMOTE_RESOURCE_HOME_EXIT_CLEANUP'
 expected=['/execution/r2_runtime.py','--phase','resource-browser','--output','/evidence/gate']
 assert home['command']==expected and transport['nativeScript']==expected[0]and transport['nativeArgs']==expected[1:]and home['scriptSHA256']==C.sha(P.H/'adapters/resource_browser_home.py'),'C2_REMOTE_RESOURCE_HOME_COMMAND'
 assert home['uid']==home['gid']==home['home']['uid']==home['home']['gid']==10001 and home['home']['mode']=='0o700'and home['changedKeys']==['HOME','TEMP','TMP','TMPDIR'],'C2_REMOTE_RESOURCE_HOME_PRIVATE_UID'
 assert home['writeProofs']and all(r['status']=='PASS'for r in home['writeProofs'])and home['crashpadWrite']['status']=='PASS','C2_REMOTE_RESOURCE_HOME_WRITES'
 source=owner['source']|{'files':1496,'identitySHA256':P.policy()['sourceIdentitySHA256']};assert e.j(base+'SOURCE-BEFORE.json')==e.j(base+'SOURCE-AFTER.json')==source,'C2_REMOTE_RESOURCE_HOME_SOURCE'
 tree=ast.parse((P.H/'adapters/resource_browser_home.py').read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('check','roles')];keys=next(ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='KEYS'for t in n.targets));ns={'re':re,'KEYS':keys}
 exec(compile(ast.Module(body=nodes,type_ignores=[]),'unchanged-resource-HOME-roles','exec'),ns)
 rows=[json.loads(line)for line in e.raw['evidence/'+base+'HOME-PROCESSES.jsonl'].decode().splitlines()]
 assert rows and all(type(r['observedAt'])in(int,float)and home['startedAt']<=r['observedAt']<=home['finishedAt']for r in rows),'C2_REMOTE_RESOURCE_HOME_OBSERVATIONS'
 actual=ns['roles']([r['process']for r in rows],home['home']['path'],wrapper_pid=home['wrapperPID'],environment=home['environment']);assert all(actual.values())and actual==home['effectiveInheritance'],'C2_REMOTE_RESOURCE_HOME_PID_ENV'
 return {'status':'PASS_EXACT_FRESH_RESOURCE_HOME'}
