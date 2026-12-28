"""Prepared recovery hold, NOT an application server and NOT authorized to run now.
Keeps attached-disk runtime/SSH alive without opening SQLite. Never restores data
or launches the application automatically, including after marker removal.
"""
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json,os,stat
from pqm_prod_ops_v332_seasonal import SERVICE,COMMIT,DATA,environment,authorization,verify_product,read_json
def main():
 environment();c,a,approval_sha=authorization();verify_product(c)
 path=DATA/'.pqm-recovery-hold-v332.json';s=path.lstat()
 assert path.resolve()==path and not path.is_symlink()and stat.S_ISREG(s.st_mode)and stat.S_IMODE(s.st_mode)==0o600
 decision=read_json(path)
 assert decision['Service']==SERVICE and decision['Commit']==COMMIT and decision['Action']=='RECOVERY_HOLD'and decision['OwnerDecisionID']
 assert decision['ApprovedReleaseSHA256']==approval_sha
 class HoldHandler(BaseHTTPRequestHandler):
  def do_GET(self):
   # Only liveness endpoints return200. ok/application_ready remain false.
   status=200 if self.path.split('?',1)[0]in('/','/api/health')else 503
   body=json.dumps({'ok':False,'application_ready':False,'status':'RECOVERY_HOLD','business_operations':'DISABLED','database_opened':False}).encode()
   self.send_response(status);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
  def do_POST(self):self.send_error(503)
  do_PATCH=do_POST;do_PUT=do_POST;do_DELETE=do_POST
  def log_message(self,*args):pass
 print(json.dumps({'Result':'RECOVERY_HOLD_ONLY','Commit':COMMIT,'OwnerDecisionID':decision['OwnerDecisionID'],'WorkingDBIO':0,'ApplicationStartup':False,'AutomaticRestoreOrApplicationResume':False}),flush=True)
 ThreadingHTTPServer(('0.0.0.0',int(os.environ.get('PORT','10000'))),HoldHandler).serve_forever()
if __name__=='__main__':main()
