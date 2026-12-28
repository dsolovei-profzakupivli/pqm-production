"""Versioned operational guards for exact4cbb; PREPARATION ONLY until approved proofs.

No application imports, schema init, automatic pause/restore or network operations.
Functional acceptance remains the existing ordinary Linux Gate, not this module.
"""
from pathlib import Path
import ast,hashlib,json,os,re,sqlite3,stat,time
if not __debug__:
 raise RuntimeError('PQM_STOP optimized Python disables operational checks')
BASE=Path(__file__).absolute().parent
SERVICE='srv-da7vmitg1s2s73fim0p0'
COMMIT='03fb2c0a2fd1bec0041bce680c184d3d5cd9abcb'
TREE='5d32b26ccfa17ead00ec96694e58ef0f0ff99c67'
DATA=Path('/var/data');DB=DATA/'pqm_test_20260831.sqlite3'
def digest(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read_json(p):
 assert p.stat().st_size<=1048576,'PQM_STOP operational input too large'
 return json.loads(p.read_bytes())
def environment():
 assert os.environ.get('RENDER_SERVICE_ID')==SERVICE,'PQM_STOP wrong service'
 assert os.environ.get('RENDER_GIT_COMMIT')==COMMIT,'PQM_STOP wrong commit'
 assert os.environ.get('PQM_SANDBOX','0')in('','0'),'PQM_STOP Sandbox feature mode'
 assert os.environ.get('PQM_ENV')=='web','PQM_STOP Production WEB mode'
 assert os.environ.get('PQM_AUTH_ENABLED','').lower()in('1','true','yes','on'),'PQM_STOP authentication disabled'
 assert os.environ.get('PQM_RELEASE_SCHEMA_ONLY')=='1','PQM_STOP operational startup builder enabled'
 assert os.environ.get('PQM_DATA_DIR')==str(DATA)and os.environ.get('PQM_DB_PATH')==str(DB),'PQM_STOP DB binding'
def authorization():
 c=read_json(BASE/'pqm-production-contract-v332-seasonal-as03fb2c0.json')
 assert c['ExecutionAuthorized']is True,'PQM_STOP PREPARATION_ONLY_NO_DEPLOYMENT_AUTHORIZATION'
 assert c['Commit']==COMMIT and c['ProductTree']==TREE and c['Service']==SERVICE
 release_sha=c['ApprovedReleaseSHA256'];assert isinstance(release_sha,str)and re.fullmatch('[0-9a-f]{64}',release_sha),'PQM_STOP approved release proof not bound'
 p=BASE/'pqm-production-approved-release-v332-seasonal-as03fb2c0.json';assert digest(p)==release_sha,'PQM_STOP release approval bytes'
 a=read_json(p)
 assert a['Commit']==COMMIT and a['ProductTree']==TREE and a['Service']==SERVICE
 assert a['Validation42']=='52c28d449c3722c5137957ab58431f1f71b401c5'and a['Composite1496']=='5d9002ea60836ab584f84cc2647157b7091fe093'
 assert a['LinuxOrdinaryGate']=='SUCCESS'and a['FullMandatoryContractAccepted']is True,'PQM_STOP existing Linux Gate not accepted'
 assert a['BaseAS']=='4cbb297c9a3b453d8563b08dbfc139573648c0a2' and a['ReleaseScope']=='UI_ONLY_SEASONAL_SUCCESSOR','PQM_STOP scoped inheritance'
 ui=a['IndependentSeasonalAcceptance'];assert ui['ManifestSHA256']=='a6e11e493f3b4846971170cc35030234f3b2458cb21ff4a7fdb1c06c099d46ac'and ui['AcceptedTree']==TREE and ui['Status']=='OWNER_ACCEPTED_SCOPED_GO'
 smoke=a['NativeSuccessorSmoke'];assert smoke['Status']=='PASS'and smoke['Commit']==COMMIT and smoke['Tree']==TREE and re.fullmatch('[0-9a-f]{64}',smoke['ReceiptSHA256']),'PQM_STOP actual successor smoke not bound'
 assert a['OwnerDeploymentDecisionID'],'PQM_STOP successor owner decision missing'
 for stage in('CoherentBackup','ActualIsolatedRestore','OldReaderCompatibility','StartupProjection','OperationalPackageAcceptance'):
  proof=a['AcceptedProofs'][stage]
  assert proof['Status']=='PASS'and re.fullmatch('[0-9a-f]{64}',proof['ManifestSHA256'])and proof['OwnerDecisionID'],'PQM_STOP missing accepted primary proof:'+stage
 assert a['RenderDiskID']=='dsk-da7vmitg1s2s73fim1cg'
 for name,want in c['OperationalPins'].items():assert digest(BASE/name)==want,'PQM_STOP operational file:'+name
 return c,a,release_sha
def verify_product(c):
 p=BASE/'pqm-production-product1454-v332-seasonal-as03fb2c0.json';assert digest(p)==c['ProductManifestSHA256']
 m=read_json(p);assert m['Commit']==COMMIT and m['Tree']==TREE and len(m['Entries'])==1454
 names=[]
 for item in m['Entries']:
  name=item['path'];assert not name.startswith('/')and '..'not in Path(name).parts
  path=Path('/app')/name;assert path.resolve()==path and path.is_file()and not path.is_symlink(),'PQM_STOP source alias:'+name
  s=path.stat();assert s.st_size==item['bytes']and digest(path)==item['sha256'],'PQM_STOP source bytes:'+name
  assert ('100755'if stat.S_IMODE(s.st_mode)&0o111 else'100644')==item['mode'],'PQM_STOP source mode:'+name
  names.append(name)
 assert len(set(names))==1454
 for name in c['CompileEntrypoints']:compile((Path('/app')/name).read_bytes(),'/app/'+name,'exec')
 for name in c['OperationalPins']:
  if name.endswith('.py'):compile((BASE/name).read_bytes(),str(BASE/name),'exec')
 return {'TrackedFiles':1454,'Tree':TREE,'ApplicationImports':0}
def schema_identity(con):
 def q(n):return '"'+n.replace('"','""')+'"'
 master=[list(r)for r in con.execute('SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name,tbl_name')]
 tables={};indexes={}
 for kind,name,table,sql in master:
  if kind=='table':tables[name]={'columns':[list(r)for r in con.execute('PRAGMA table_xinfo('+q(name)+')')],'foreign_keys':[list(r)for r in con.execute('PRAGMA foreign_key_list('+q(name)+')')],'indexes':[list(r)for r in con.execute('PRAGMA index_list('+q(name)+')')]}
  if kind=='index':indexes[name]=[list(r)for r in con.execute('PRAGMA index_xinfo('+q(name)+')')]
 # schema_version is an informational cookie, never part of the identity.
 value={'sqlite_schema':master,'tables':tables,'indexes':indexes,'user_version':con.execute('PRAGMA user_version').fetchone()[0],'application_id':con.execute('PRAGMA application_id').fetchone()[0]}
 return hashlib.sha256(json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def verify_resume_bootstrap(n,mode_bits,marker_exists,env,a,approval_sha):
 assert mode_bits==0o600,'PQM_STOP resume bootstrap receipt permissions'
 assert n['Commit']==COMMIT and n['ApprovedReleaseSHA256']==approval_sha
 assert n['Phase']=='NORMAL_RESUME_BOOTSTRAP_APPROVED'and n['OwnerDecisionID']
 assert n['BeforeAutomationSHA256']==a['BeforeAutomationSHA256']
 for k in('TechnicalAcceptanceSHA256','PracticalAcceptanceSHA256'):
  assert re.fullmatch('[0-9a-f]{64}',n[k]),'PQM_STOP resume acceptance proof:'+k
 assert not marker_exists,'PQM_STOP resume bootstrap marker still present'
 for k,want in a['InitialEnvironment'].items():
  assert env.get(k)==want,'PQM_STOP resume initial environment:'+k
 return True

def startup_verify():
 environment();c,a,approval_sha=authorization();source=verify_product(c)
 assert DATA.resolve()==DATA and DB.resolve()==DB and not DATA.is_symlink()and not DB.is_symlink()and DB.is_file()
 mounts=_storage_mounts(Path('/proc/self/mountinfo').read_text())
 mounted=[r for r in mounts if r['mountpoint']==str(DATA)]
 assert len(mounted)==1 and mounted[0]['root']=='/data'and mounted[0]['fstype']in('ext4','xfs'),'PQM_STOP persistent runtime mount'
 s=DATA.stat();assert mounted[0]['device']==f'{os.major(s.st_dev)}:{os.minor(s.st_dev)}'
 normal=DATA/'pqm-v332-normal-operation-approved.json'
 normal_mode=normal.is_file()and not normal.is_symlink()
 bootstrap=DATA/'pqm-v332-normal-resume-bootstrap-approved.json'
 bootstrap_mode=bootstrap.is_file()and not bootstrap.is_symlink()
 assert not(normal_mode and bootstrap_mode),'PQM_STOP ambiguous normal phases'
 marker=DATA/'.pqm-background-jobs-disabled'
 if normal_mode:
  normal_meta=normal.stat();assert stat.S_IMODE(normal_meta.st_mode)==0o600,'PQM_STOP normal receipt permissions'
  n=read_json(normal)
  prior=a['AcceptedNormalReceipt'];assert digest(normal)==prior['SHA256'],'PQM_STOP exact accepted base normal receipt'
  assert n['Commit']==prior['Commit']and n['ApprovedReleaseSHA256']==prior['ApprovedReleaseSHA256']and n['OwnerDecisionID']==prior['OwnerDecisionID']and n['Phase']=='NORMAL_OPERATION_APPROVED'
  assert n['BeforeAutomationSHA256']==a['BeforeAutomationSHA256'],'PQM_STOP normal operation before-state binding'
  assert not marker.exists(),'PQM_STOP normal phase marker mismatch'
  assert os.environ.get('PQM_DISABLE_BACKGROUND_JOBS')==a['InitialEnvironment'].get('PQM_DISABLE_BACKGROUND_JOBS'),'PQM_STOP initial disable flag not restored'
 elif bootstrap_mode:
  bs=bootstrap.lstat();assert stat.S_ISREG(bs.st_mode)and not bootstrap.is_symlink()
  verify_resume_bootstrap(read_json(bootstrap),stat.S_IMODE(bs.st_mode),marker.exists(),os.environ,a,approval_sha)
 else:
  ms=marker.lstat();assert stat.S_ISREG(ms.st_mode)and not marker.is_symlink()and ms.st_size==0 and stat.S_IMODE(ms.st_mode)==0o600,'PQM_STOP deployment marker'
  assert os.environ.get('PQM_DISABLE_BACKGROUND_JOBS')=='1','PQM_STOP deployment background interlock'
  for k in('PQM_ENABLE_SCHEDULER','PQM_ENABLE_PROZORRO_SCHEDULER','PQM_ENABLE_VIOLATION_SCHEDULER','PQM_ENABLE_NAZK_SCHEDULER','PQM_ENABLE_GOOGLE'):
   assert os.environ.get(k)=='0','PQM_STOP deployment enable flag:'+k
 con=sqlite3.connect(DB.as_uri()+'?mode=ro',uri=True,timeout=1,isolation_level=None)
 try:
  con.execute('PRAGMA query_only=ON')
  # Exact pure verification UDF is taken from already source-verified target bytes.
  tree=ast.parse((Path('/app')/'edr_sync_v2.py').read_bytes());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='register_verification_sql_functions')
  ns={'re':re};exec(compile(ast.Module(body=[node],type_ignores=[]),'<pure-verification-UDF>','exec'),ns);ns['register_verification_sql_functions'](con)
  allowed={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_PRAGMA,sqlite3.SQLITE_RECURSIVE}
  con.set_authorizer(lambda op,b,c,d,e:sqlite3.SQLITE_OK if op in allowed else sqlite3.SQLITE_DENY)
  deadline=time.monotonic()+30;con.set_progress_handler(lambda:1 if time.monotonic()>deadline else 0,1000)
  schema=schema_identity(con)
  acceptable=[a['ProjectionBeforeSchemaSHA256'],a['ProjectionAfterSchemaSHA256']]
  assert all(re.fullmatch('[0-9a-f]{64}',h)for h in acceptable)
  assert schema in ([acceptable[1]]if(normal_mode or bootstrap_mode)else acceptable),'PQM_STOP schema outside accepted restored-copy projection'
  jobs=dict(con.execute('SELECT job_key,enabled FROM scheduler_job_settings'));features=dict(con.execute('SELECT feature_key,enabled FROM runtime_feature_settings'))
  if normal_mode:
   assert jobs==a['InitialJobs']and features==a['InitialRuntimeFeatures'],'PQM_STOP initial enabled state not restored'
  else:
   assert not any(jobs.values())and not any(features.values()),'PQM_STOP effective automation not paused'
   assert not con.execute("SELECT 1 FROM scheduler_job_state WHERE last_status IN('running','started') LIMIT 1").fetchone()
   assert not con.execute('SELECT 1 FROM scheduler_job_leases LIMIT 1').fetchone(),'PQM_STOP lease held'
  assert con.total_changes==0 and not con.in_transaction
 finally:con.close()
 print(json.dumps({'Result':'PQM_STARTUP_GUARDS_PASS','Commit':COMMIT,'Source':source,'Phase':'NORMAL_OPERATION_APPROVED'if normal_mode else('NORMAL_RESUME_BOOTSTRAP_APPROVED'if bootstrap_mode else'PAUSED_DEPLOYMENT'),'SchemaSHA256':schema,'ManualDDL_DML':0,'AutomationChanges':0,'Postconditions':'Actual stock init idempotence and exact data/file projection require external postdeployment barrier; not asserted by this precheck'}),flush=True)

# Exact accepted V32.9 storage-classifier definitions retained.
def _storage_mounts(text):
    rows = []
    unescape = lambda value: re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), value)
    for line in text.splitlines():
        left, separator, right = line.partition(" - ")
        a, b = left.split(), right.split()
        if not separator or len(a) < 6 or len(b) < 3:
            raise RuntimeError("PQM_STOP unreadable storage mountinfo record")
        root, point = unescape(a[3]), unescape(a[4])
        if not root.startswith("/") or not point.startswith("/"):
            raise RuntimeError("PQM_STOP nonabsolute storage mountinfo path")
        rows.append({"id": a[0], "device": a[2], "root": root,
                     "mountpoint": point, "fstype": b[0], "source": unescape(b[1])})
    if len([r for r in rows if r["mountpoint"] == "/"]) != 1:
        raise RuntimeError("PQM_STOP ambiguous namespace root mount")
    return rows

def _storage_profile(meta, mounts):
    target = "/var/data"
    if (not meta["exists"] or not meta["is_dir"] or meta["is_symlink"]
            or meta["resolved"] != target):
        raise RuntimeError("PQM_STOP unexpected data-directory identity")
    if meta["nonempty"]:
        raise RuntimeError("PQM_STOP data directory is not empty; no test execution")
    for row in mounts:
        point = row["mountpoint"]
        if point.startswith(target + "/"):
            raise RuntimeError("PQM_STOP descendant mount in data directory")
        if point not in ("/", target) and target.startswith(point.rstrip("/") + "/"):
            raise RuntimeError("PQM_STOP unknown ancestor mount covers data directory")
    exact = [r for r in mounts if r["mountpoint"] == target]
    if not exact:
        if meta["device"] != meta["root_device"]:
            raise RuntimeError("PQM_STOP data/root device mismatch without mount evidence")
        return "EMPTY_IMAGE_DIRECTORY"
    if len(exact) != 1 or exact[0]["device"] != meta["device_identity"]:
        raise RuntimeError("PQM_STOP stacked or inconsistent data mount")
    row = exact[0]
    placeholder = re.fullmatch(
        r"(?P<base>/(?:var/lib/)?kubelet/pods/[0-9a-f-]+/volumes/kubernetes\.io~empty-dir)"
        r"/dsk-da7vmitg1s2s73fim1cg/data",
        row["root"],
    )
    if placeholder:
        temporary = [r for r in mounts if r["mountpoint"] == "/tmp"]
        if (len(temporary) != 1
                or temporary[0]["root"] != placeholder["base"] + "/tmp"
                or row["fstype"] not in ("ext4", "xfs", "tmpfs")
                or any(row[key] != temporary[0][key] for key in ("device", "fstype", "source"))):
            raise RuntimeError("PQM_STOP unconfirmed Render disk placeholder backing")
        return "EMPTY_RENDER_DISK_PLACEHOLDER"
    emptydir = re.fullmatch(
        r"/var/lib/kubelet/pods/[0-9a-f-]+/volumes/kubernetes\.io~empty-dir/[A-Za-z0-9_.-]+",
        row["root"],
    )
    if emptydir and row["fstype"] in ("ext4", "xfs", "tmpfs"):
        return "EMPTY_KUBERNETES_EMPTYDIR"
    if row["fstype"] == "tmpfs" and row["source"] == "tmpfs" and row["root"] == "/":
        return "EMPTY_TMPFS"
    raise RuntimeError("PQM_STOP persistent or unclassified data mount; no test execution")

