"""Additive V31.4 local/predeploy gate; synthetic databases only.

Does not install persistent schema, run background jobs or contact Google.
An exit code from every actual child is required; receipts are not substitutes.
"""
import argparse,ast,fnmatch,hashlib,json,os,subprocess,sys,tempfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
CONTRACT=Path(__file__).with_name('contract.json')
CHANGED_BASELINE={'server.py','supplier_classification.py','edr_monitoring_projection.py'}
REQUIRED_FILES=frozenset(['.github/workflows/v314-resource.yml', 'edr_cache_contract.py', 'edr_cache_migration.py', 'edr_cache_v314.json', 'edr_classification_cache.py', 'edr_monitoring_projection.py', 'edr_registry_cache.py', 'migrations/v314_cache/.gitattributes', 'migrations/v314_cache/README.txt', 'migrations/v314_cache/install.sql', 'migrations/v314_cache/rollback.sql', 'server.py', 'supplier_classification.py', 'validation/v31_4/README.txt', 'validation/v31_4/accepted_e12.zip', 'validation/v31_4/baseline-files.json', 'validation/v31_4/baseline.zip', 'validation/v31_4/browser.cjs', 'validation/v31_4/browser.py', 'validation/v31_4/browser_full.cjs', 'validation/v31_4/ci_identity.py', 'validation/v31_4/current_regression.py', 'validation/v31_4/diagnostics.py', 'validation/v31_4/dml_matrix.py', 'validation/v31_4/e12_catalogue.py', 'validation/v31_4/fixtures.py', 'validation/v31_4/gate_workspace.py', 'validation/v31_4/history.py', 'validation/v31_4/id-use-inventory.json', 'validation/v31_4/id_impact.py', 'validation/v31_4/infrastructure.py', 'validation/v31_4/release_gate.py', 'validation/v31_4/resource.Dockerfile', 'validation/v31_4/resource_server.py', 'validation/v31_4/resource_smoke.py', 'validation/v31_4/resource_verdict.py', 'validation/v31_4/rollback_before.zip', 'validation/v31_4/test_boundaries.py', 'validation/v31_4/test_cache.py', 'validation/v31_4/test_calendar.py', 'validation/v31_4/test_diagnostics.py', 'validation/v31_4/test_gate.py', 'validation/v31_4/test_gate_workspace.py', 'validation/v31_4/test_http.py', 'validation/v31_4/test_integrity.py', 'validation/v31_4/test_migration_cli.py', 'validation/v31_4/test_resource_adapter.py', 'validation/v31_4/test_rollback_race.py', 'validation/v31_4/witness_concurrency.py'])

def canonical(raw,kind):return raw.replace(b'\r\n',b'\n') if kind=='utf8-lf' else raw

def verify(root=ROOT):
 data=json.loads((root/'validation/v31_4/contract.json').read_text(encoding='utf8'))
 if data['baseline_commit']!='d9ca23f494ad2d911ff0bba429f827a8998f77ff' or data['baseline_tree']!='2b3e330de1ae6f2136111ad619a6101217fef889':raise ValueError('Wrong V31.4 baseline')
 files=data['owned_files']
 if set(files)!=REQUIRED_FILES:raise ValueError('Missing or unexpected candidate identity members')
 for name,item in files.items():
  path=root/name
  if not path.is_file() or hashlib.sha256(canonical(path.read_bytes(),item['normalization'])).hexdigest()!=item['sha256']:raise ValueError('V31.4 candidate file identity mismatch: '+name)
 historical=json.loads((root/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'))
 if historical['commit']!=data['baseline_commit'] or historical['tree']!=data['baseline_tree']:raise ValueError('Historical baseline mismatch')
 checked=0;optional=[]
 for name,item in historical['files'].items():
  if name in CHANGED_BASELINE:continue
  path=root/name
  if not path.is_file():
   # Exact Docker exclusion classes; never omit runtime/test contracts or code.
   excluded=any(name.startswith(p) for p in ('backups/','output/','data/','generated_protocols/')) or any(fnmatch.fnmatch(Path(name).name,p) for p in ('*.sqlite3','*.sqlite3-*','*.db','*.db-*','*.log','*.tmp','*credentials*.json','*client_secret*.json','google_oauth_client.json','google_oauth_token.json'))
   if excluded:optional.append(name);continue
   raise ValueError('Missing protected baseline member '+name)
  if hashlib.sha256(canonical(path.read_bytes(),item['normalization'])).hexdigest()!=item['sha256']:raise ValueError('Protected baseline changed '+name)
  checked+=1
 for name in files:
  if name.endswith('.py'):ast.parse((root/name).read_text(encoding='utf-8-sig'),filename=name)
 return {'contract_sha256':hashlib.sha256((root/'validation/v31_4/contract.json').read_bytes().replace(b'\r\n',b'\n')).hexdigest(),'owned_files':len(files),'protected_baseline_files':checked,'container_excluded_absent':optional,'status':'PASS'}


def jobs(out,browser):
 core=['validation.v31_4.test_cache','validation.v31_4.test_boundaries','validation.v31_4.test_calendar','validation.v31_4.test_integrity','validation.v31_4.test_http','validation.v31_4.test_gate','validation.v31_4.test_diagnostics','validation.v31_4.test_migration_cli']
 children=[('core',['-m','unittest',*core,'-v']),
           ('id-impact',['validation/v31_4/id_impact.py']),
           ('witness',['validation/v31_4/witness_concurrency.py']),
           ('current',['validation/v31_4/current_regression.py']),
           ('history',['validation/v31_4/history.py']),
           ('infrastructure',['validation/v31_4/infrastructure.py']),
           ('dml',['validation/v31_4/dml_matrix.py',str(out)])]
 if browser:children.append(('browser',['validation/v31_4/browser.py',str(out/'browser')]))
 core.extend(['validation.v31_4.test_rollback_race','validation.v31_4.test_resource_adapter','validation.v31_4.test_gate_workspace'])
 children[0]=('core',['-m','unittest',*core,'-v'])
 return children


def main(argv=None):
 from validation.v31_4.gate_workspace import execute,validate_evidence
 p=argparse.ArgumentParser();p.add_argument('--phase',choices=['integrity','local','predeploy','evidence'],required=True);p.add_argument('--output');p.add_argument('--work-root');p.add_argument('--browser',action='store_true');args=p.parse_args(argv)
 proof=verify()
 if args.phase=='integrity':print(json.dumps(proof));return 0
 if args.phase=='evidence':
  if not args.output:p.error('Evidence validation requires --output')
  print(json.dumps(validate_evidence(Path(args.output),proof['contract_sha256'],require_browser=args.browser)));return 0
 out=Path(args.output) if args.output else Path(tempfile.mkdtemp(prefix='pqm-v314-artifacts-'))/'evidence'
 work=Path(args.work_root) if args.work_root else ROOT
 data=os.environ.get('PQM_DATA_DIR')
 if data and any(path.resolve().is_relative_to(Path(data).resolve()) for path in [out,work]):raise ValueError('Gate paths must be outside application data storage')
 historical=json.loads((ROOT/'validation/v31_4/baseline-files.json').read_text(encoding='utf8'))
 sources=sorted(set(historical['files'])|REQUIRED_FILES|{'validation/v31_4/contract.json'})
 return execute(ROOT,out,work,proof,sources,lambda target:jobs(target,args.browser),verify,args.browser)
if __name__=='__main__':raise SystemExit(main())
