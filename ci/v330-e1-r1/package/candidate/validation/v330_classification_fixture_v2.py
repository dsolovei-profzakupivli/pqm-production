"""Versioned test-only transport observer around the unchanged HTTP fixture.

Enable Google availability using synthetic credentials, deny all external I/O,
and observe every Google boundary call. No positive product result is replaced.
"""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'classification_http_fixture.py').read_text(encoding='utf-8')
anchor='import server\n'
assert source.count(anchor)==1
source=source.replace(anchor,anchor+'''
import urllib.request,sandbox_runtime
GOOGLE_CALLS=[]
GOOGLE_ROWS={'ЮО':[['00135390','synthetic original row']], 'ФОП':[]}
def observe_google(request,*args,**kwargs):
 GOOGLE_CALLS.append({'method':request.get_method() if hasattr(request,'get_method') else 'GET','url':str(getattr(request,'full_url',request))})
 raise RuntimeError('CLASSIFICATION_MUST_NOT_ACCESS_GOOGLE')
urllib.request.urlopen=observe_google
sandbox_runtime.google_open=observe_google
server._google_access_token=lambda:'synthetic-never-sent'
server.google_oauth_status=lambda:{'enabled':True,'configured':True,'authorized':True}
''')
anchor="   if parsed.path=='/diag/integration-projection':"
assert source.count(anchor)==1
source=source.replace(anchor,"""   if parsed.path=='/diag/classification-google-observer':
    return self.send_json({'calls':GOOGLE_CALLS,'rows':GOOGLE_ROWS,'googleConfigured':server.google_oauth_status()['configured'],'availabilityRequested':os.environ['PQM_ENABLE_GOOGLE'],'sandboxReaderAvailable':os.environ['PQM_SANDBOX_EDR_GOOGLE']})
"""+anchor)
exec(compile(source,str(ROOT/'classification_http_fixture.py'),'exec'),globals())
