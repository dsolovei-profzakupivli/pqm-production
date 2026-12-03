import sys,os,threading,subprocess,shutil
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from validation.v31_4.fixtures import f,reset
import time
import sandbox_runtime

def main():
 out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True);c=reset()
 for i in range(15601):
  code=str(30000000+i);sid='browser-'+code
  c.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES(?,'f-11111111',?,'SYNTHETIC','2026-10-22',?,'{}','fixture')",(sid,code,'q-'+sid))
  c.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) VALUES(?,'f-11111111',?,'active','2026-10-23','{}','fixture')",('q-'+sid,sid))
 c.execute("UPDATE frameworks SET dk_code='77770000-1' WHERE id='f-22222222'")
 c.commit();cookie='v314-browser-local'
 f.server.AUTH_SESSIONS[cookie]={'username':'fixture','expires_at':time.time()+600,'last_seen':time.time(),'last_seen_persisted':time.time()}
 http=f.server.ThreadingHTTPServer(('127.0.0.1',0),f.server.Handler);thread=threading.Thread(target=http.serve_forever,daemon=True)
 try:
  with patch.object(f.server,'SANDBOX_MODE',True),patch.object(f.server,'SAFE_MODE',True),patch.object(f.server,'sandbox_runtime',sandbox_runtime,create=True):
   thread.start()
   env={**os.environ,'PQM_V314_OUTPUT':str(out),'PQM_V314_COOKIE':cookie,'PQM_V314_COOKIE_NAME':f.server.AUTH_COOKIE,'PQM_V314_URL':'http://127.0.0.1:'+str(http.server_port)}
   subprocess.run([shutil.which('node'),str(Path(__file__).with_name('browser.cjs'))],env=env,cwd=ROOT,check=True)
   subprocess.run([shutil.which('node'),str(Path(__file__).with_name('browser_full.cjs'))],env=env,cwd=ROOT,check=True)
 finally:http.shutdown();http.server_close();thread.join(3);c.close();f.server.AUTH_SESSIONS.pop(cookie,None)
if __name__=='__main__':main()
