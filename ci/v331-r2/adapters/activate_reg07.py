"""Explicit future REG-07 activation/check tool. Never imported by server startup.

NOT permission to operate a live DB. Requires a separately authorized activation
window, exact deployed release/source identity, existing DB and receipt directory.
No DDL, backdated timestamp input, restart initialization or historical updates.
"""
import argparse,hashlib,importlib.util,json,os,re,sqlite3,sys
from datetime import datetime,timezone
from pathlib import Path

def main():
 parser=argparse.ArgumentParser(description=__doc__)
 action=parser.add_mutually_exclusive_group(required=True);action.add_argument('--check',action='store_true');action.add_argument('--activate',action='store_true')
 parser.add_argument('--confirm-actual-activation',action='store_true')
 for name in ('source-root','db','environment','release-as','actor','expected-module-sha256','receipt'):parser.add_argument('--'+name,required=True)
 args=parser.parse_args()
 receipt=Path(args.receipt);receipt.parent.resolve(strict=True)
 if receipt.exists() or receipt.is_symlink():raise RuntimeError('Receipt must be new; do not overwrite evidence')
 result={'operation':'activate' if args.activate else 'check','status':'FAIL','startedUTC':datetime.now(timezone.utc).isoformat(),'workingOperationAuthorizedByThisTool':False}
 try:
  assert args.environment in ('production','sandbox')
  expected_env='sandbox' if os.getenv('PQM_SANDBOX','').lower() in ('1','true') else 'production'
  if expected_env!=args.environment:raise ValueError('Runtime environment does not match requested environment')
  if not re.fullmatch('[0-9a-f]{40}',args.release_as) or os.getenv('RENDER_GIT_COMMIT')!=args.release_as:raise ValueError('Exact deployed release AS not confirmed by runtime identity')
  if not re.fullmatch('[0-9a-f]{64}',args.expected_module_sha256):raise ValueError('Expected sealed source hash required')
  root=Path(args.source_root).resolve(strict=True);source=root/'admission_resolver.py'
  if source.is_symlink() or source.resolve(strict=True).parent!=root:raise ValueError('Invalid source identity/path')
  digest=hashlib.sha256(source.read_bytes()).hexdigest()
  if digest!=args.expected_module_sha256:raise ValueError('Source does not match the sealed approved module')
  db=Path(args.db)
  if not db.is_absolute() or db.is_symlink() or not db.is_file():raise ValueError('An existing canonical database file is required')
  target=db.resolve(strict=True)
  spec=importlib.util.spec_from_file_location('reg07_activation_source',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  if args.activate and not args.confirm_actual_activation:raise ValueError('Explicit actual-activation confirmation required; no implicit initialization')
  with sqlite3.connect(target.as_uri()+('?mode=rw' if args.activate else '?mode=ro'),uri=True) as con:
   con.row_factory=sqlite3.Row
   if not args.activate:con.execute('PRAGMA query_only=ON')
   schema_before=[tuple(r) for r in con.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
   if args.activate:
    con.execute('BEGIN IMMEDIATE');before=con.total_changes
    marker=module.activate(con,expected_environment=args.environment,release_as=args.release_as,actor=args.actor)
    row_changes=con.total_changes-before
   else:
    marker=module.activation(con,args.environment);row_changes=0
   if marker is None:raise ValueError('Activation missing, disabled, malformed or foreign')
   schema_after=[tuple(r) for r in con.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name')]
   if schema_before!=schema_after:raise RuntimeError('Unexpected schema delta')
   con.commit()
  # A new read-only connection confirms persistence after commit/restart boundary.
  with sqlite3.connect(target.as_uri()+'?mode=ro',uri=True) as con:
   con.execute('PRAGMA query_only=ON');stored=module.activation(con,args.environment)
  if stored!=marker:raise RuntimeError('Readback does not match committed activation')
  result.update(status='PASS',runtimeReleaseAS=args.release_as,environment=args.environment,moduleSHA256=digest,
                marker={k:v.isoformat() if isinstance(v,datetime) else v for k,v in marker.items()},
                metadataRowChanges=row_changes,schemaDelta=0,readOnlyReadback=True)
 except BaseException as error:result['error']=repr(error)
 result['finishedUTC']=datetime.now(timezone.utc).isoformat()
 with receipt.open('x',encoding='utf8') as stream:json.dump(result,stream,ensure_ascii=False,indent=2);stream.write('\n')
 print(json.dumps({'status':result['status'],'receipt':str(receipt)}))
 return 0 if result['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
