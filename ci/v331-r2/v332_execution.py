"""Addressed V33.2-R1 routing on the accepted execution/accounting mechanism."""
from pathlib import Path
from collections import Counter
import json,os,shutil,sys
import r2_runtime as R
from r2_job_context import transport_environment
H=Path(__file__).resolve().parent
def browser_environment(before,home):
 from r2_job_context import root_owner,browser_private_paths
 owner,parent=root_owner();assert parent['phase']in('browser','browser-extra','browser-parent')and parent['role']=='browser'and parent['case']['id']=='r2-browser','BROWSER_PARENT_CONTEXT'
 home,tmp=browser_private_paths(home,create=True)
 env=dict(before);env.update(HOME=str(home),TMPDIR=str(tmp),TMP=str(tmp),TEMP=str(tmp))
 assert {k:v for k,v in env.items()if k not in('HOME','TMPDIR','TMP','TEMP')}=={k:v for k,v in before.items()if k not in('HOME','TMPDIR','TMP','TEMP')},'BROWSER_UNRELATED_ENVIRONMENT'
 return env
def spec():return R.load(H/'native-spec.json')
def exact(d,ids,code=0):
 from validation.v330_gate_accounting_v3 import actual
 assert type(code)is int and code==0,'NATIVE_EXIT_NOT_INTEGER_ZERO'
 return actual(d,ids,code)
def bound(d,source):
 expected={p.relative_to(source).as_posix():R.sha(p)for p in source.rglob('*')if p.is_file()}
 assert d['sourceBinding']==expected,'NATIVE_SOURCE_BINDING_NOT_EXACT'
def checks(d,ids):
 key='fixtureExit'if 'fixtureExit'in d else'backendExit'
 assert d['status']=='PASS'and type(d[key])is int and d[key]==0,'BROWSER_NATIVE_FAILURE'
 assert not d.get('scriptErrors',[])and not d.get('pageErrors',[]),'BROWSER_SCRIPT_ERRORS'
 assert Counter(x['id']for x in d['checks'])==Counter(ids)and all(x['status']=='PASS'for x in d['checks']),'BROWSER_EXACT_OUTCOMES'
def matrix(d,mode):
 expected=spec()['r1'][mode]
 assert d['status']=='PASS'and type(d['fixtureExit'])is int and d['fixtureExit']==0 and not d['scriptErrors'],'R1_BROWSER_NATIVE_FAILURE'
 assert Counter(x['id']for x in d['matrix'])==Counter(expected['matrix'])and all(x['PASS']is True for x in d['matrix']),'R1_MATRIX_EXACT'
 names=[x['module']+'-'+x['kind']+('-'+str(x['notice'])if x['kind']=='notice-transition'else'')for x in d['transitions']]
 assert names==expected['transitions']and all(x['PASS']is True for x in d['transitions']),'R1_TRANSITIONS_EXACT'
 assert [x['id']for x in d['dependent']]==expected['dependent']and all(x['status']=='PASS'for x in d['dependent']),'R1_DEPENDENT_EXACT'
def native_index(out,rows):R.save(out/'NATIVE-INDEX.json',rows)
def methods(out):
 home=R.prepare_home();rows=R.load(H/'method-routing.json');jobs=[];index=[]
 for mode in ('production','sandbox'):
  for group,ids in R.CFG['methodIDs'].items():
   route=[x for x in rows if x['mode']==mode and x['group']==group];assert [x['actualRuntimeID']for x in route]==ids
   target=out/'native'/(mode+'-'+group);target.mkdir(parents=True)
   env=transport_environment(target,'methods');env['PQM_R2_TEST_MODE']=mode
   R.command([H/'adapters/child.py',route[0]['script'],*route[0]['argvTail'],target/'results.json'],out/'launch'/(mode+'-'+group),180,env=env)
   d=R.load(target/'results.json');exact(d,ids);owner=R.load(target/'OWNER.json');assert owner['synthetic']is True and owner['runtimeRemoved']is True and owner['source']=='/candidate'
   binding={p.relative_to(R.C).as_posix():R.sha(p)for p in R.C.rglob('*')if p.is_file()}
   R.save(target/'process.json',{'status':'PASS','exitCode':0,'sourceBinding':binding,'route':route})
   R.save(out/(mode+'-'+group+'.json'),d);jobs.append((mode+'-'+group,ids,d,0,target));index.append({'name':mode+'-'+group,'path':'native/'+mode+'-'+group,'kind':'method','required':ids})
 R.command([H/'adapters/validate_contracts.py'],out/'launch/negative-controls',180)
 control=R.load(home/'evidence/CONTRACT-ACCOUNTING.json');assert len(control['actualResultControls'])==10 and all(x['rejected']for x in control['actualResultControls']);R.save(out/'negative-controls.json',control)
 assert sum(len(x[1])for x in jobs)==222;native_index(out,index);return jobs
def browser(out,phase):
 home=R.prepare_home();index=[];ids=[]
 for mode in ('production','sandbox'):
  scripts=['r1_browser']if phase=='browser'else['extra_browser','kpi_browser']if phase=='browser-extra'else['parent_browser']
  for script in scripts:
   if script=='r1_browser':
    native=home/'evidence'/('matrix-'+mode);args=[H/'adapters/r1_browser.py',mode,native,'all']
   else:
    prefix={'extra_browser':'extra-browser','kpi_browser':'kpi-browser','parent_browser':'browser'}[script];native=home/'evidence'/(prefix+'-'+mode+'-linux');args=[H/'adapters'/(script+'.py'),mode,'linux']
   R.command(args,out/'launch'/(script+'-'+mode),900 if script=='r1_browser'else 180)
   d=R.load(native/'results.json');bound(d,R.C)
   if script=='r1_browser':matrix(d,mode);required=spec()['r1PhaseIDs'][mode]
   else:required=spec()[script][mode];checks(d,required)
   dest='native/'+script+'-'+mode;shutil.copytree(native,out/dest)
   index.append({'name':script+'-'+mode,'path':dest,'kind':script,'mode':mode,'required':required})
   ids.extend(mode+'|'+script+'|'+x for x in required)
 native_index(out,index);assert ids==R.load(H/'phase-ids.json')[phase];return ids
def addressed(out,phase):
 if phase in ('browser-extra','browser-parent'):return browser(out,phase)
 home=R.prepare_home();index=[]
 if phase=='akvatinta':
  for mode in ('production','sandbox'):
   env=transport_environment(out/'jobs'/('akvatinta-'+mode),phase)
   R.command([H/'adapters/transport_child.py',H/'adapters/akvatinta.py',mode],out/'launch'/mode,180,env=env)
   native=home/'evidence'/('akvatinta-'+mode+'-a1');d=R.load(native/'results.json');exact(d,spec()['akvatinta']);bound(R.load(native/'process.json'),R.C)
   shutil.copytree(native,out/'native'/mode);index.append({'name':mode,'path':'native/'+mode,'kind':'akvatinta','mode':mode,'required':spec()['akvatinta']})
 elif phase in ('path-guards','startup'):
  for mode in (('production','sandbox')if phase=='startup'else('sandbox',)):
   name=phase+'-'+mode;target=out/'native'/name;target.mkdir(parents=True)
   env=transport_environment(target,phase);env['PQM_R2_TEST_MODE']=mode
   R.command([H/'adapters/transport_child.py',H/'adapters/addressed_guards.py',phase,target,mode],out/'launch'/mode,300,env=env)
   d=R.load(target/'results.json');exact(d,spec()[phase]);index.append({'name':name,'path':'native/'+name,'kind':'guard','required':spec()[phase]})
 else:raise AssertionError('UNBOUND_PHASE')
 native_index(out,index);return R.load(H/'phase-ids.json')[phase]
def verify_native(folder,phase,source):
 folder=Path(folder);rows=R.load(folder/'NATIVE-INDEX.json');expected=spec()['nativeNames'][phase]
 assert [x['name']for x in rows]==expected,'MISSING_REQUIRED_NATIVE_CHILD'
 if phase=='methods':
  control=R.load(folder/'negative-controls.json');assert len(control['actualResultControls'])==10 and all(x['rejected']is True for x in control['actualResultControls'])and control['mandatoryInstances']==222,'MISSING_ACCOUNTING_NEGATIVE_CONTROLS'
 for row in rows:
  relative=Path(row['path']);p=(folder/relative).resolve();assert not relative.is_absolute()and p.is_relative_to(folder.resolve())and not p.is_symlink(),'NATIVE_RECEIPT_PATH'
  d=R.load(p/'results.json')
  if row['kind']=='method':
   exact(d,R.CFG['methodIDs'][row['name'].split('-',1)[1]]);assert d==R.load(folder/(row['name']+'.json'));process=R.load(p/'process.json');assert process['status']=='PASS'and type(process['exitCode'])is int and process['exitCode']==0;bound(process,source)
   owner=R.load(p/'OWNER.json');assert owner['synthetic']is True and owner['runtimeRemoved']is True and owner['source']=='/candidate'
  elif row['kind']=='r1_browser':matrix(d,row['mode']);bound(d,source)
  elif row['kind']in ('extra_browser','kpi_browser','parent_browser'):checks(d,spec()[row['kind']][row['mode']]);bound(d,source)
  elif row['kind']=='akvatinta':exact(d,spec()['akvatinta']);bound(R.load(p/'process.json'),source)
  elif row['kind']=='guard':
   exact(d,spec()[phase]);proof=R.load(p/'GUARDS.json');assert proof['actualLinux']is True and proof['uid']==10001 and proof['sourceReadonly']is True
   if phase=='path-guards':
    trace=R.load(p/'classification.json');assert trace['status']=='PASS'and trace['completedModes']==['sandbox','production']and len(trace['cases'])==2
    assert all(x['csvWidths']==[8,10]and x['csvAllBytesUnchanged']is True and x['googleBoundaryCalls']==[]for x in trace['cases'])
    probes=R.load(p/'destination-probes.json');assert probes['actualLinuxConfirmation']is True and probes['actualOS'].startswith('linux')and probes['probes']and all(x['status']=='PASS'for x in probes['probes'])
   else:
    schema=R.load(p/'schema.json');assert schema['syntheticOnly']is True and schema['stockInitRepeated']is True and len(schema['actualSchema'])>100
  else:raise AssertionError('UNAPPROVED_NATIVE_KIND')
