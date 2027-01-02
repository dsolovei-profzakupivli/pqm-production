"""Post-CI closed two-lane union. No network, test execution or automatic Release GO."""
from pathlib import Path
import argparse,json,hashlib
from completion_archive import Archive
from v334_reg08_common import H,load,sha
def packets(log,status):
 found=[]
 for line in Path(log).read_text(encoding='utf8').splitlines():
  at=line.find('{')
  if at<0:continue
  try:r=json.loads(line[at:])
  except (ValueError,TypeError):continue
  if isinstance(r,dict)and r.get('status')==status:found.append(r)
 return found
def verify(q,run,jobs,lanes):
 assert run['head_sha']==q['proposedCommit'] and run['head_commit']['tree_id']==q['proposedTree']and run['head_branch']==q['branch'],'UNION_EXACT_COMMIT_TREE_BRANCH'
 assert run['status']=='completed'and run['conclusion']=='success'and type(run['run_attempt'])is int and run['run_attempt']==1,'UNION_ORIGINAL_CI_SUCCESS'
 assert run['event']=='push'and run['workflow_id']==q['workflowID'],'UNION_ORIGINAL_PUSH_WORKFLOW'
 assert set(lanes)=={'release-current','reg0814'} and len(jobs['jobs'])==2,'UNION_EXACT_TWO_LANES'
 out={};owners=[]
 for lane,input in lanes.items():
  job=next(j for j in jobs['jobs']if j['name']=='V33.4 '+lane);assert job['conclusion']=='success'and job['status']=='completed'
  workflow=load(H.parent.parent/'.github/workflows/release-checks.yml');expected=[s['name']for s in workflow['jobs'][lane]['steps']]
  actual=[s for s in job['steps'] if s['name']in expected];assert [s['name']for s in actual]==expected and all(s['conclusion']=='success'for s in actual),'UNION_ALL_REQUIRED_STEPS'
  meta=load(input['metadata']);a=Archive(input['archive'],meta,run);owner=a.receipt['owner'];owners.append(owner)
  assert owner['lane']==lane and owner['run']==str(run['id'])and owner['attempt']=='1'and owner['ciSHA']==q['proposedCommit']and owner['ciTree']==q['proposedTree']and owner['source']==q['source']and owner['image']==q['image']['image']
  assert meta['name']=='pqm-v334-'+lane+'-'+str(run['id'])+'-1'and a.receipt['status']=='PASS'
  original=packets(input['log'],'PASS_ACTUAL_POSTUPLOAD_FINAL');remote=packets(input['log'],'PASS_INDEPENDENT_PROVIDER_COMPLETE_SEMANTIC_READBACK')
  assert len(original)==len(remote)==1,'UNION_EXACT_ORIGINAL_FINAL_REMOTE'
  final,readback=original[0],remote[0]
  assert final['moduleSHA256']==sha(H/'r2_host.py')and type(final['uid'])is int and final['uid']==0
  assert str(final['artifactId'])==str(meta['id'])and final['artifactDigest']==meta['digest']and final['receipt']==a.receipt and final['verdict']['owner']==owner
  assert readback['owner']==owner and readback['lane']==lane and readback['artifact']==meta['id']and readback['artifactDigest']==meta['digest']and readback['manifestSHA256']==a.receipt['manifestSHA256']and readback['executionSHA256']==q['executionManifestSHA256']and readback['moduleSHA256']==sha(H/'v334_remote.py')
  assert readback['members']==len(a.files)==a.receipt['members']+2,'UNION_REMOTE_COMPLETE_MEMBER_COUNT'
  assert readback['originalEvidenceChanged']is False and readback['newTestsExecuted']==0 and readback['semanticVerdict']==final['verdict'],'UNION_COMPLETE_SEMANTIC_BINDING'
  proof=q['source']|{'files':1519,'identitySHA256':q['sourceIdentitySHA256']};assert a.j('SOURCE-PRE.json')==readback['source']==proof
  post=a.j('containers/postidentity/gate/SOURCE-INVENTORY.json');identity=load(H/'source-identity.json');assert post==[{'path':r['path'],'sha256':r['sha256'],'uid':0,'mode':'0o555'if r['mode']=='100755'else'0o444'}for r in identity['productEntries']+identity['validationEntries']],'UNION_POSTIDENTITY1519'
  assert a.j('PREUPLOAD-VERDICT.json')==final['verdict']
  if lane=='reg0814':
   prefix='containers/reg0814/gate/';index=a.j(prefix+'REG08-INDEX.json');source=proof
   from v334_docx_guard import verify_receipt as docx_receipt
   name=prefix+'owned-docx-guard/RESULT.json'
   receipt=docx_receipt(a.j(name),a.j(prefix+'owned-docx-guard/launch/PROCESS.json'),a.files['evidence/'+name]['sha256'],owner,q['executionManifestSHA256'],source)
   process_identity=a.j(name)['binding'];observer=a.j('containers/reg0814/HOME-RUNTIME.json')['controllerPID']
   assert process_identity['PPID']==observer and process_identity['PID']!=observer,'UNION_DOCX_GUARD_ACTUAL_OBSERVER_CHILD'
   from v334_edr_performance import archive_verify
   edr=archive_verify(a,prefix,owner,q['executionManifestSHA256'],proof,'supplement')
   assert index['EDRPerformanceSupplement']==edr==final['verdict']['REG0814']['EDRPerformanceSupplement'],'UNION_MANDATORY_EDR_SUPPLEMENT'
   assert index['ownedDOCXGuard']==receipt,'UNION_MANDATORY_DOCX_GUARD'
   from v334_historical_amcu import verify_mode_packet,VERSION
   amcu=[]
   for mode in ('production','sandbox'):
    base=prefix+'historical-amcu-'+mode+'/';packet=a.j(base+'RESULT.json')
    verify_mode_packet(packet,a.j(base+'launch/PROCESS.json'),a.j(base+'CLEANUP.json'),owner,q['executionManifestSHA256'],source,mode)
    amcu.append({'mode':mode,'path':'historical-amcu-'+mode+'/RESULT.json','sha256':a.files['evidence/'+base+'RESULT.json']['sha256'],'methods':6,'scope':VERSION})
   assert index['historicalAMCU']==amcu,'UNION_MANDATORY_AMCU_ROLES'
  if lane=='release-current':
   from v334_edr_performance import archive_verify
   assert archive_verify(a,'containers/resource-flow/gate/edr-performance/',owner,q['executionManifestSHA256'],proof,'benchmark')==final['verdict']['EDRPerformance'],'UNION_MANDATORY_EDR_RAW_SAMPLES'
  out[lane]={'status':'SCOPED_PASS_ACTUAL_ORIGINAL_AND_REMOTE','artifact':meta['id'],'digest':meta['digest'],'manifestSHA256':a.receipt['manifestSHA256'],'members':a.receipt['members'],'owner':owner}
 assert {k:v for k,v in owners[0].items()if k!='lane'}=={k:v for k,v in owners[1].items()if k!='lane'},'UNION_FOREIGN_RUN_OR_SOURCE'
 return {'status':'SCOPED_GO_EXACT_TWO_LANE_LINUX_ONLY','run':run['id'],'commit':q['proposedCommit'],'tree':q['proposedTree'],'source':q['source'],'lanes':out,'ReleaseGO':False,'deploymentAuthorized':False,'priorLinuxPASSAutomaticallyTransferred':False}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--proposal',required=True);p.add_argument('--run',required=True);p.add_argument('--jobs',required=True);p.add_argument('--inputs',required=True);p.add_argument('--output',required=True);a=p.parse_args()
 result=verify(load(a.proposal),load(a.run),load(a.jobs),load(a.inputs));output=Path(a.output);assert not output.exists();output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
