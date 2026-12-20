"""One isolated diagnostic A/B pair; no fixtures, business tests or source writes."""
from pathlib import Path
import argparse,hashlib,importlib.metadata,json,os,pwd,re,shutil,signal,stat,subprocess,sys,tempfile,threading,time,traceback
OUT=Path('/evidence');MANIFEST='/gate-provenance/VALIDATION-MANIFEST.json';MANIFEST_SHA='444637cfdefe078ed37a1a01f7a857ab08377a4438596a4e1c237b94990f1bd3'
KEYS=('HOME','XDG_CONFIG_HOME','XDG_CACHE_HOME','XDG_DATA_HOME','XDG_RUNTIME_DIR','TMPDIR','TMP','TEMP','CHROME_CONFIG_HOME','CHROME_USER_DATA_DIR','BREAKPAD_DUMP_LOCATION','PQM_V330_CHROMIUM')
def check(ok,why):
    if not ok:raise ValueError(why)
def save(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.writing');tmp.write_text(json.dumps(data,indent=2)+'\n');os.replace(tmp,path)
def allowed_env(env):return {k:env.get(k)for k in KEYS}
def env_diff(a,b):return {k for k in set(a)|set(b)if a.get(k)!=b.get(k)}
def state(path):
    path=Path(path);out={'path':str(path),'exists':path.exists(),'symlink':path.is_symlink()}
    try:
        s=path.lstat();v=path.stat();fs=os.statvfs(path);out.update(uid=s.st_uid,gid=s.st_gid,mode=oct(stat.S_IMODE(s.st_mode)),directory=stat.S_ISDIR(v.st_mode),readable=os.access(path,os.R_OK),writable=os.access(path,os.W_OK),searchable=os.access(path,os.X_OK),device=v.st_dev,inode=v.st_ino,readonlyFilesystem=bool(fs.f_flag&os.ST_RDONLY))
    except OSError as e:out['diagnostic']=type(e).__name__+': '+str(e)
    return out
def paths():
    home=Path.home();config=Path(os.environ.get('CHROME_CONFIG_HOME')or os.environ.get('XDG_CONFIG_HOME')or home/'.config');cache=Path(os.environ.get('XDG_CACHE_HOME')or home/'.cache');data=Path(os.environ.get('XDG_DATA_HOME')or home/'.local/share')
    return {'home':state(home),'config':state(config),'cache':state(cache),'data':state(data),'runtime':state(os.environ['XDG_RUNTIME_DIR'])if os.environ.get('XDG_RUNTIME_DIR')else 'UNSET_NO_ASSUMED_FALLBACK','candidateCrashpad':state(config/'chromium/Crash Reports'),'candidateCrashpadBasis':'upstream default config rule; actual existence/stat recorded, handler argv separate','tmp':state(tempfile.gettempdir()),'evidence':state(OUT),'ancestors':[state(p)for p in [home,*list(home.parents)[:3]]]}
def context():
    p=pwd.getpwuid(os.geteuid());return {'pid':os.getpid(),'ppid':os.getppid(),'uid':os.getuid(),'euid':os.geteuid(),'gid':os.getgid(),'egid':os.getegid(),'groups':os.getgroups(),'passwd':{'name':p.pw_name,'uid':p.pw_uid,'gid':p.pw_gid,'home':p.pw_dir,'shell':p.pw_shell},'env':allowed_env(os.environ),'expanduser':os.path.expanduser('~'),'cwd':os.getcwd(),'paths':paths()}
def write_probe(path,root):
    path=Path(path).resolve();root=Path(root).resolve();check(path.is_relative_to(root)and path.is_dir()and not path.is_symlink(),'WRITE_ONLY_OWNED_DIAGNOSTIC_TREE');s=path.stat();check(s.st_uid==s.st_gid==10001,'OWNED_DIRECTORY_UID_GID')
    a=path/('.pqm-write-'+str(os.getpid()));b=a.with_name(a.name+'-renamed');check(not a.exists()and not b.exists(),'WRITE_PROBE_EXCLUSIVE');before=state(path)
    with a.open('xb')as f:f.write(b'BRW2 owned write proof\n');f.flush();os.fsync(f.fileno())
    a.rename(b);b.unlink();return {'status':'PASS','before':before,'after':state(path),'operations':['exclusive-create','write','fsync','rename','unlink']}
def owned_root(path):
    path=Path(path).resolve();check(path.parent==Path('/tmp')and path.name.startswith('pqm-v330-brw2-')and path.stat().st_uid==10001,'OWNED_TMP_ROOT');return path
def controller(case,root):
    root=owned_root(root);folder=OUT/case;folder.mkdir(exist_ok=True);report={'case':case,'status':'ERROR','startup':False,'pageCreated':False,'pageClosed':False,'browserClosed':False,'cleanupErrors':[],'before':context()};browser=ctx=None
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright()as p:
            try:
                browser=p.chromium.launch(executable_path=os.environ['PQM_V330_CHROMIUM'],headless=True)
                report.update(startup=True,browserVersion=browser.version,connected=browser.is_connected());ctx=browser.new_context();page=ctx.new_page();page.goto('about:blank');check(page.url=='about:blank','BLANK_PAGE_ONLY');report['pageCreated']=True
                profiles={arg.split('=',1)[1]for d in descendants().values()for arg in d.get('cmdline',[])if isinstance(arg,str)and arg.startswith('--user-data-dir=')};report['activeProfiles']=[state(p)for p in sorted(profiles)];page.close();report['pageClosed']=True
            finally:
                if ctx is not None:
                    try:ctx.close()
                    except Exception as e:report['cleanupErrors'].append({'stage':'context-close','error':repr(e)})
                if browser is not None:
                    try:browser.close();report['browserClosed']=True
                    except Exception as e:report['cleanupErrors'].append({'stage':'browser-close','error':repr(e)})
        check(report['startup']and report['pageCreated']and report['pageClosed']and report['browserClosed']and not report['cleanupErrors'],'BROWSER_COMPLETE_LIFECYCLE');report['status']='PASS'
    except BaseException as e:report.update(status='ERROR',error=type(e).__name__+': '+str(e),traceback=traceback.format_exc());traceback.print_exc()
    finally:report['after']=context();save(folder/'controller.json',report)
    return 0 if report['status']=='PASS'else 1
def process_info(pid):
    p=Path('/proc')/str(pid);lines=(p/'status').read_text().splitlines();status={x.partition(':')[0]:x.partition(':')[2].strip()for x in lines};out={'pid':pid,'ppid':int(status['PPid']),'name':status['Name'],'state':status['State'],'uid':status.get('Uid'),'gid':status.get('Gid')}
    for name in ('cmdline','environ','exe'):
        try:
            if name=='cmdline':out[name]=[x.decode(errors='replace')for x in(p/name).read_bytes().split(b'\0')if x]
            elif name=='environ':env={x.split(b'=',1)[0].decode():x.split(b'=',1)[1].decode(errors='replace')for x in(p/name).read_bytes().split(b'\0')if b'='in x};out['env']=allowed_env(env)
            else:out[name]=os.readlink(p/name)
        except OSError as e:out[name]='NOT_CAPTURED:'+type(e).__name__
    return out
def descendants():
    parents={}
    for p in Path('/proc').iterdir():
        if p.name.isdigit():
            try:parents[int(p.name)]=int(next(l.split(':',1)[1]for l in(p/'status').read_text().splitlines()if l.startswith('PPid:')))
            except (OSError,KeyError,ValueError):pass
    own={os.getpid()};more=True
    while more:
        new={pid for pid,ppid in parents.items()if ppid in own}-own;more=bool(new);own|=new
    result={}
    for pid in own-{os.getpid()}:
        try:result[pid]=process_info(pid)
        except (OSError,KeyError,ValueError):pass
    return result
def observe(stop,folder):
    seen={};last={}
    with(folder/'process-observations.jsonl').open('w')as f:
        while not stop.wait(.01):
            for pid,d in descendants().items():
                key=json.dumps(d,sort_keys=True)
                if last.get(pid)!=key:f.write(json.dumps({'utc':time.time(),'process':d})+'\n');f.flush();last[pid]=key
                seen[pid]=d
    save(folder/'process-summary.json',{'ownDescendants':list(seen.values()),'missingShortLivedDetails':'NOT_CAPTURED; observer is best-effort, no ptrace/security changes'})
def source():
    sys.path.insert(0,'/app');from validation.v330_gate_source_v4 import verify
    d=verify('/app',MANIFEST,MANIFEST_SHA);check(d['effectiveTree']=='4471a83066f536e92c50d9758f864a0664ff903f'and d['effectiveFiles']==1471,'EXACT_SOURCE1471');return d
def decision(a,b,writable,unchanged,cleanup):
    if not(unchanged and cleanup and writable):return 'STOP_SAFETY_OR_PATH_PROOF'
    if a['report']['status']=='PASS':return 'INCONCLUSIVE_BASELINE_UNEXPECTED_PASS'
    if b['report']['status']!='PASS' or b['exitCode']!=0:return 'STOP_B_ERROR'
    if a['report']['status']=='ERROR'and 'chrome_crashpad_handler: --database is required'in a['stderr']and a['exitCode']!=0:return 'HOME_RELOCATION_SUFFICIENT_DIAGNOSTIC_ONLY'
    return 'INCONCLUSIVE_BASELINE_NOT_REPRODUCED'
def versions():
    p=subprocess.run(['dpkg-query','--show','--showformat=${Package} ${Version}\n','chromium','chromium-common'],capture_output=True,text=True);exe=Path('/usr/bin/chromium');scripts=[]
    for f in [exe,*sorted(Path('/etc/chromium.d').glob('*'))]:
        if f.is_file():
            body=f.read_bytes();scripts.append({'path':str(f),'stat':state(f),'readlink':str(f.resolve()),'sha256':hashlib.sha256(body).hexdigest(),'content':body.decode(errors='replace')if len(body)<128*1024 else 'BINARY_OR_LARGE; hash/stat only'})
    binary=Path('/usr/lib/chromium/chromium');return {'packageQuery':{'exitCode':p.returncode,'stdout':p.stdout,'stderr':p.stderr},'playwright':importlib.metadata.version('playwright'),'launcherScripts':scripts,'binary':{'path':str(binary),'stat':state(binary)},'ExtraChromiumVersionLaunches':0}
def run_pair():
    check(sys.platform.startswith('linux')and os.geteuid()==os.getegid()==10001,'LINUX_UID_GID10001');check(Path.cwd()==Path('/app'),'SAME_APP_CWD')
    check(not any(os.environ.get(k)for k in ('GH_TOKEN','GITHUB_TOKEN','GHCR_TOKEN','RENDER_API_KEY','DATABASE_URL')),'NO_LIVE_CREDENTIALS')
    context_in=json.loads((OUT/'PROBE-CONTEXT.json').read_bytes());check(context_in['image'].endswith('@sha256:d87d916c5c4db21cf61177505601bb3692e0e7d9c8cd2d25bb82da6c6d13abe6'),'PINNED_IMAGE_CONTEXT');save(OUT/'ENTRY-CONTEXT.json',context());save(OUT/'VERSIONS.json',versions())
    root=Path(tempfile.mkdtemp(prefix='pqm-v330-brw2-',dir='/tmp'));check(stat.S_IMODE(root.stat().st_mode)==0o700,'FRESH_ROOT_MODE0700');home=root/'home';tmp=root/'tmp';home.mkdir(mode=0o700);tmp.mkdir(mode=0o700)
    for p in (home/'.config',home/'.cache',home/'.local',home/'.local/share'):p.mkdir(mode=0o700)
    report={'status':'ERROR','context':context_in,'root':str(root),'cases':{},'cleanupErrors':[],'currentAcceptance':'NOT_RUN; diagnostic only'};before=None;owned_writes=[]
    try:
        before=source();save(OUT/'SOURCE-BEFORE.json',before)
        for p in (root,home,tmp,home/'.config',home/'.cache',home/'.local/share'):owned_writes.append(write_probe(p,root))
        env_a=dict(os.environ,TMPDIR=str(tmp),TMP=str(tmp),TEMP=str(tmp));env_b={**env_a,'HOME':str(home)};check(env_diff(env_a,env_b)=={'HOME'},'EXACT_HOME_ONLY_ENV_DIFFERENCE');save(OUT/'ENV-DIFF.json',{'changedKeys':sorted(env_diff(env_a,env_b)),'A':allowed_env(env_a),'B':allowed_env(env_b),'OtherValuesEqual':True})
        for case,env in [('A',env_a),('B',env_b)]:
            folder=OUT/case;folder.mkdir();stop=threading.Event();observer=threading.Thread(target=observe,args=(stop,folder),daemon=True);observer.start()
            try:
                with(folder/'controller.stdout.log').open('w')as out,(folder/'controller.stderr.log').open('w')as err:
                    p=subprocess.Popen([sys.executable,'-B',__file__,'controller',case,str(root)],env=env,cwd='/app',stdout=out,stderr=err,start_new_session=True)
                    try:code=p.wait(timeout=210)
                    except subprocess.TimeoutExpired:
                        os.killpg(p.pid,signal.SIGTERM)
                        try:code=p.wait(timeout=5)
                        except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);code=p.wait(timeout=5)
                        report['cleanupErrors'].append({'case':case,'error':'CONTROLLER_TIMEOUT_NO_RETRY'})
                result=json.loads((folder/'controller.json').read_bytes())if(folder/'controller.json').is_file()else{'status':'ERROR','error':'CONTROLLER_RESULT_NOT_CAPTURED'}
                stderr=(folder/'controller.stderr.log').read_text();report['cases'][case]={'exitCode':code,'report':result,'stderr':stderr};save(OUT/'PARTIAL-RESULT.json',report)
            finally:stop.set();observer.join(5)
            check(not result.get('cleanupErrors')and not report['cleanupErrors'],'CONTROLLER_CLEANUP_ERROR')
        bpaths=report['cases']['B']['report']['after']['paths'];checks=[]
        if report['cases']['B']['report']['status']=='PASS':
            for name in ('home','config','cache','candidateCrashpad'):
                path=Path(bpaths[name]['path']);check(path.exists()and path.is_relative_to(root),'B_PATH_NOT_CAPTURED:'+name);checks.append({'kind':name,'proof':write_probe(path,root)})
        save(OUT/'WRITE-PROOFS.json',{'initial':owned_writes,'afterB':checks,'defaultHomeModified':False})
        after=source();save(OUT/'SOURCE-AFTER.json',after);check(after==before,'SOURCE_CHANGED')
        report['diagnosticOutcome']=decision(report['cases']['A'],report['cases']['B'],bool(checks),after==before,not report['cleanupErrors']);report['status']='PASS'if report['diagnosticOutcome']=='HOME_RELOCATION_SUFFICIENT_DIAGNOSTIC_ONLY'else'INCONCLUSIVE'if report['diagnosticOutcome'].startswith('INCONCLUSIVE')else'FAIL'
    except BaseException as e:report.update(status='ERROR',diagnosticOutcome='STOP_DIAGNOSTIC_ERROR',error=repr(e),traceback=traceback.format_exc());traceback.print_exc()
    finally:
        try:
            if before is not None:
                after=source();save(OUT/'SOURCE-AFTER.json',after);check(after==before,'FINAL_SOURCE_CHANGED')
            # Reap only exited adopted descendants after all direct controllers are waited.
            for _ in range(100):
                try:
                    if os.waitpid(-1,os.WNOHANG)[0]==0:break
                except ChildProcessError:break
            alive=[d for d in descendants().values()if not d['state'].startswith('Z')];check(not alive,'OWNED_DESCENDANTS_STILL_ALIVE')
            check(owned_root(root)==root,'CLEANUP_OWNED_ROOT');save(OUT/'PATHS-BEFORE-CLEANUP.json',{'root':state(root),'home':state(home),'tmp':state(tmp),'tree':[state(p)for p in root.rglob('*')]});shutil.rmtree(root);check(not root.exists(),'OWNED_TMP_CLEANUP')
        except BaseException as e:report['cleanupErrors'].append({'stage':'final','error':repr(e)});report['status']='ERROR';report['diagnosticOutcome']='STOP_CLEANUP_OR_SOURCE'
        save(OUT/'CLEANUP.json',{'status':'PASS'if not report['cleanupErrors']else'ERROR','errors':report['cleanupErrors'],'runtimeRemoved':not root.exists(),'sourceUnchanged':before is not None and json.loads((OUT/'SOURCE-AFTER.json').read_bytes())==before if(OUT/'SOURCE-AFTER.json').exists()else False})
        save(OUT/'RESULT.json',report)
    return 0 if report['status']=='PASS'else 2 if report['status']=='INCONCLUSIVE'else 1
def main():
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['pair','controller']);p.add_argument('case',nargs='?');p.add_argument('root',nargs='?');a=p.parse_args()
    return run_pair()if a.mode=='pair'else controller(a.case,a.root)
if __name__=='__main__':raise SystemExit(main())
