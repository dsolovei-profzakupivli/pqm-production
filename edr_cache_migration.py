"""Explicit V31.4 cache-schema guard. No startup or read-path migration."""

import copy, hashlib, json, re, sqlite3, uuid

DOMAINS=('register_revision','class_revision','officer_revision','dk_revision')

TABLE='edr_cache_revisions_v1'

VERSION='edr-cache-deps-v314-e12-v3'

def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def qi(s):return '"'+s.replace('"','""')+'"'

def schema(con,tables):
 result={}
 for t in sorted(tables):
  ddl=con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()
  if not ddl:raise ValueError('Missing dependency table: '+t)
  cols=[dict(zip(('cid','name','type','notnull','dflt_value','pk'),row)) for row in con.execute('PRAGMA table_info('+qi(t)+')')]
  indexes=[]
  for row in con.execute('PRAGMA index_list('+qi(t)+')'):
   if not row[2]:continue
   name=row[1];info=[list(x) for x in con.execute('PRAGMA index_xinfo('+qi(name)+')')]
   if any(x[1]<0 or x[4]!='BINARY' for x in info if x[5]):raise ValueError('Unreviewed expression/collation unique index: '+name)
   sql=con.execute('SELECT sql FROM sqlite_master WHERE name=?',(name,)).fetchone()[0]
   indexes.append({'name':name,'partial':bool(row[4]),'sql':sql,'columns':[x[2] for x in info if x[5]]})
  result[t]={'sql':ddl[0],'columns':cols,'unique_indexes':sorted(indexes,key=lambda x:x['name']),'foreign_keys':[list(x) for x in con.execute('PRAGMA foreign_key_list('+qi(t)+')')],'source_triggers':[list(x) for x in con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=? AND name NOT GLOB 'edr_cache_v314_*' ORDER BY name",(t,))]}
 return result

def canon(sql):return sql.replace('\r\n','\n').strip().rstrip(';')

def own_objects(con):return {row[0]:row[1] for row in con.execute("SELECT name,sql FROM sqlite_master WHERE name=? OR (type='trigger' AND name GLOB 'edr_cache_v314_*')",(TABLE,))}

class Migration:
 def __init__(self,plan):
  self.plan=copy.deepcopy(plan)
  if plan['version']!=VERSION or digest(plan['source_schema'])!=plan['source_schema_sha256']:raise ValueError('Plan source/version identity mismatch')
  if {n:hashlib.sha256(s.encode()).hexdigest() for n,s in plan['objects'].items()}!=plan['object_manifest']:raise ValueError('Plan SQL identity mismatch')
  if plan['trigger_count']!=len(plan['objects'])-1:raise ValueError('Plan trigger count mismatch')
 def source_check(self,con):
  if digest(schema(con,self.plan['contract']['domains']))!=self.plan['source_schema_sha256']:raise ValueError('Dependency schema identity mismatch')
 def check(self,con):
  owns_read_transaction=not con.in_transaction
  if owns_read_transaction:con.execute('BEGIN')
  try:return self._check_snapshot(con)
  finally:
   if owns_read_transaction:con.rollback()
 def _check_snapshot(self,con):
  self.source_check(con);actual=own_objects(con);expected=self.plan['objects']
  if set(actual)!=set(expected) or any(canon(actual[n])!=canon(expected[n]) for n in expected):raise ValueError('Incomplete or changed cache schema')
  if con.execute("SELECT 1 FROM sqlite_master WHERE tbl_name=? AND type IN ('trigger','index') LIMIT 1",(TABLE,)).fetchone():raise ValueError('Unapproved objects attached to revision metadata')
  rows=list(con.execute('SELECT * FROM '+TABLE))
  if len(rows)!=1 or rows[0][0]!=1 or rows[0][1]!=VERSION or not rows[0][2]:raise ValueError('Invalid revision metadata')
  if any(type(n) is not int or n<0 for n in rows[0][3:7]):raise ValueError('Invalid revision counters')
  if len(rows[0][7].encode('utf-8'))>2048:raise ValueError('Pending state exceeds bound')
  pending=json.loads(rows[0][7])
  allowed=self.plan['contract']['constraint_guards']['tables']
  if not isinstance(pending,dict) or not set(pending)<=set(allowed):raise ValueError('Invalid pending keys')
  if any(not isinstance(v,list) or len(v)!=2 or type(v[0]) is not int or type(v[1]) is not int or v[1] not in (0,1) for v in pending.values()):raise ValueError('Invalid pending witness')
  return tuple(rows[0])
 def install(self,con,inject_after=None):
  if con.in_transaction:raise ValueError('Caller transaction must be closed')
  con.execute('BEGIN IMMEDIATE')
  try:
   self.source_check(con)
   if own_objects(con):
    result=self.check(con);con.commit();return result
   for index,(name,sql) in enumerate(self.plan['objects'].items(),1):
    con.execute(sql)
    if name==TABLE:con.execute('INSERT INTO '+TABLE+' VALUES(1,?,?,0,0,0,0,?)',(VERSION,uuid.uuid4().hex,'{}'))
    if inject_after==index:raise RuntimeError('Injected install failure')
   result=self.check(con);con.commit();return result
  except BaseException:con.rollback();raise
 def uninstall(self,con,inject_after=None,expected_epoch=None):
  if con.in_transaction:raise ValueError('Caller transaction must be closed')
  con.execute('BEGIN IMMEDIATE')
  try:
   result=self.check(con)
   if expected_epoch is not None and result[2]!=expected_epoch:raise ValueError('Rollback epoch mismatch')
   names=[n for n in self.plan['objects'] if n!=TABLE]
   for index,n in enumerate(names,1):
    con.execute('DROP TRIGGER '+qi(n))
    if inject_after==index:raise RuntimeError('Injected uninstall failure')
   con.execute('DROP TABLE '+TABLE)
   if own_objects(con):raise ValueError('Removal incomplete')
   con.commit()
   return result
  except BaseException:con.rollback();raise

def main(argv=None):
 """Explicit Sandbox-only migration; a check never opens a writable handle."""
 import argparse
 from contextlib import closing
 from pathlib import Path
 import sandbox_runtime
 parser=argparse.ArgumentParser()
 parser.add_argument('action',choices=('check','install','rollback'))
 parser.add_argument('--database',required=True)
 parser.add_argument('--expected-source-schema',required=True)
 parser.add_argument('--expected-epoch')
 args=parser.parse_args(argv)
 from edr_cache_contract import PLAN,MIGRATION
 if args.expected_source_schema!=PLAN['source_schema_sha256']:parser.error('Unexpected dependency schema')
 target=sandbox_runtime.attest_internal_target(args.database,require_operational=False)
 if args.action=='rollback' and not args.expected_epoch:parser.error('Rollback requires the independently recorded epoch')
 uri=Path(target).resolve().as_uri()+('?mode=ro' if args.action=='check' else '?mode=rw')
 with closing(sqlite3.connect(uri,uri=True,timeout=5)) as con:
  con.execute('PRAGMA foreign_keys=ON')
  if con.execute('PRAGMA recursive_triggers').fetchone()[0]!=0:raise ValueError('Unexpected recursive trigger configuration')
  if args.action=='install':result=MIGRATION.install(con)
  elif args.action=='check':result=MIGRATION.check(con)
  else:
   result=MIGRATION.uninstall(con,expected_epoch=args.expected_epoch)
  print(json.dumps({'action':args.action,'version':VERSION,'epoch':result[2],'trigger_count':PLAN['trigger_count']},sort_keys=True))
 return 0

if __name__=='__main__':raise SystemExit(main())
