"""V2 addressed full-UI inputs: shipped synthetic data and pinned K9 original."""
import ast,hashlib,json,mimetypes,re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse,unquote
def load_inputs(root,out):
    ROOT=Path(root).resolve();OUT=Path(out).resolve();OUT.mkdir(parents=True,exist_ok=True)
    ACTUAL=['Автобуси','Вугілля','Газ/ЕЕ','Інше','Їжа','Пальне','Постіль УЗ']
    old=ast.parse((ROOT/'validation/v32_9_ui_wave1.py').read_text(encoding='utf-8'))
    allowed={'CODE','NAME','LONG','CLASSIFICATION','RECORDS','APPEAL','SUPPLIER','QUEUE','DOC_NEW','DOC_OLD','AMCU','LEGACY_HEADINGS','role'}
    nodes=[n for n in old.body if isinstance(n,ast.Assign) and all(isinstance(t,ast.Name) and t.id in allowed for t in n.targets)]
    nodes += [n for n in old.body if isinstance(n,ast.FunctionDef) and n.name in {'identity','legacy_table_key','route_handler'}]
    ns=dict(ROOT=ROOT,Path=Path,ast=ast,re=re,json=json,hashlib=hashlib,mimetypes=mimetypes,urlparse=urlparse,unquote=unquote,requests=[],unknown=[])
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<prior synthetic inputs only>','exec'),ns)
    tree=ast.parse((ROOT/'sandbox_runtime.py').read_text(encoding='utf-8'));decorator=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='decorate_html')
    scope={'ROOT':ROOT,'os':SimpleNamespace(environ={'PQM_SANDBOX':'1'})};exec(compile(ast.Module(body=[decorator],type_ignores=[]),'<actual HTML decorator>','exec'),scope)
    ns['SERVED_HTML']=scope['decorate_html']((ROOT/'index.html').read_bytes())
    fixture=ROOT/'validation/fixtures/v329_k9_original.png'
    pin=json.loads(fixture.with_suffix('.json').read_text(encoding='utf-8'));original_image=fixture.read_bytes()
    if hashlib.sha256(original_image).hexdigest()!=pin['sha256'] or len(original_image)!=pin['size'] or hashlib.sha1(b'blob '+str(len(original_image)).encode()+b'\0'+original_image).hexdigest()!=pin['git_blob']:
        raise RuntimeError('Frozen K9 fixture identity mismatch')
    def route(r):
        if urlparse(r.request.url).path=='/comparison-original.png':return r.fulfill(body=original_image,content_type='image/png')
        return ns['route_handler'](r)
    return dict(ns=ns,OUT=OUT,ROOT=ROOT,route=route,original_image=original_image)
