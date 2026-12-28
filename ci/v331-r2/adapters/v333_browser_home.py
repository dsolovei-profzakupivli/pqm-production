"""Per-observation private Chrome HOME; unchanged native application context."""
from pathlib import Path
from contextlib import contextmanager
import json,os,shutil,tempfile
from r2_job_context import root_owner,browser_private_paths

def prepare_environment(before,home):
 home,tmp=browser_private_paths(home,create=True)
 assert not any(before.get(k)for k in('XDG_CONFIG_HOME','XDG_CACHE_HOME','CHROME_CONFIG_HOME')),'OBSERVER_UNTRUSTED_CONFIG_HOME'
 env=dict(before);env.update(HOME=str(home),TMP=str(tmp),TEMP=str(tmp),TMPDIR=str(tmp))
 assert {k:v for k,v in env.items()if k not in('HOME','TMP','TEMP','TMPDIR')}=={k:v for k,v in before.items()if k not in('HOME','TMP','TEMP','TMPDIR')},'OBSERVER_UNRELATED_ENVIRONMENT'
 return env

@contextmanager
def private_browser_environment(output):
 owner,parent=root_owner();assert parent['phase']=='v333-contracts'and parent['role']=='backend'and parent['case']['id']=='v333-contracts','OBSERVER_PARENT_CONTEXT'
 assert os.getuid()==os.getgid()==10001,'OBSERVER_UID'
 root=Path(tempfile.mkdtemp(prefix='pqm-v330-home-',dir='/tmp')).resolve();root.chmod(0o700);home=root/'home';home.mkdir(mode=0o700)
 record={'owner':owner,'observerPID':os.getpid(),'UID':os.getuid(),'GID':os.getgid(),'home':str(home),'tmp':str(home/'tmp'),'privateModes':'0700','changedKeys':['HOME','TEMP','TMP','TMPDIR'],'cleanupComplete':False}
 try:
  env=prepare_environment(os.environ,home);record['environment']={k:env[k]for k in('HOME','TEMP','TMP','TMPDIR')}
  yield env
 finally:
  assert root.parent==Path('/tmp').resolve()and root.name.startswith('pqm-v330-home-')and not root.is_symlink()and root.stat().st_uid==root.stat().st_gid==10001,'OBSERVER_CLEANUP_BOUNDARY'
  shutil.rmtree(root);record['cleanupComplete']=not root.exists()
  (Path(output)/'BROWSER-HOME.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
