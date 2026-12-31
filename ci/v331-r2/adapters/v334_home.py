"""Separate-browser private HOME, exact controller binding; no product/browser source changes."""
from pathlib import Path
import hashlib,json,os,re,shutil,stat,subprocess,sys,tempfile,threading,time,traceback
from r2_runtime import source,snapshot_source,hold
from r2_job_context import root_owner,browser_private_paths

def browser_environment(before,home):
    owner,parent=root_owner()
    assert parent['phase']=='reg0814'and parent['role']=='backend'and parent['case']['id']=='reg0814','REG08_HOME_PARENT_CONTEXT'
    home,tmp=browser_private_paths(home,create=True)
    env=dict(before);env.update(HOME=str(home),TMPDIR=str(tmp),TMP=str(tmp),TEMP=str(tmp))
    assert {k:v for k,v in env.items()if k not in('HOME','TMPDIR','TMP','TEMP')}=={k:v for k,v in before.items()if k not in('HOME','TMPDIR','TMP','TEMP')},'BROWSER_UNRELATED_ENVIRONMENT'
    return env

OUT=Path('/evidence');PREFIX='pqm-v330-home-'
KEYS=('HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME','XDG_RUNTIME_DIR','TMPDIR','TMP','TEMP','CHROME_CONFIG_HOME','CHROME_USER_DATA_DIR','BREAKPAD_DUMP_LOCATION','PQM_V330_CHROMIUM')
PHASE='reg0814'
EXPECTED=['/execution/v334_reg0814.py','--output','/evidence/gate']

def check(ok,why):
    if not ok:raise ValueError(why)

def save(path,d):
    p=Path(path);q=p.with_name(p.name+'.writing');q.write_text(json.dumps(d,indent=2)+'\n');os.replace(q,p)

def state(path):
    p=Path(path);s=p.lstat();v=os.statvfs(p)
    return {'path':str(p),'uid':s.st_uid,'gid':s.st_gid,'mode':oct(stat.S_IMODE(s.st_mode)),'device':s.st_dev,'inode':s.st_ino,'directory':stat.S_ISDIR(s.st_mode),'symlink':p.is_symlink(),'writable':os.access(p,os.W_OK),'readonlyFilesystem':bool(v.f_flag&os.ST_RDONLY)}

def write_probe(path,root):
    p=Path(path);check(p.resolve().is_relative_to(root)and not p.is_symlink(),'HOME_OWNED_WRITE_PATH')
    a=p/('.pqm-home-write-'+str(os.getpid()));b=a.with_name(a.name+'-renamed');before=state(p)
    check(before['uid']==before['gid']==10001 and before['mode']=='0o700'and not before['readonlyFilesystem'],'HOME_DIRECTORY_IDENTITY')
    with a.open('xb')as f:f.write(b'PQM HOME write proof\n');f.flush();os.fsync(f.fileno())
    a.rename(b);b.unlink()
    return {'status':'PASS','before':before,'after':state(p),'operations':['exclusive-create','write','fsync','rename','unlink']}

def descendants():
    parents={}
    for p in Path('/proc').iterdir():
        if p.name.isdigit():
            try:parents[int(p.name)]=int(next(l.split(':',1)[1]for l in(p/'status').read_text().splitlines()if l.startswith('PPid:')))
            except (OSError,ValueError,StopIteration):pass
    own={os.getpid()}
    while True:
        new={p for p,pp in parents.items()if pp in own}-own
        if not new:break
        own|=new
    rows=[]
    for pid in sorted(own-{os.getpid()}):
        p=Path('/proc')/str(pid)
        try:
            d=dict(l.split(':',1)for l in(p/'status').read_text().splitlines()if':'in l)
            row={'pid':pid,'ppid':int(d['PPid']),'name':d['Name'].strip(),'state':d['State'].strip(),'uid':d['Uid'].split(),'gid':d['Gid'].split()}
            try:row['cmdline']=[v.decode(errors='replace')for v in(p/'cmdline').read_bytes().split(b'\0')if v]
            except OSError:row['cmdline']=[]
            try:
                env=dict(v.split(b'=',1)for v in(p/'environ').read_bytes().split(b'\0')if b'='in v)
                row['env']={k:env[k.encode()].decode(errors='replace')if k.encode()in env else None for k in KEYS}
            except OSError:row['environment']='NOT_CAPTURED'
            try:row['exe']=os.readlink(p/'exe')
            except OSError:row['exe']='NOT_CAPTURED'
            rows.append(row)
        except (OSError,KeyError,ValueError):pass
    return rows

def roles(rows,home,*,wrapper_pid=None,environment=None):
    # Capture can span parent exit/reparenting; traverse observed edges, not direct PPid.
    owned={wrapper_pid}if wrapper_pid is not None else set()
    if wrapper_pid is not None:
        while True:
            more={r['pid']for r in rows if r['ppid']in owned}-owned
            if not more:break
            owned|=more
    out={k:set()for k in('controller','driver','chromium')}
    for r in rows:
        if r.get('env',{}).get('HOME')!=home or r['uid']!=['10001']*4 or r['gid']!=['10001']*4:continue
        if wrapper_pid is not None and r['pid']not in owned:continue
        cmd=r.get('cmdline',[]);exe=r.get('exe','')
        relevant='/execution/v334_reg0814.py'in cmd or exe.endswith('/playwright/driver/node')or(exe=='/usr/lib/chromium/chromium'and not any('--type='in a for a in cmd))
        if relevant and environment is not None:
            for k,v in r['env'].items():
                if k not in KEYS or k=='HOME' or v==environment.get(k):continue
                # The unchanged child adapter relocates only these three tmp paths.
                child_tmp=k in('TMPDIR','TMP','TEMP')and isinstance(v,str)and re.fullmatch(r'/tmp/pqm-v330-child-[A-Za-z0-9_-]+/tmp(?:/pqm-v330-child-[A-Za-z0-9_-]+/tmp)*',v)is not None
                check(child_tmp,'HOME_ONLY_RUNTIME_CONTRACT')
        if '/execution/v334_reg0814.py'in cmd:out['controller'].add(r['pid'])
        if exe.endswith('/playwright/driver/node'):out['driver'].add(r['pid'])
        if exe=='/usr/lib/chromium/chromium'and not any('--type='in a for a in cmd):out['chromium'].add(r['pid'])
    return {k:sorted(v)for k,v in out.items()}

def observe(stop,rows,errors):
    last={}
    try:
        with(OUT/'HOME-PROCESSES.jsonl').open('x')as f:
            while not stop.wait(.01):
                for r in descendants():
                    s=json.dumps(r,sort_keys=True)
                    if last.get(r['pid'])!=s:f.write(json.dumps({'observedAt':time.time(),'process':r})+'\n');f.flush();rows.append(r);last[r['pid']]=s
    except BaseException as e:errors.append(repr(e))

def nonhome(env):return hashlib.sha256(json.dumps(sorted((k,v)for k,v in env.items()if k!='HOME')).encode()).hexdigest()

def main():
    check(sys.platform.startswith('linux')and os.getuid()==os.getgid()==10001 and os.getpid()==1,'HOME_LINUX_UID10001_PID1');check(Path.cwd()==Path('/candidate'),'HOME_CWD_APP')
    ctx=json.loads((OUT/'CONTEXT.json').read_bytes());check(ctx['phase']=='reg0814'and ctx['role']=='backend'and ctx['case']['id']=='reg0814' and ctx['phase']==PHASE,'HOME_TARGET_CONTEXT');before_source=source();save(OUT/'SOURCE-BEFORE.json',before_source)
    before=dict(os.environ);default=state(before['HOME']);root=home=None;stop=threading.Event();thread=None;observed=[];errors=[];exitcode=1;proc=None
    record={'status':'FAIL','context':ctx,'startedAt':time.time(),'uid':os.getuid(),'gid':os.getgid(),'cwd':os.getcwd(),'command':EXPECTED,'defaultHomeBefore':default,'defaultHomeModified':False,'otherEnvironmentSHA256':nonhome(before),'scriptSHA256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'scriptStat':state(__file__),'wrapperPID':os.getpid()}
    try:
        check(default['readonlyFilesystem']and not default['writable']and state('/app')['readonlyFilesystem'],'HOME_ROOT_SOURCE_READONLY')
        mounts=[l.split()for l in Path('/proc/self/mountinfo').read_text().splitlines()if l.split()[4]=='/tmp'];check(len(mounts)==1 and mounts[0][mounts[0].index('-')+1]=='tmpfs'and{'rw','nosuid','nodev'}<=set(mounts[0][5].split(',')),'HOME_TMPFS_IDENTITY');record['tmpMount']=mounts[0]
        root=Path(tempfile.mkdtemp(prefix=PREFIX,dir='/tmp'));home=root/'home';home.mkdir(mode=0o700)
        for d in(home/'.config',home/'.cache',home/'.local',home/'.local/share'):d.mkdir(mode=0o700)
        private=browser_environment(before,home);os.environ.clear();os.environ.update(private)
        record.update(root=state(root),home=state(home),writeProofs=[write_probe(p,root)for p in(root,home,home/'.config',home/'.cache',home/'.local/share',home/'tmp')])
        changed=sorted(k for k in set(before)|set(os.environ)if before.get(k)!=os.environ.get(k))
        check(changed==['HOME','TEMP','TMP','TMPDIR']and dict(os.environ)==private and nonhome({k:v for k,v in os.environ.items()if k not in('TEMP','TMP','TMPDIR')})==nonhome({k:v for k,v in before.items()if k not in('TEMP','TMP','TMPDIR')}),'HOME_PRIVATE_ENVIRONMENT_DELTA');record.update(changedKeys=changed,environment={k:os.environ.get(k)for k in KEYS},expanduser=os.path.expanduser('~'))
        thread=threading.Thread(target=observe,args=(stop,observed,errors),daemon=True);thread.start()
        with(OUT/'client.stdout.log').open('wb')as out,(OUT/'client.stderr.log').open('wb')as err:
            proc=subprocess.Popen([sys.executable,'-B',*EXPECTED],cwd='/candidate',stdout=out,stderr=err);record['controllerPID']=proc.pid;exitcode=proc.wait(timeout=json.loads(Path('/execution/contract.json').read_bytes())['v334']['reg0814DeadlineSeconds']-10)
        observed_roles=roles(observed,str(home),wrapper_pid=os.getpid(),environment=record['environment']);check(all(observed_roles.values()),'HOME_ACTUAL_CONTROLLER_DRIVER_CHROMIUM');record['effectiveInheritance']=observed_roles
        from wheel_checkpoint import causal_scope,verify_causal_gate
        if causal_scope():
            from r2_runtime import CFG,sha
            result=verify_causal_gate(OUT/'gate',ctx['owner'],before_source,sha('/execution/execution-manifest.json'))
            check(exitcode==(0 if result['originalAssertion']=='PASS'else 1),'CAUSAL_ORIGINAL_CHILD_EXIT')
            record.update(diagnosticValidation='PASS_EXACT_CAUSAL_SCOPE',diagnosticScopeSHA256=sha('/execution/wheel-causal-scope.json'))
        else:
            check(exitcode==0,'NATIVE_PREVIEW_CLIENT_EXIT');check(json.loads((OUT/'gate/GATE-RESULT.json').read_bytes())['status']=='PASS','NATIVE_PREVIEW_PRIMARY_PASS')
        crash=home/'.config/chromium/Crash Reports';check(crash.is_dir(),'HOME_ACTUAL_CRASHPAD_DIRECTORY');record['crashpadWrite']=write_probe(crash,root);record['status']='PASS'
    except BaseException as e:record['primaryError']=type(e).__name__+': '+str(e);traceback.print_exc();exitcode=exitcode or 1
    finally:
        if proc is not None and proc.poll()is None:
            try:proc.terminate();proc.wait(timeout=10)
            except BaseException as e:errors.append(repr(e));proc.kill();proc.wait(timeout=10)
        stop.set()
        if thread is not None:
            thread.join(5)
            if thread.is_alive():errors.append('HOME_OBSERVER_NOT_STOPPED')
        try:
            if root is not None:check(root.parent==Path('/tmp')and root.name.startswith(PREFIX)and not root.is_symlink(),'HOME_OWNED_CLEANUP');shutil.rmtree(root)
            record['runtimeRemoved']=root is not None and not root.exists();os.environ.clear();os.environ.update(before);after=source();save(OUT/'SOURCE-AFTER.json',after);check(after==before_source,'HOME_SOURCE_UNCHANGED');save(OUT/'SOURCE-INVENTORY-AFTER.json',snapshot_source())
        except BaseException as e:errors.append(repr(e))
        record.update(childExitCode=proc.returncode if proc else None,cleanupErrors=errors,finishedAt=time.time())
        if errors or exitcode:record['status']='FAIL';exitcode=exitcode or 1
        save(OUT/'HOME-RUNTIME.json',record);save(OUT/'TRANSPORT-RESULT.json',{'status':record['status'],'context':ctx,'nativeScript':EXPECTED[0],'nativeArgs':EXPECTED[1:],'nativeExitCode':exitcode,'finishedAt':time.time(),'holdOutsideMeasuredWorkload':True})
    return hold(exitcode)
if __name__=='__main__':raise SystemExit(main())
