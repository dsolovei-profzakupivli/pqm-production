"""B0: read exactly the owner-accepted closed native scope, never partial ordinary results."""
from pathlib import Path
import ast,hashlib,json,os,subprocess,tarfile,time,types,zipfile
H=Path(__file__).resolve().parent
def load(p):return json.loads(Path(p).read_bytes())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def assess(native,final,metadata,final_metadata,run,*,native_host=None):
 policy=load(H/'f03-policy.json');b=policy['B0'];owner={'run':str(b['originalRun']),'attempt':'1','ciSHA':b['CIsha'],'ciTree':b['CItree'],'image':load(H/'contract.json')['image']['image'],'source':policy['frozenSource']}
 assert run['id']==b['originalRun']and run['run_attempt']==1 and run['status']=='completed'and run['conclusion']=='failure'and run['head_sha']==b['CIsha']and run['head_commit']['tree_id']==b['CItree'],'EXACT_ORIGINAL_RUN_FAILURE_PRESERVED'
 for path,meta,id,digest in[(native,metadata,b['acceptedNativeArtifact'],b['nativeZIP_SHA256']),(final,final_metadata,b['acceptedNativeFinalArtifact'],b['nativeFinalZIP_SHA256'])]:
  assert sha(path)==digest and meta['id']==id and meta['digest']=='sha256:'+digest and meta['expired']is False,'EXACT_B0_PROVIDER_ZIP'
  assert meta['workflow_run']['id']==b['originalRun']and meta['workflow_run']['head_sha']==b['CIsha'],'B0_ORIGINAL_OWNER'
 host=Path(native_host)if native_host is not None else H.parent/'v332-r5-native-background-diagnostic/host.py';assert sha(host)==policy['nativeHostSHA256'],'PINNED_NATIVE_ARCHIVE_READER'
 node=next(n for n in ast.parse(host.read_bytes()).body if isinstance(n,ast.FunctionDef)and n.name=='archive_readback')
 ns={'Path':Path,'hashlib':hashlib,'json':json,'tarfile':types.SimpleNamespace(open=lambda stream,mode:tarfile.open(fileobj=stream,mode='r|gz'))};exec(compile(ast.Module(body=[node],type_ignores=[]),str(host),'exec'),ns)
 with zipfile.ZipFile(native)as z:
  assert set(z.namelist())=={'evidence.tar.gz','evidence.tar.gz.sha256','EXPORT-RECEIPT.json','UPLOADER-READBACK.json'}and len(z.namelist())==4
  receipt=json.loads(z.read('EXPORT-RECEIPT.json'));uploader=json.loads(z.read('UPLOADER-READBACK.json'));digest=hashlib.sha256()
  with z.open('evidence.tar.gz')as stream:
   for data in iter(lambda:stream.read(1048576),b''):digest.update(data)
  assert digest.hexdigest()==receipt['archiveSHA256']==uploader['archiveSHA256']and receipt['owner']==uploader['owner']==owner
  assert z.read('evidence.tar.gz.sha256').decode().split()==[digest.hexdigest(),'evidence.tar.gz']
  with z.open('evidence.tar.gz')as stream:proof=ns['archive_readback'](stream,owner)
  assert proof==receipt['nativeSeal']==uploader['nativeSeal']and proof['manifestSHA256']==b['nativeManifestSHA256']and proof['sealSHA256']==b['nativeSealSHA256']and proof['collection']=='COMPLETE'
  assert uploader['status']=='PASS'and uploader['actualUnprivilegedRead']is True
 with zipfile.ZipFile(final)as z:
  assert z.namelist()==['FINAL.json'];f=json.loads(z.read('FINAL.json'))
 assert f['owner']==owner and type(f['exitCode'])is int and f['exitCode']==0 and f['executionStatus']=='complete'and f['collectionStatus']=='COMPLETE'and not f['errors']
 assert len(f['stepOutcomes'])==6 and all(x=='success'for x in f['stepOutcomes'].values())and str(f['artifactID'])==str(b['acceptedNativeArtifact'])and f['artifactDigest']==b['nativeZIP_SHA256']
 return {'kind':'PRIOR_ACCEPTED_CLOSED_BACKGROUND_SCOPE','originalOwner':owner,'originalCI':'FAILURE','originalNativeFinal':f,'nativeSeal':proof,'currentNativeExecutionClaimed':False,'ordinaryCurrentResultsImported':0,'source':policy['frozenSource']}
def read(root,*,fetch=False):
 import r2_host as S
 root=Path(root);S.owned(root);folder=root/'prior/closed-background';b=load(H/'f03-policy.json')['B0'];api='repos/'+S.CFG['repository']
 def get(route):return json.loads(S.NATIVE_RUN(['gh','api','--method','GET',route],capture_output=True,check=True).stdout)
 if fetch:
  folder.mkdir(parents=True,mode=0o700,exist_ok=False);run=get(api+'/actions/runs/'+str(b['originalRun']));metadata=[]
  for name,id in [('native',b['acceptedNativeArtifact']),('final',b['acceptedNativeFinalArtifact'])]:
   meta=get(api+'/actions/artifacts/'+str(id));save(folder/(name+'-metadata.json'),meta);metadata.append(meta)
   with(folder/(name+'.zip')).open('xb')as out:S.NATIVE_RUN(['gh','api','--method','GET',api+'/actions/artifacts/'+str(id)+'/zip'],stdout=out,stderr=subprocess.PIPE,check=True)
   (folder/(name+'.zip')).chmod(0o444)
  save(folder/'run.json',run)
 result=assess(folder/'native.zip',folder/'final.zip',load(folder/'native-metadata.json'),load(folder/'final-metadata.json'),load(folder/'run.json'))
 result.update(currentOwner=S.current(root),policySHA256=sha(H/'f03-policy.json'),nativeZIP_SHA256=sha(folder/'native.zip'),nativeFinalZIP_SHA256=sha(folder/'final.zip'),providerMetadata={'run':load(folder/'run.json'),'native':load(folder/'native-metadata.json'),'final':load(folder/'final-metadata.json')})
 if fetch:
  result['freshFullProviderReadback']={'performed':True,'observedAt':time.time(),'networkReads':5,'downloadedBothFullArchives':True};S.save(root/'evidence/BACKGROUND-POSITIVE.json',result)
 else:
  prior=load(root/'evidence/BACKGROUND-POSITIVE.json');fresh=prior['freshFullProviderReadback'];assert fresh['performed']is True and fresh['downloadedBothFullArchives']is True and type(fresh['observedAt'])is float
  assert {k:v for k,v in prior.items()if k!='freshFullProviderReadback'}==result,'B0_RECEIPT_OR_OWNER_DRIFT';result=prior
 return result
