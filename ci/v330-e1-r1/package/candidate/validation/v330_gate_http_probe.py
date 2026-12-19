"""Actual authenticated officer PATCH + SQLite readback; no mutation replay."""
import json,time,threading,urllib.request
class OfficerProbe:
    def __init__(self,server,url,code):
        self.server,self.url,self.code=server,url,code;self.stop_event=threading.Event();self.samples=[];self.errors=[];self.started=None;self.finished=None
        request=urllib.request.Request(url+'/api/login',data=json.dumps({'username':'v330.officer','password':'LocalV330FixtureOnly!'}).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=90) as response:
            assert response.status==200;self.cookie=response.headers['Set-Cookie'].split(';')[0]
        self.thread=threading.Thread(target=self.writer,name='v330-owned-officer-probe')
    def start(self):self.started=time.monotonic();self.thread.start()
    def writer(self):
        i=0
        while not self.stop_event.wait(.01):
            i+=1;note='Ізольований запис УО '+str(i);began=time.monotonic()
            try:
                q=urllib.request.Request(self.url+'/api/suppliers/'+self.code+'/note',data=json.dumps({'note':note}).encode(),method='PATCH',headers={'Content-Type':'application/json','Cookie':self.cookie})
                with urllib.request.urlopen(q,timeout=90) as response:status=response.status;body=json.load(response)
                with self.server.db() as con:stored=con.execute('SELECT note FROM supplier_notes WHERE supplier_code=?',(self.code,)).fetchone()[0]
                assert status==200 and stored==note,(status,stored,note)
                self.samples.append({'request':note,'status':status,'stored':stored,'began':began,'seconds':time.monotonic()-began})
            except Exception as exc:self.errors.append({'request':note,'error':str(exc),'began':began})
    def stop(self):
        self.finished=time.monotonic();self.stop_event.set();self.thread.join(95)
        if self.thread.is_alive():raise RuntimeError('Owned officer probe has not stopped')
    def report(self):
        return {'status':'PASS' if self.samples and not self.errors else 'FAIL','actualWrites':len(self.samples),'storedValuesCheckedAfterEvery200':True,'maxSeconds':max((s['seconds'] for s in self.samples),default=0),'samples':self.samples,'errors':self.errors,'clientTimeoutSeconds':90,'sameAsIndependentProtocolTimeout':True,'mutationReplay':False}
