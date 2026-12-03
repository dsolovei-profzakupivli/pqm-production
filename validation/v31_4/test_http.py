import unittest,json,time,threading,urllib.request,urllib.error
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from validation.v31_4.fixtures import f,reset,contract,registry

class HTTPTests(unittest.TestCase):
 def setUp(self):
  self.c=reset();self.addCleanup(self.c.close)
  for k,v in [('SANDBOX_MODE',True),('SAFE_MODE',True),('AUTH_ENABLED',True)]:self.enterContext(patch.object(f.server,k,v))
  self.cookie='v314-synthetic-session'
  f.server.AUTH_SESSIONS[self.cookie]={'username':'fixture','expires_at':time.time()+600,'last_seen':time.time(),'last_seen_persisted':time.time()}
  self.addCleanup(f.server.AUTH_SESSIONS.pop,self.cookie,None)
  self.http=ThreadingHTTPServer(('127.0.0.1',0),f.server.Handler);self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start();self.addCleanup(self.stop)
 def stop(self):self.http.shutdown();self.http.server_close();self.thread.join(3)
 def get(self,cookie=True,query=''):
  req=urllib.request.Request('http://127.0.0.1:'+str(self.http.server_port)+'/api/edr-monitoring'+query,headers={'Cookie':f.server.AUTH_COOKIE+'='+self.cookie} if cookie else {})
  try:r=urllib.request.urlopen(req,timeout=10)
  except urllib.error.HTTPError as e:r=e
  with r:return r.status,json.loads(r.read())
 def test_auth_before_hit_miss_and_revocation(self):
  self.assertEqual(self.get(False)[0],401);self.assertEqual(self.get()[0],200)
  self.assertEqual(self.get(False)[0],401)
  self.c.execute("UPDATE auth_users SET active=0 WHERE username='fixture'");self.c.commit();self.assertEqual(self.get()[0],401)
 def test_officer_normal_registry_preserved(self):
  self.c.execute("UPDATE auth_users SET officer_id=NULL WHERE username='sandbox.officer'")
  self.c.execute("UPDATE auth_users SET role='officer',officer_id=1 WHERE username='fixture'");self.c.commit()
  status,data=self.get();self.assertEqual(status,200);self.assertEqual(data['total'],2)
 def test_503_no_empty_success_recovery(self):
  self.assertEqual(self.get()[0],200)
  name=next(k for k in contract.PLAN['objects'] if k!=contract.TABLE);self.c.execute('DROP TRIGGER '+name);self.c.commit()
  status,data=self.get();self.assertEqual(status,503);self.assertTrue(data['retryable']);self.assertEqual(data['error'],contract.Unavailable.public_message);self.assertNotIn('items',data)
  self.c.execute(contract.PLAN['objects'][name]);self.c.commit();self.assertEqual(self.get()[0],200)
 def test_disconnect_does_not_release_running_builder(self):
  import socket
  entered=threading.Event();release=threading.Event();finished=threading.Event();native=registry.load
  def load(*args):
   entered.set()
   if not release.wait(5):raise AssertionError('Unreleased synthetic build')
   try:return native(*args)
   finally:finished.set()
  client=socket.create_connection(('127.0.0.1',self.http.server_port),timeout=3)
  with patch.object(registry,'load',side_effect=load):
   try:
    request=('GET /api/edr-monitoring HTTP/1.1\r\nHost: localhost\r\nCookie: '+f.server.AUTH_COOKIE+'='+self.cookie+'\r\nConnection: close\r\n\r\n').encode()
    client.sendall(request);self.assertTrue(entered.wait(3));client.close()
    self.assertIsNotNone(registry.CACHE.flight)
   finally:client.close();release.set()
   self.assertTrue(finished.wait(5));until=time.monotonic()+3
   while registry.CACHE.flight is not None and time.monotonic()<until:time.sleep(.001)
   self.assertIsNone(registry.CACHE.flight)
  self.assertEqual(self.get()[0],200)
 def test_input_error_stays_400(self):self.assertEqual(self.get(query='?sort=unknown')[0],400)
 def test_http_committed_update_changes_next_result(self):
  status,before=self.get();self.c.execute("UPDATE supplier_edr_profiles SET full_name='AFTER-HTTP'");self.c.commit()
  status,after=self.get();self.assertEqual(status,200);self.assertTrue(all(x['supplier_name']=='AFTER-HTTP' for x in after['items']))
  self.assertNotEqual(before['items'],after['items'])
if __name__=='__main__':unittest.main()
