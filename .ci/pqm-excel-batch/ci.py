from pathlib import Path
import argparse,datetime,hashlib,json,os,re,sqlite3,subprocess,sys,time,traceback,uuid,shutil
import evidence
import portable
HERE=Path(__file__).resolve().parent
def git(root,*args):return subprocess.check_output(['git','-C',str(root),*args],text=True).strip()
def verify_checkout(root,env,sha):
 if not re.fullmatch('[0-9a-f]{40}',sha):raise ValueError('Full product commit SHA required')
 p=portable.verify_product(root,env)
 if git(root,'rev-parse','HEAD')!=sha or git(root,'rev-parse','HEAD^{tree}')!=p['tree']:raise ValueError('Checkout identity differs')
 subprocess.run(['git','-C',str(root),'diff','--exit-code','HEAD'],check=True)
 m=json.loads((HERE/'manifests'/f'{env}.json').read_bytes())['files'];entries=subprocess.check_output(['git','-C',str(root),'ls-tree','-rz','--full-tree','HEAD']).split(b'\0');found={}
 for item in entries:
  if item:
   metadata,name=item.split(b'\t',1);mode,kind,oid=metadata.decode().split();assert kind=='blob';found[name.decode()]=(mode,oid)
 if found!={n:(x['mode'],x['gitBlob'])for n,x in m.items()}:raise ValueError('Tracked modes/blobs differ')
 if(root/'.ci/pqm-excel-batch').exists():raise ValueError('CI-only payload present in product checkout')
 return {'environment':env,'testedCandidateSHA':sha,'testedProductTree':p['tree'],'files':len(found),'CIOnlyHead':os.environ.get('GITHUB_SHA'),'checkout':str(root),'parents':git(root,'show','-s','--format=%P','HEAD').split(),'trackedBytesModesVerified':True}
def gate_evidence(env,text,exit_code):
 if exit_code:raise ValueError('Native Gate failed')
 if env=='sandbox':
  expected=json.loads((HERE/'sandbox-46.json').read_bytes());matched=0;nested=[]
  for line in text.splitlines():
   if not line.startswith('DOCKER GATE: synthetic check '):continue
   if matched<len(expected['markers'])and line==expected['markers'][matched]:matched+=1
   else:
    if matched!=35 or line!=expected['markers'][0]:raise ValueError('Unexpected Gate marker order')
    nested.append(line)
  footers=[line for line in text.splitlines()if line.startswith('DOCKER GATE V32.9:')]
  if matched!=45 or not footers or any(line!=expected['footer']for line in footers):raise ValueError('All 46 mandatory commands not evidenced')
  return {'status':'PASS','commands':[{'number':j+1,'command':c,'status':'PASS'}for j,c in enumerate(expected['commands'])],'matchedTopLevelMarkers':matched,'nestedMarkers':nested}
 footer=[l.split('=',1)[1]for l in text.splitlines()if l.startswith('PRODUCTION_V329_PREDEPLOY=')]
 if not footer:raise ValueError('Production native footer absent')
 value=json.loads(footer[-1])
 if type(value.get('PASS'))is not int or type(value.get('FAIL'))is not int or value['FAIL']or value['PASS']<41 or any(json.loads(v)!=value for v in footer):raise ValueError('Incomplete Production Gate')
 return {'status':'PASS','nativeFooter':value}
coverage=evidence.coverage
def command_provenance(out,environment,name):
 before=evidence.load(out/'identity-before/checkout.json');product=portable.verify_inputs()['environments'][environment]
 evidence.need(before['environment']==environment and before['testedProductTree']==product['tree'] and before['testedCandidateSHA']==os.environ.get('PQM_TESTED_SHA') and before['CIOnlyHead']==os.environ.get('GITHUB_SHA'),'command/checkout binding differs')
 kind='container'if name in evidence.IMAGE_COMMANDS else'host';image=None
 if kind=='container':
  image=(out/'image-id.txt').read_text().strip();observed=subprocess.check_output(['docker','image','inspect','pqm-ci:tested','--format','{{.Id}}'],text=True).strip()
  evidence.need(observed==image,'image changed before command')
 context={'PQM_EXECUTION_ID':str(uuid.uuid4()),'PQM_IMAGE_ID':image or ''}
 with __import__('unittest.mock',fromlist=['patch']).patch.dict(os.environ,context):p=evidence.provenance(environment,product,kind,'/app'if kind=='container'else before['checkout'],command=name)
 return p,context,image
def attest(out,name,provenance,files):
 portable.dump(out/'attestations'/f'{name}.json',{'provenance':provenance,'files':{p.relative_to(out).as_posix():{'bytes':p.stat().st_size,'sha256':portable.sha(p.read_bytes())}for p in sorted(set(files))if p.is_file()}})
def output_files(out,name):
 if name in evidence.GROUPS or name in ['sql','browser41']:return list((out/name).rglob('*'))
 if name=='runtime':return [out/'image-runtime.json']
 if name=='native':return [out/'historical-delivery.json']if(out/'historical-delivery.json').is_file()else[]
 if name=='build':return [out/'image-id.txt',out/'image-inspect.json']
 if name=='browser-setup':return [out/n for n in ['browser-node-runtime.json','browser-python-runtime.json','browser-python-packages.txt','chromium-version.txt']]
 return []
def aggregate(out,environment):
 steps=json.loads(os.environ['PQM_STEP_OUTCOMES']);required=['seed','service','product','identity','build','runtime','native','gateproof','node','setup','accessor49','excel57','independent7','parallel2','sql','browser41','postidentity','collect']
 if environment=='production':required+=['documents','classification','amcu','contrast','oauth','daily','delivered']
 errors=[n+':'+steps.get(n,{}).get('outcome','NOT_RUN')for n in required if steps.get(n,{}).get('outcome')!='success'];validated=None
 try:
  validated=evidence.validate_bundle(out,environment,gate_evidence);portable.dump(out/'coverage.json',validated['coverage'])
 except Exception as exc:errors.append(repr(exc));(out/'coverage.json').unlink(missing_ok=True)
 portable.dump(out/'summary.json',{'status':'FAIL'if errors else'PASS','environment':environment,'errors':errors,'stepOutcomes':steps,'testedSHA':os.environ.get('PQM_TESTED_SHA'),'testedProductTree':evidence.policies(environment)[0]['environments'][environment]['tree'],'CIOnlyHead':os.environ.get('GITHUB_SHA'),'validatedEvidence':validated,'deploymentAllowed':False})
 return 1 if errors else 0
def main():
 argv=sys.argv[1:];tail=[]
 if '--'in argv:j=argv.index('--');argv,tail=argv[:j],argv[j+1:]
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['checkout','runtime','exec','gate','aggregate','seal','collect','bind']);p.add_argument('--root',type=Path);p.add_argument('--environment',choices=['sandbox','production']);p.add_argument('--sha');p.add_argument('--out',type=Path,required=True);p.add_argument('--name');a=p.parse_args(argv);a.command=tail;out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
 if a.mode=='checkout':portable.dump(out/'checkout.json',verify_checkout(a.root.resolve(),a.environment,a.sha));return 0
 if a.mode=='runtime':
  if(a.root/'.ci/pqm-excel-batch').exists():raise ValueError('CI-only payload included in product image')
  product=portable.verify_product(a.root,a.environment);facts={'provenance':evidence.provenance(a.environment,product,'container',a.root,command='runtime'),'platform':sys.platform,'productTree':product['tree'],'python':sys.version,'sqlite':sqlite3.sqlite_version,'sqliteSourceID':sqlite3.connect(':memory:').execute('SELECT sqlite_source_id()').fetchone()[0],'node':subprocess.check_output(['node','--version'],text=True).strip(),'pip':subprocess.check_output([sys.executable,'-m','pip','freeze'],text=True).splitlines(),'EDSLockSHA256':portable.sha((a.root/'tools/prozorro_eds_adapter/pnpm-lock.yaml').read_bytes()),'CIOnlyMaterialInImage':(a.root/'.ci/pqm-excel-batch').exists()}
  portable.dump(out/'image-runtime.json',facts);print('RUNTIME_FACTS='+json.dumps(facts,sort_keys=True),flush=True);return 0
 if a.mode=='exec':
  cmd=a.command[1:]if a.command[:1]==['--']else a.command;start=time.monotonic();code=127;error=None;prov=None;image=None;after=None;child={}
  if not a.name or not re.fullmatch('[a-z0-9-]+',a.name):raise ValueError('Safe command name required')
  try:
   prov,context,image=command_provenance(out,a.environment,a.name);child=dict(os.environ,**context)
   if a.name in evidence.policies(a.environment)[2]['commands']:
    before=evidence.load(out/'identity-before/checkout.json');anchor={'checkout':before['checkout'],'testedCandidateSHA':before['testedCandidateSHA'],'CIOnlyHead':before['CIOnlyHead'],'productTree':before['testedProductTree'],'imageID':image};evidence.validate_command({'name':a.name,'command':cmd,'provenance':prov,'workingDirectory':str(a.root.resolve()),'environmentBindings':{k:child.get(k)for k in evidence.command_environment_keys()}},a.name,a.environment,anchor,out)
   with(out/(a.name+'.log')).open('wb')as log:
    proc=subprocess.Popen(cmd,cwd=a.root,env=child,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    for chunk in iter(lambda:proc.stdout.read1(8192),b''):log.write(chunk);log.flush();sys.stdout.buffer.write(chunk);sys.stdout.buffer.flush()
    code=proc.wait()
   if image:
    after=subprocess.check_output(['docker','image','inspect','pqm-ci:tested','--format','{{.Id}}'],text=True).strip();evidence.need(after==image,'image changed during command')
  except BaseException as exc:error=repr(exc);code=code or 1;traceback.print_exc()
  finally:
   portable.dump(out/'exits'/f'{a.name}.json',{'command':cmd,'exitCode':code,'error':error,'seconds':time.monotonic()-start,'name':a.name,'workingDirectory':str(a.root.resolve())if a.root else str(Path.cwd()),'environmentBindings':{k:child.get(k)for k in evidence.command_environment_keys()},'provenance':prov,'observedImageID':image,'imageIDAfter':after})
   attest(out,a.name,prov,[out/(a.name+'.log')]+output_files(out,a.name))
  return code
 if a.mode=='gate':
  state=json.loads((out/'exits/native.json').read_bytes());proof=gate_evidence(a.environment,(out/'native.log').read_text(errors='replace'),state['exitCode']);portable.dump(out/'native-gate-proof.json',dict(proof,provenance=state['provenance']));return 0
 if a.mode=='bind':
  evidence.need(a.name in ['build','browser-setup'],'unsupported output binding');state=evidence.load(out/'exits'/f'{a.name}.json');evidence.need(state['exitCode']==0 and state['error']is None,'cannot bind failed execution');attest(out,a.name,state['provenance'],[out/(a.name+'.log')]+output_files(out,a.name));return 0
 if a.mode=='collect':
  for name in ['pqm-production-v329-browser','pqm-production-ui001','pqm-production-ui002','pqm-production-mvs','pqm-production-classification']:
   source=Path(os.environ['RUNNER_TEMP'])/name
   if source.is_dir():shutil.copytree(source,out/'native-artifacts'/name,dirs_exist_ok=True)
  for command in ['documents','classification']:
   record=out/'exits'/f'{command}.json'
   if record.is_file():
    state=evidence.load(record);files=[out/(command+'.log')]+list((out/'native-artifacts').rglob('*'));attest(out,command,state.get('provenance'),files)
  return 0
 if a.mode=='aggregate':return aggregate(out,a.environment)
 if a.mode=='seal':
  code=0;summary=evidence.load(out/'summary.json')if(out/'summary.json').is_file()else {'status':'NOT_RUN','errors':[]}
  if summary.get('status')=='PASS':
   try:evidence.validate_bundle(out,a.environment,gate_evidence)
   except Exception as exc:summary.update(status='FAIL',errors=summary.get('errors',[])+['seal revalidation: '+repr(exc)]);portable.dump(out/'summary.json',summary);code=1
  files={p.relative_to(out).as_posix():{'sha256':portable.sha(p.read_bytes()),'bytes':p.stat().st_size}for p in sorted(out.rglob('*'))if p.is_file()and p not in [out/'MANIFEST.json',out/'SEAL.sha256']}
  portable.dump(out/'MANIFEST.json',{'testedSHA':os.environ.get('PQM_TESTED_SHA'),'CIOnlyHead':os.environ.get('GITHUB_SHA'),'environment':a.environment,'acceptanceStatus':summary['status'],'runID':os.environ.get('GITHUB_RUN_ID'),'runAttempt':os.environ.get('GITHUB_RUN_ATTEMPT'),'files':files});(out/'SEAL.sha256').write_text(portable.sha((out/'MANIFEST.json').read_bytes())+'  MANIFEST.json\n');return code
 return 1
if __name__=='__main__':raise SystemExit(main())
