"""Addressed filesystem/lifecycle tests. Real child processes and real links."""
import errno,json,os,shutil,subprocess,sys,tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from validation.v31_4 import gate_workspace as w,release_gate as gate,history as h


def historical_evidence(linux=None):
 if linux is None:linux=sys.platform.startswith('linux')
 identity=({'mode':'linux-unprivileged','uid':10001,'gid':10001,'resuid':[10001]*3,'resgid':[10001]*3,'groups':[],'no_new_privs':1,'root_restore_denied':{k:True for k in ('setuid','seteuid','setresuid','setgid','setgroups')},'cap_effective':'0000000000000000','cap_permitted':'0000000000000000','cap_ambient':'0000000000000000'} if linux else {'mode':'windows-control','uid':None,'gid':None,'root_restore_denied':{},'no_new_privs':None})
 trusted=h.source_contract()
 return {'version':h.EVIDENCE_VERSION,'token':'a'*32,'baseline':h.BASE,'baseline_tree':h.TREE,'archive_sha256':h.ARCHIVE_SHA,'exit':0,'status':'PASS','stage_removed':True,'source_unchanged':True,'files':trusted['files'],'hardlinks':trusted['hardlinks'],'same_device':True,'source_sha256':trusted['source_sha256'],'source_files':trusted['source_files'],'source_normalization':trusted['source_normalization'],'docker_excluded':trusted['docker_excluded'],'child':{'token':'a'*32,'identity':identity,'tests':list(h.TARGETS),'testsRun':3,'failures':0,'errors':0,'skipped':0}}

class WorkspaceTests(unittest.TestCase):
 def setUp(self):
  self.base=tempfile.TemporaryDirectory(prefix='v314-layout-',dir=os.environ.get('PQM_V311_TEMP',gate.ROOT));self.addCleanup(self.base.cleanup)
  self.root=Path(self.base.name)/'source';self.root.mkdir();(self.root/'source.txt').write_text('read-only source')
  other=Path('/dev/shm') if os.name!='nt' and Path('/dev/shm').is_dir() else None
  self.external=tempfile.TemporaryDirectory(prefix='v314-evidence-',dir=other);self.addCleanup(self.external.cleanup)
  self.proof={'status':'PASS','contract_sha256':'a'*64,'owned_files':0,'protected_baseline_files':0}
 def jobs(self,target,fail=None):
  result=[]
  for name in w.REQUIRED:
   machine=dict(zip(['id-impact','witness','dml'],w.MACHINE)).get(name)
   code="import os,json;from pathlib import Path;p=Path(os.environ['PQM_V314_OUTPUT']);print(os.environ['PQM_V311_TEMP']);print(p);"
   if machine:code+="(p/"+repr(machine)+").write_text('{}');"
   if name=='history':
    (target/'history-unit-input.tmp').write_text(h.MARKER+json.dumps(historical_evidence()),encoding='utf8')
    code+="print((p/'history-unit-input.tmp').read_text(encoding='utf8'));"
   if name==fail:code+='raise SystemExit(23)'
   result.append((name,['-c',code]))
  return result
 def run_gate(self,name='proof',fail=None):
  out=Path(self.external.name)/name
  result=w.execute(self.root,out,self.root,self.proof,['source.txt'],lambda target:self.jobs(target,fail),lambda:self.proof,False)
  return out,result
 def test_old_output_temp_alias_reproduces_real_cross_volume_link_failure(self):
  if self.root.stat().st_dev==Path(self.external.name).stat().st_dev:self.skipTest('Two physical filesystems unavailable; not Linux acceptance')
  # Exactly the old rule: PQM_V311_TEMP := output. No mocked os.link.
  with self.assertRaises(OSError) as e:os.link(self.root/'source.txt',Path(self.external.name)/'old-link')
  self.assertTrue(e.exception.errno==errno.EXDEV or getattr(e.exception,'winerror',None)==17,str(e.exception))
 def test_separated_source_and_artifacts_actual_children_links_and_cleanup(self):
  with patch.dict(os.environ,{'PQM_V311_TEMP':self.external.name}):out,code=self.run_gate()
  self.assertEqual(code,0);w.validate_evidence(out,'a'*64)
  paths=json.loads((out/'gate-paths.json').read_text());report=json.loads((out/'gate-results.json').read_text())
  self.assertEqual([x['name'] for x in report['children']],list(w.REQUIRED));self.assertFalse(Path(paths['workspace']).exists())
  self.assertNotEqual(paths['child_temp'],str(out));self.assertNotEqual(paths['working_evidence'],str(out))
  for r in report['children']:
   self.assertIn(paths['child_temp'],(out/r['log']).read_text());self.assertEqual(r['temp'],paths['child_temp'])
  self.assertEqual((self.root/'source.txt').read_text(),'read-only source')
 def test_failed_child_exit_and_evidence_retained_without_false_pass(self):
  out,code=self.run_gate(fail='witness');self.assertEqual(code,23)
  report=json.loads((out/'gate-results.json').read_text());self.assertEqual(report['status'],'FAIL')
  self.assertEqual([r['name'] for r in report['children']],list(w.REQUIRED[:3]));self.assertTrue((out/'witness.log').is_file())
  self.assertTrue(json.loads((out/'gate-cleanup.json').read_text())['workspace_removed'])
  with self.assertRaisesRegex(ValueError,'complete successfully'):w.validate_evidence(out,'a'*64)
 def test_missing_evidence_rejected_even_if_resealed(self):
  out,code=self.run_gate();self.assertEqual(code,0);(out/'id-impact-results.json').unlink()
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
  w.seal(out)
  with self.assertRaisesRegex(ValueError,'Incomplete mandatory'):w.validate_evidence(out,'a'*64)
 def test_tamper_and_extra_file_fail(self):
  out,_=self.run_gate();(out/'core.log').write_text('forged')
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
  (out/'injected.log').write_text('extra')
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
 def test_parallel_runs_unique_staging_and_duplicate_output_refused(self):
  with ThreadPoolExecutor(2) as pool:results=list(pool.map(lambda n:self.run_gate(n),['one','two']))
  paths=[json.loads((out/'gate-paths.json').read_text()) for out,code in results]
  self.assertNotEqual(paths[0]['workspace'],paths[1]['workspace']);self.assertNotEqual(paths[0]['run_id'],paths[1]['run_id'])
  for out,code in results:self.assertEqual(code,0);w.validate_evidence(out,'a'*64)
  with self.assertRaises(FileExistsError):self.run_gate('one')
  w.validate_evidence(results[0][0],'a'*64)
 def test_work_on_wrong_volume_refused_and_error_exported(self):
  if self.root.stat().st_dev==Path(self.external.name).stat().st_dev:self.skipTest('Two filesystems unavailable')
  out=Path(self.external.name)/'wrong'
  code=w.execute(self.root,out,Path(self.external.name),self.proof,['source.txt'],self.jobs,lambda:self.proof,False)
  self.assertEqual(code,1);self.assertTrue((out/'gate-error.log').is_file());self.assertFalse(json.loads((out/'gate-results.json').read_text())['children'])
 def test_export_failure_retains_only_owned_workspace(self):
  out=Path(self.external.name)/'failed-export'
  with patch.object(w,'export_proofs',side_effect=PermissionError('synthetic export denied')):
   with self.assertRaises(PermissionError):w.execute(self.root,out,self.root,self.proof,['source.txt'],self.jobs,lambda:self.proof,False)
  cleanup=json.loads((out/'gate-cleanup.json').read_text());self.assertFalse(cleanup['workspace_removed'])
  retained=Path(cleanup['retained_workspace']);self.assertEqual(retained.parent,self.root);self.assertTrue((retained/'proofs/core.log').is_file())
 def test_mandatory_native_plan_and_cli_paths(self):
  target=self.root/'proofs';jobs=gate.jobs(target,True)
  self.assertEqual([n for n,_ in jobs],[*w.REQUIRED,'browser'])
  self.assertEqual(dict(jobs)['dml'][-1],str(target));self.assertEqual(dict(jobs)['browser'][-1],str(target/'browser'))
  self.assertIn('validation.v31_4.test_gate',dict(jobs)['core'])


class HistoryUserTests(unittest.TestCase):
 def test_evidence_cannot_omit_or_forge_credentials_discovery_and_cleanup(self):
  import copy
  record=historical_evidence(True);text=h.MARKER+json.dumps(record)
  h.validate_log(text,linux=True)
  for bad in ['',text+'\n'+text]:
   with self.assertRaises(ValueError):h.validate_log(bad,linux=True)
  changes=[('status','FAIL'),('exit',23),('stage_removed',False),('source_unchanged',False),('same_device',False),('archive_sha256','0'*64),('token',None),('files',2),('hardlinks',1)]
  for key,value in changes:
   bad=copy.deepcopy(record);bad[key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):h.validate_log(h.MARKER+json.dumps(bad),linux=True)
  for key,value in [('uid',0),('gid',0),('resuid',[10001,10001,0]),('groups',[0]),('no_new_privs',0),('root_restore_denied',{}),('cap_permitted','0000000000000001')]:
   bad=copy.deepcopy(record);bad['child']['identity'][key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):h.validate_log(h.MARKER+json.dumps(bad),linux=True)
  for key,value in [('tests',list(reversed(h.TARGETS))),('testsRun',2),('skipped',1),('errors',1),('token','b'*32)]:
   bad=copy.deepcopy(record);bad['child'][key]=value
   with self.subTest(key=key),self.assertRaises(ValueError):h.validate_log(h.MARKER+json.dumps(bad),linux=True)
 def test_linux_credentials_fail_closed_without_root_fallback(self):
  with patch.object(h.sys,'platform','linux'),patch.object(h.os,'geteuid',return_value=0,create=True):
   self.assertEqual(h.credentials(),{'user':10001,'group':10001,'extra_groups':[]})
  with patch.object(h.sys,'platform','linux'),patch.object(h.os,'geteuid',return_value=123,create=True),patch.object(h.os,'getresuid',return_value=(123,123,123),create=True):
   with self.assertRaises(PermissionError):h.credentials()
  with tempfile.TemporaryDirectory(dir=os.environ.get('PQM_V311_TEMP',h.ROOT)) as tmp:
   with patch.object(h,'credentials',return_value={'user':10001,'group':10001,'extra_groups':[]}),patch.object(h.subprocess,'run',side_effect=PermissionError('setuid denied')) as run:
    with self.assertRaises(PermissionError):h.launch(tmp,dict(os.environ),Path(tmp)/'child.log')
    self.assertEqual(run.call_count,1);self.assertEqual(run.call_args.kwargs['user'],10001)
 def test_real_nonzero_child_exit_is_preserved(self):
  with tempfile.TemporaryDirectory(prefix='.history-exit-',dir=h.ROOT) as tmp:
   stage=Path(tmp);h.prepare_permissions(stage)
   code=h.launch(stage,dict(os.environ),stage/'child.log',[sys.executable,'-B','-c',"print('failure-proof');raise SystemExit(23)"])
   self.assertEqual(code,23);self.assertIn('failure-proof',(stage/'child.log').read_text())
 @unittest.skipUnless(sys.platform.startswith('linux') and hasattr(os,'geteuid') and os.geteuid()==0,'BLOCKED: actual Linux root credential probe required')
 def test_actual_linux_child_cannot_regain_root_and_cannot_write_source(self):
  with tempfile.TemporaryDirectory(prefix='.history-user-',dir=h.ROOT) as tmp:
   stage=Path(tmp);data=h.prepare_permissions(stage)
   (stage/'credential_probe.py').write_text("import unittest,os\nclass Probe(unittest.TestCase):\n def test_identity(self):\n  self.assertEqual(os.getuid(),10001)\n  with self.assertRaises(PermissionError):open('source.txt','w')\n",encoding='utf8')
   (stage/'source.txt').write_text('protected source');(stage/'source.txt').chmod(0o644)
   env={**os.environ,'PYTHONPATH':str(stage),'PQM_V314_HISTORY_RESULT':str(data/'result.json'),'PQM_V314_HISTORY_TOKEN':'a'*32}
   code=h.launch(stage,env,stage/'child.log',[sys.executable,'-B','-c',h.CHILD_CODE,'credential_probe.Probe.test_identity'])
   self.assertEqual(code,0,(stage/'child.log').read_text());result=json.loads((data/'result.json').read_text());identity=result['identity']
   self.assertEqual(identity['resuid'],[10001]*3);self.assertEqual(identity['no_new_privs'],1);self.assertTrue(all(identity['root_restore_denied'].values()));self.assertEqual((stage/'source.txt').read_text(),'protected source')
 @unittest.skipUnless(sys.platform.startswith('linux') and hasattr(os,'geteuid') and os.geteuid()==0,'BLOCKED: actual Linux permission probe required')
 def test_actual_linux_insufficient_directory_access_is_nonzero(self):
  with tempfile.TemporaryDirectory(prefix='.history-denied-',dir=h.ROOT) as tmp:
   stage=Path(tmp);h.prepare_permissions(stage);blocked=stage/'blocked';blocked.mkdir(mode=0o700)
   code=h.launch(stage,dict(os.environ),stage/'child.log',[sys.executable,'-B','-c',"from pathlib import Path;Path('blocked/forbidden').write_text('must fail')"])
   self.assertNotEqual(code,0);self.assertFalse((blocked/'forbidden').exists());self.assertIn('PermissionError',(stage/'child.log').read_text())

class HistoryEvidenceLifecycleTests(unittest.TestCase):
 setUp=WorkspaceTests.setUp
 jobs=WorkspaceTests.jobs
 run_gate=WorkspaceTests.run_gate
 # Reuse the real child-process/link lifecycle, not the historical test body.
 def test_history_failed_exit_keeps_log_and_cleans_without_false_pass(self):
  out,code=self.run_gate(fail='history');self.assertEqual(code,23)
  report=json.loads((out/'gate-results.json').read_text());self.assertEqual(report['children'][-1]['name'],'history');self.assertEqual(report['status'],'FAIL');self.assertTrue((out/'history.log').is_file());self.assertTrue(json.loads((out/'gate-cleanup.json').read_text())['workspace_removed'])
  with self.assertRaises(ValueError):w.validate_evidence(out,'a'*64)
 def test_missing_historical_proof_is_rejected_even_when_resealed(self):
  out,code=self.run_gate();self.assertEqual(code,0)
  log=out/'history.log';log.write_text('child was skipped');w.seal(out)
  with self.assertRaisesRegex(ValueError,'historical evidence'):w.validate_evidence(out,'a'*64)


class PinnedHistoryEvidenceTests(unittest.TestCase):
 def test_complete_pinned_evidence_accepted_without_git(self):
  r=historical_evidence(True);h.validate_log(h.MARKER+json.dumps(r),linux=True)
  trusted=h.source_contract();manifest=json.loads((h.ROOT/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'))
  expected={name:item['sha256'] for name,item in manifest['files'].items() if name not in trusted['docker_excluded']}
  self.assertEqual(trusted['source_files'],expected);self.assertEqual(trusted['files'],len(expected));self.assertEqual(trusted['hardlinks'],len(expected)-len(h.REPLACED))
  self.assertEqual(trusted['source_sha256'],h.hashlib.sha256(json.dumps(expected,sort_keys=True).encode()).hexdigest())
 def test_resealed_digest_counts_and_membership_cannot_self_approve(self):
  import copy
  base=historical_evidence(True)
  changes=[{'source_sha256':'?'*64},{'source_sha256':'0'*64},{'files':1000,'hardlinks':997},{'files':base['files']+1,'hardlinks':base['hardlinks']+1},{'source_sha256':'?'*64,'files':1000,'hardlinks':997},{'docker_excluded':['server.py']},{'source_normalization':'untrusted'}]
  for change in changes:
   bad=copy.deepcopy(base);bad.update(change)
   with self.subTest(change=change),self.assertRaises(ValueError):h.validate_log(h.MARKER+json.dumps(bad),linux=True)
  for kind in ['missing','extra','substitution']:
   bad=copy.deepcopy(base);name=next(iter(bad['source_files']))
   if kind=='missing':del bad['source_files'][name]
   elif kind=='extra':bad['source_files']['unapproved.py']='a'*64
   else:bad['source_files'][name]='a'*64
   # Even a correct hash of the false self-declared set cannot authorize it.
   bad['source_sha256']=h.hashlib.sha256(json.dumps(bad['source_files'],sort_keys=True).encode()).hexdigest()
   bad['files']=len(bad['source_files']);bad['hardlinks']=bad['files']-3
   with self.subTest(kind=kind),self.assertRaises(ValueError):h.validate_log(h.MARKER+json.dumps(bad),linux=True)
 def test_duplicate_evidence_fields_are_rejected(self):
  text=json.dumps(historical_evidence(True));text=text[:-1]+',"files":1000}'
  with self.assertRaisesRegex(ValueError,'Duplicate'):h.validate_log(h.MARKER+text,linux=True)
 def test_docker_exclusions_are_contract_policy_not_claimed_counters(self):
  for name in ['backups/a','data/test.sqlite3','output/a.txt','generated_protocols/a.docx','nested/a.sqlite3-wal','a.db','a.log','a.tmp','nested/google_oauth_token.json']:
   self.assertTrue(h.docker_optional(name),name)
  for name in ['server.py','validation/test_v313_exports.py','validation/v31_4/baseline.zip','app.js']:
   self.assertFalse(h.docker_optional(name),name)
 def test_missing_substituted_sources_and_manifest_pin_rejected(self):
  with tempfile.TemporaryDirectory(prefix='history-pinned-root-',dir=os.environ.get('PQM_V311_TEMP',h.ROOT)) as tmp:
   clone=Path(tmp);manifest=json.loads((h.ROOT/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'))
   for name in [*manifest['files'],'validation/v31_4/baseline-files.json','validation/v31_4/baseline.zip']:
    src=h.ROOT/name
    if src.is_file():dst=clone/name;dst.parent.mkdir(parents=True,exist_ok=True);os.link(src,dst)
   name='validation/test_v313_exports.py';target=clone/name;raw=target.read_bytes();target.unlink()
   with self.assertRaisesRegex(ValueError,'Missing mandatory'):h.source_contract(clone)
   target.write_bytes(b'pass\n')
   with self.assertRaisesRegex(ValueError,'Historical source changed'):h.source_contract(clone)
   target.write_bytes(raw)
   pin=clone/'validation/v31_4/baseline-files.json';raw=pin.read_bytes();pin.unlink();bad=json.loads(raw);bad['files'].pop(name);pin.write_text(json.dumps(bad),encoding='utf8')
   with self.assertRaisesRegex(ValueError,'manifest identity'):h.source_contract(clone)
 def test_canonical_source_digest_survives_windows_lf_equivalence(self):
  with tempfile.TemporaryDirectory(prefix='history-canonical-root-',dir=os.environ.get('PQM_V311_TEMP',h.ROOT)) as tmp:
   clone=Path(tmp);manifest=json.loads((h.ROOT/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'))
   for name in [*manifest['files'],'validation/v31_4/baseline-files.json','validation/v31_4/baseline.zip']:
    src=h.ROOT/name
    if src.is_file():dst=clone/name;dst.parent.mkdir(parents=True,exist_ok=True);os.link(src,dst)
   first=h.source_contract(clone);target=clone/'queue_statistics_ui.js';raw=target.read_bytes();target.unlink();normalized=raw.replace(b'\r\n',b'\n');target.write_bytes(normalized if b'\r\n' in raw else normalized.replace(b'\n',b'\r\n'))
   second=h.source_contract(clone);self.assertEqual(first['source_files'],second['source_files']);self.assertEqual(first['source_sha256'],second['source_sha256']);self.assertNotEqual(first['raw_hashes'],second['raw_hashes'])
if __name__=='__main__':unittest.main()
