"""10,000 suppliers over genuine HTTP, file SQLite and whole-range Google fixture."""
import json,sys,time,urllib.request,urllib.parse
from pathlib import Path
import v330_fixture as f
OUT=Path(sys.argv[1]).resolve();size=10000;result={};service=None
try:
    f.install_transport()
    with f.server.db() as con:
        for i in range(size):f.seed(con,f'{30000000+i:08}',commit=False)
    f.GOOGLE_ROWS['ЮО']=[f.cells(f'{30000000+i:08}',I='2026-12-16T12:00:00.123+02:00',M='Оновлена примітка') for i in range(size)]
    service,thread,url=f.http_service();cookie=''
    def request(path,body=None):
        global cookie
        req=urllib.request.Request(url+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json','Cookie':cookie})
        with urllib.request.urlopen(req,timeout=60) as response:
            if path=='/api/login':cookie=response.headers['Set-Cookie'].split(';')[0]
            raw=response.read();return response.status,json.loads(raw),len(raw)
    assert request('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})[0]==200
    def wait_for(phase):
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            code,data,count=request('/api/supplier-edr-sync-status?sheet='+urllib.parse.quote('ЮО'))
            if data['phase'] in phase:return data,count
            time.sleep(.15)
        raise RuntimeError('HTTP scale timeout')
    start=time.perf_counter();assert request('/api/supplier-edr-sync/preview',{'sheet':'ЮО'})[0]==202
    preview,preview_bytes=wait_for({'ready','failed'});preview_time=time.perf_counter()-start
    assert preview['phase']=='ready',preview
    assert preview['summary']['processed']==size and preview['summary']['update']==size,preview['summary']
    start=time.perf_counter();assert request('/api/supplier-edr-sync',{'sheet':'ЮО','cycle_id':preview['cycle_id'],'preview_revision':preview['revision'],'confirmed':True})[0]==202
    done,done_bytes=wait_for({'completed','failed'});apply_time=time.perf_counter()-start
    assert done['phase']=='completed',done.get('error')
    assert done['result']['successful']==size and done['result']['updated']==size and done['result']['errors']==0,done['result']
    assert len(f.GOOGLE_CALLS)==4 and all(c['method']=='GET' for c in f.GOOGLE_CALLS),f.GOOGLE_CALLS
    with f.server.db() as con:
        assert con.execute('SELECT COUNT(*) FROM supplier_google_receipts').fetchone()[0]==size
        assert con.execute('SELECT COUNT(*) FROM supplier_edr_verification_events').fetchone()[0]==size
        state_bytes,plan_bytes=con.execute('SELECT LENGTH(CAST(payload AS BLOB)),LENGTH(CAST(plan_json AS BLOB)) FROM google_reader_current').fetchone()
        counts={table:con.execute('SELECT COUNT(*) FROM '+table).fetchone()[0] for table in ('supplier_edr_profiles','supplier_google_receipts','supplier_edr_verification_events','google_reader_current','google_reader_last')}
    result={'status':'PASS','boundary':'real loopback HTTP and file SQLite; synthetic OAuth + Google GET response; no operational source data','rows':size,'previewSeconds':round(preview_time,3),'applySeconds':round(apply_time,3),'previewResponseBytes':preview_bytes,'finalResponseBytes':done_bytes,'stateBytes':state_bytes,'planBytes':plan_bytes,'databaseBytes':f.server.DB_PATH.stat().st_size,'googleCalls':f.GOOGLE_CALLS,'counts':counts,'result':done['result']}
finally:
    if service:service.shutdown();service.server_close();thread.join(10)
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    f.cleanup()
print(json.dumps({k:v for k,v in result.items() if k!='result'}))
