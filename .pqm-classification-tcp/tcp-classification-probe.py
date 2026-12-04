import base64,io,json,socket,tempfile,threading
from http.server import ThreadingHTTPServer
from http.client import HTTPResponse
from urllib.parse import quote,urlencode
from validation import test_production_supplier_classification as f
socket.getfqdn=lambda name='':name or 'localhost'
with tempfile.TemporaryDirectory(prefix='classification-tcp-') as d:
    s=f.configure(d)
    with ThreadingHTTPServer(('127.0.0.1',0),s.Handler) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        count=[]
        def call(method,path,expected,user='fixture-officer',payload=None):
            body=json.dumps(payload).encode() if payload is not None else b''
            headers=[f'{method} {path} HTTP/1.1','Host: 127.0.0.1','Connection: close','Content-Type: application/json',f'Content-Length: {len(body)}']
            if user: headers.append('Authorization: Basic '+base64.b64encode(f'{user}:{f.PASSWORD}'.encode()).decode())
            response=bytearray()
            with socket.create_connection(('127.0.0.1',server.server_port),timeout=8) as sock:
                sock.sendall(('\r\n'.join(headers)+'\r\n\r\n').encode()+body)
                sock.shutdown(socket.SHUT_WR)
                try:
                    while (data:=sock.recv(65536)):response.extend(data)
                except ConnectionResetError:
                    if not response:raise
            class Source:
                def makefile(self,*args):return io.BytesIO(response)
            r=HTTPResponse(Source());r.begin();data=json.loads(r.read())
            assert r.status==expected,(method,path,user,r.status,data)
            count.append(r.status)
            return data
        def parity(ids,**scope):
            q=urlencode(scope)
            for route in ('/api/applications','/api/applications/selection'):
                v=call('GET',route+'?'+q,200)
                assert sorted(x['id'] for x in v['items'])==sorted(ids) and v['total']==len(ids)
            assert call('GET','/api/stats?'+q,200)['applications']==len(ids)
            v=call('GET','/api/uo-work-queue?summary=application-statistics&'+q,200)
            assert len(ids)==v['totals']['total']==sum(x['submitted'] for x in v['trend'])
        try:
            code=quote(f.PASSPORT)
            path='/api/suppliers/'+code+'/classification'; detail='/api/supplier-classifications/'+code
            bulk='/api/supplier-classifications/bulk/'
            proposal={'subject_type':'legal_entity','residency':'UA'}
            first=dict(proposal,operation='set',expected_revision=0)
            call('GET',detail,503)
            f.migrate(s,d)
            assert call('GET',detail,200,'fixture-viewer')['effective']['subject_type']=='unknown'
            for user,expected in [(None,401),('fixture-viewer',403),('fixture-denied',403),('fixture-inactive',403),('fixture-admin',403)]:
                call('POST',path,expected,user,first)
                call('POST',bulk+'apply',expected,user,{'decisions':[dict(proposal,supplier_code=f.PASSPORT,expected_revision=0)]})
            parity(['fop','legal','unknown'],actual_status='1')
            call('POST',path,200,payload=first)
            call('POST',path,409,payload=first)
            parity(['legal','unknown'],actual_status='1',entity_type='legal_entity')
            call('POST',path,200,payload=dict(first,expected_revision=1,confirm_replace=True,subject_type='individual_entrepreneur'))
            parity(['fop','unknown'],actual_status='1',entity_type='individual_entrepreneur')
            call('POST',path,200,payload=dict(operation='cancel',expected_revision=2))
            assert [v['action'] for v in call('GET',detail,200)['history']]==['cancel','change','set']
            parity(['unknown'],actual_status='1',entity_type='unknown')
            rows=call('POST',bulk+'preview',200,payload=dict(proposal,supplier_codes=[f.FOP,f.PASSPORT]))['items']
            assert [r['supplier_code'] for r in rows]==[f.FOP,f.PASSPORT]
            items=[dict(proposal,supplier_code=r['supplier_code'],expected_revision=r['expected_revision']) for r in rows]
            call('POST',bulk+'apply',409,payload=dict(decisions=[items[0],dict(items[1],expected_revision=99)]))
            assert call('GET','/api/supplier-classifications/'+f.FOP,200)['manual'] is None
            assert call('POST',bulk+'apply',200,payload=dict(decisions=items))['changed_count']==2
            items=[{k:r[k] for k in ('supplier_code','expected_revision')} for r in call('POST',bulk+'preview',200,payload=dict(operation='cancel',supplier_codes=[f.FOP,f.PASSPORT]))['items']]
            call('POST',bulk+'apply',400,payload=dict(operation='cancel',decisions=items))
            call('POST',bulk+'apply',200,payload=dict(operation='cancel',decisions=items,confirm_replace=True))
            assert call('GET','/api/supplier-classifications/'+f.FOP,200)['manual'] is None
            print('Real TCP requests verified',len(count))
        finally:server.shutdown();t.join(8)
