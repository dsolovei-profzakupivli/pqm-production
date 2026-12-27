"""The browser phase executes only the one owner-approved fresh T1 instance."""
from pathlib import Path,PurePosixPath
import ast,re
import r2_runtime as R
from c1_completion import T1_ID
H=Path(__file__).resolve().parent
def verify(folder,owner):
 from t1_receipt import linux
 folder=Path(folder);d=R.load(folder/'native/t1-history/results.json');ident=R.load(H/'source-identity.json');hashes={r['path']:r['sha256']for r in ident['productEntries']+ident['validationEntries']}
 proof=R.CFG['frozenSource']|{'files':1496,'identitySHA256':R.CFG['sourceIdentitySHA256']}
 assert R.load(folder/'NATIVE-INDEX.json')==[{'name':'t1-history','path':'native/t1-history','kind':'F21_CURRENT_PRACTICAL_ACCESS_V1','mode':'sandbox','required':[T1_ID]}],'T1_EXACT_CHILD_INVENTORY'
 process=R.load(folder/'launch/t1-history/PROCESS.json');assert process['argv']==['/execution/adapters/t1_browser.py','/evidence/gate/native/t1-history']and type(process['exitCode'])is int and process['exitCode']==0 and process['source']==R.CFG['frozenSource'],'T1_ACTUAL_CHILD_DISPATCH'
 assert R.load(folder/'SOURCE-PRE.json')==R.load(folder/'SOURCE-POST.json')==proof,'T1_PHASE_SOURCE_PRE_POST'
 from v332_execution import verify_child_context
 backend=folder/'native/t1-history/backend';verify_child_context(backend,'browser',owner)
 launch=R.load(backend/'LAUNCH-CONTEXT.json');assert PurePosixPath(launch['base'])==PurePosixPath('/evidence/gate/native/t1-history/backend'),'T1_BACKEND_EXACT_CONTEXT_PATH'
 owned=R.load(backend/'OWNER.json');assert owned['synthetic']is True and owned['runtimeRemoved']is True and owned['source']=='/candidate','T1_BACKEND_OWNED_REMOVED'
 result=linux(d,owner,hashes,proof);assert R.load(folder/'native/t1-history/T1-CURRENT-REQUIREMENT.json')==result,'T1_TYPED_RECEIPT_CHANGED_OR_MISSING'
 return result

def verify_home(folder,owner,*,read_text=None):
 folder=Path(folder);home=R.load(folder/'HOME-RUNTIME.json');transport=R.load(folder/'TRANSPORT-RESULT.json');context=R.load(folder/'CONTEXT.json');phase=folder.name
 assert phase in('browser','browser-extra','browser-parent')and context==home['context']==transport['context']and context['owner']==owner and context['phase']==phase and context['role']=='browser'and context['case']['id']=='r2-browser','C1_FRESH_HOME_OWNER_CONTEXT'
 assert home['status']==transport['status']=='PASS'and type(home['childExitCode'])is int and home['childExitCode']==0 and type(transport['nativeExitCode'])is int and transport['nativeExitCode']==0 and not home['cleanupErrors']and home['runtimeRemoved']is True and home['defaultHomeModified']is False,'C1_FRESH_HOME_EXIT_CLEANUP'
 expected=['/execution/r2_runtime.py','--phase',phase,'--output','/evidence/gate'];assert home['command']==expected and transport['nativeScript']==expected[0]and transport['nativeArgs']==expected[1:]and home['scriptSHA256']==R.sha(H/'adapters/browser_home.py'),'C1_FRESH_HOME_COMMAND'
 assert home['uid']==home['gid']==10001 and home['home']['uid']==home['home']['gid']==10001 and home['home']['mode']=='0o700'and home['changedKeys']==['HOME','TEMP','TMP','TMPDIR'],'C1_FRESH_HOME_BOUNDARY'
 assert home['writeProofs']and all(r['status']=='PASS'for r in home['writeProofs'])and home['crashpadWrite']['status']=='PASS','C1_FRESH_HOME_WRITES'
 proof=R.CFG['frozenSource']|{'files':1496,'identitySHA256':R.CFG['sourceIdentitySHA256']};assert R.load(folder/'SOURCE-BEFORE.json')==R.load(folder/'SOURCE-AFTER.json')==proof,'C1_FRESH_HOME_SOURCE'
 tree=ast.parse((H/'adapters/browser_home.py').read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('roles','check')];keys=next(ast.literal_eval(n.value)for n in tree.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='KEYS'for t in n.targets));ns={'re':re,'KEYS':keys};exec(compile(ast.Module(body=nodes,type_ignores=[]),'unchanged-browser-HOME-roles','exec'),ns)
 text=(folder/'HOME-PROCESSES.jsonl').read_text()if read_text is None else read_text(folder/'HOME-PROCESSES.jsonl')
 rows=[R.json.loads(line)for line in text.splitlines()];assert rows and all(type(r['observedAt'])in(int,float)and home['startedAt']<=r['observedAt']<=home['finishedAt']for r in rows),'C1_FRESH_HOME_OBSERVATION_TIME'
 result=ns['roles']([r['process']for r in rows],home['home']['path'],wrapper_pid=home['wrapperPID'],environment=home['environment']);assert all(result.values())and result==home['effectiveInheritance'],'C1_FRESH_HOME_PID_ENV'
 return {'status':'PASS_CURRENT_PRIVATE_HOME','owner':owner,'phase':phase}
def run(out):
 out=Path(out);R.prepare_home();native=out/'native/t1-history'
 R.command([H/'adapters/t1_browser.py',native],out/'launch/t1-history',900)
 # The target retains original RESULT schema; results.json is the exact same bytes.
 (native/'results.json').write_bytes((native/'RESULT.json').read_bytes())
 R.save(out/'NATIVE-INDEX.json',[{'name':'t1-history','path':'native/t1-history','kind':'F21_CURRENT_PRACTICAL_ACCESS_V1','mode':'sandbox','required':[T1_ID]}])
 from t1_receipt import linux
 ident=R.load(H/'source-identity.json');hashes={r['path']:r['sha256']for r in ident['productEntries']+ident['validationEntries']};result=linux(R.load(native/'results.json'),R.load('/work/OWNER.json'),hashes,R.source());R.save(native/'T1-CURRENT-REQUIREMENT.json',result)
 return [T1_ID]
