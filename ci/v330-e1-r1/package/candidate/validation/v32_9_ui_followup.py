"""Full shipped Sandbox UI: category sizing, AMCU history, DOCX-only controls, bauble.
Reuses previous synthetic inputs only. Historical assertions/results are untouched.
"""
import argparse,ast,copy,hashlib,json,mimetypes,re,subprocess,sys,traceback
from pathlib import Path
from urllib.parse import urlparse,unquote
from types import SimpleNamespace
from datetime import datetime,timezone
from playwright.sync_api import sync_playwright
parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True);parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1]);parser.add_argument('--amcu-only',action='store_true');args=parser.parse_args()
ROOT=args.root.resolve();OUT=args.out.resolve();OUT.mkdir(parents=True,exist_ok=True)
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
baseline='57ebd62cc1c365ee0042f2c8cde1ae4d09a07168'
original_image=subprocess.check_output(['git','--no-optional-locks','-C',str(ROOT),'show',baseline+':assets/pqm-seasonal/blue-snowflake-bauble.png'])
def route(r):
    if urlparse(r.request.url).path=='/comparison-original.png':return r.fulfill(body=original_image,content_type='image/png')
    return ns['route_handler'](r)
rows=[];errors=[];diagnostics=[]
BASE_AMCU=copy.deepcopy(ns['AMCU'])
def record(kind,case,ok,values=None):
    rows.append(dict(kind=kind,case=case,status='PASS' if ok else 'FAIL',values=values))
    if not ok:raise AssertionError(kind+' '+case+': '+str(values))
def close(page):page.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")
def fixture(variant,role):
    item=copy.deepcopy(BASE_AMCU);item['status']='ready_for_document' if variant=='active' else 'completed'
    item['qualification_summary']={'current':{'active':2,'inactive':1},'coverage':{'captured_active':2,'linked':2,'historically_excluded':1},'residual':{'linked_active':1,'outside_linked_active':0}}
    item['result_summary']={'label':'Виключення підтверджено Prozorro'}
    item['supplier_code']='00000001';item['supplier_name_snapshot']='Синтетичний постачальник'
    docs=[copy.deepcopy(ns['DOC_NEW']),copy.deepcopy(ns['DOC_OLD'])]
    docs.append({**copy.deepcopy(ns['DOC_OLD']),'id':'oldest','version':4,'download_url':'https://example.invalid/oldest-download','resolved_metadata':[{'metadata_key':'subject','label':'Найдавніша тема','resolved_text':'НАЙДАВНІШИЙ ЗБЕРЕЖЕНИЙ ТЕКСТ','version':2}]})
    docs[0]['display_filename']='Новий протокол '+('Довга назва документа з переносом за словами '*8)+'.docx'
    docs[0]['resolved_metadata']=[{'metadata_key':'subject','label':'Фактична тема','resolved_text':'ТЕКСТ АКТУАЛЬНОЇ ВЕРСІЇ '+('Довгий зміст протоколу. '*12),'version':7},{'metadata_key':'additional','label':'Додаткове змістове поле','resolved_text':'ІНШЕ ЗБЕРЕЖЕНЕ ЗНАЧЕННЯ','version':3}]
    docs[1]['resolved_metadata']=[{'metadata_key':'subject','label':'Стара тема','resolved_text':'СТАРИЙ ТЕКСТ ВЕРСІЇ 9','version':3}]
    # Obsolete pdf_url is deliberately supplied: the UI must never expose conversion.
    if variant=='old-only':docs[0]['resolved_metadata']=[]
    if variant=='single':docs=docs[:1]
    item['document_generation']={'documents':docs,'can_manage':role!='viewer','ready':True}
    item['officer_decision']['documents']=[docs[0]]
    item['events']=[{'event_type':'generation1'},{'event_type':'generation3'}]
    if variant=='missing':item['basis_items']=[];item['officer_decision']={};item['document_generation']['documents']=[]
    if variant=='multiple':item['officer_decision']['documents'].append({**docs[0],'id':'other','download_url':'https://example.invalid/other-download','resolved_metadata':[{'metadata_key':'other','label':'Інший документ','resolved_text':'ТЕКСТ ІНШОГО ДОКУМЕНТА'}]})
    return item

def run():
    manifest=json.loads((ROOT/'pqm-public-assets.json').read_bytes())
    record('assets','manifest',all(hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==v for k,v in manifest.items()))
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,executable_path=str(Path.home()/'AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe'))
        result['browser']=browser.version
        try:
            for role in ['admin','officer','viewer']:
                ns['role']=role;ctx=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,timezone_id='Europe/Kyiv',locale='uk-UA',service_workers='block')
                ctx.route('**/*',route);page=ctx.new_page();cdp=ctx.new_cdp_session(page);page.on('pageerror',lambda e:errors.append(str(e)))
                page.clock.install(time=datetime(2026,12,10,12,tzinfo=timezone.utc));page.goto('https://pqm-ui.local/',wait_until='load');page.wait_for_timeout(500)
                page.evaluate("window.copyText=text=>window.copiedMetadata=text;window.confirm=()=>true")
                for dark in [False,True]:
                    for winter in [False,True]:
                        page.set_viewport_size({'width':1536,'height':790});close(page)
                        page.evaluate("x=>{document.documentElement.dataset.theme=x.dark?'dark':'light';const i=document.querySelector('#pqmWinterEnabled');i.checked=x.winter;i.dispatchEvent(new Event('change',{bubbles:true}));showModule('workQueue')}",dict(dark=dark,winter=winter))
                        for n in ([] if args.amcu_only else range(0,8)):
                            for number in ([0] if not n else [1,12,123,8888]):
                                q=copy.deepcopy(ns['QUEUE']);names=sorted(ACTUAL,key=len,reverse=True)[:n]
                                cats=[dict(category=name,applications=number) for name in names]
                                q['qualification_summary']['categories']=cats;q['qualification_summary']['protocol']['categories']=cats
                                page.evaluate('(q)=>renderWorkQueue(q,{})',q);page.wait_for_timeout(25)
                                geometry=page.evaluate("""()=>{const groups=['queueProtocolCategoryCards','queueCategoryCards'].map(id=>{const g=document.getElementById(id),r=g.getBoundingClientRect(),gap=parseFloat(getComputedStyle(g).columnGap),cards=[...g.children].map(c=>{const b=c.getBoundingClientRect(),v=c.querySelector('strong');return {x:b.x,y:b.y,width:b.width,text:c.querySelector('span').textContent,number:parseFloat(getComputedStyle(v).fontSize),overflow:v.scrollWidth>v.clientWidth}});return {width:r.width,gap,cards}});return {groups,bottom:document.querySelector('#queueOperationsContent').getBoundingClientRect().bottom,banner:document.querySelector('#sandboxWarning').getBoundingClientRect().top}}""")
                                ok=geometry['bottom']<=geometry['banner']+1
                                for g in geometry['groups']:
                                    ok=ok and len(g['cards'])==n
                                    width=(g['width']-g['gap']*(max(4,n)-1))/max(4,n)
                                    for card in g['cards']:ok=ok and abs(card['width']-width)<1.2 and card['number']>=20 and not card['overflow'] and card['text'] in names
                                    if n:ok=ok and max(c['y'] for c in g['cards'])-min(c['y'] for c in g['cards'])<1
                                record('categories',f'{role}/{dark}/{winter}/{n}/{number}',ok,{'bottom':geometry['bottom'],'banner':geometry['banner'],'widths':[[round(c['width'],2) for c in g['cards']] for g in geometry['groups']]})
                        if role=='admin' and not args.amcu_only:
                            page.screenshot(path=str(OUT/f'categories-actual-{dark}-{winter}.png'))
                            stress=copy.deepcopy(q);stresscats=[dict(category='Надзвичайно довга назва категорії закупівель '+str(i+1),applications=8888) for i in range(7)]
                            stress['qualification_summary']['categories']=stresscats;stress['qualification_summary']['protocol']['categories']=stresscats
                            page.evaluate('q=>renderWorkQueue(q,{})',stress);page.wait_for_timeout(70)
                            diagnostics.append(dict(kind='synthetic-stress-limit',dark=dark,winter=winter,geometry=page.evaluate("({bottom:document.querySelector('#queueOperationsContent').getBoundingClientRect().bottom,banner:document.querySelector('#sandboxWarning').getBoundingClientRect().top})")))
                            page.screenshot(path=str(OUT/f'categories-synthetic-limit-{dark}-{winter}.png'))
                    # Complete UI replacement for the partial legacy AMCU harness.
                    for zoom in [1,1.25]:
                        for width in [390,768,1440]:
                            page.set_viewport_size({'width':round(width/zoom),'height':round(1000/zoom)})
                            cdp.send('Emulation.setDeviceMetricsOverride',{'width':round(width/zoom),'height':round(1000/zoom),'deviceScaleFactor':zoom,'mobile':False})
                            for mode in ['modal','floating']:
                                for variant in ['long','missing','multiple','active','old-only','single']:
                                    close(page);item=fixture(variant,role);ns['AMCU']=item
                                    page.evaluate("openOperationalTask('aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')");page.wait_for_selector('.operational-amcu-decision-cards')
                                    page.evaluate("mode=>{const d=document.querySelector('#operationalTaskDialog');if(d.dataset.detailWindow!==mode)d.querySelector('.detail-window-toggle').click()}",mode)
                                    page.wait_for_timeout(25)
                                    info=page.evaluate("""()=>{const d=document.querySelector('#operationalTaskDialog'),cards=[...d.querySelectorAll('.operational-amcu-decision-cards>article')],rects=cards.map(c=>c.getBoundingClientRect()),code=d.querySelector('.operational-amcu-supplier-code'),range=document.createRange();range.selectNodeContents(code);const selection=getSelection();selection.removeAllRanges();selection.addRange(range);const copied=selection.toString();selection.removeAllRanges();const metadata=d.querySelector('.operational-amcu-protocol-metadata'),detail=d.querySelector('.operational-amcu-decision-inner>.operational-amcu-decision-content');return {count:cards.length,headings:cards.map(c=>c.querySelector('h3').textContent),widths:rects.map(r=>r.width),tops:rects.map(r=>r.top),headingTops:cards.map(c=>c.querySelector('h3').getBoundingClientRect().top),padding:cards.map(c=>getComputedStyle(c).padding),overflow:d.scrollWidth>d.clientWidth||cards.some(c=>c.scrollWidth>c.clientWidth),right:d.querySelector('form').getBoundingClientRect().right,viewport:innerWidth,codeWeight:getComputedStyle(code).fontWeight,labelWeight:getComputedStyle(code.parentElement).fontWeight,sameFont:getComputedStyle(code).fontSize===getComputedStyle(code.parentElement).fontSize,copied,text:cards.map(c=>c.textContent).join(' '),links:cards.flatMap(c=>[...c.querySelectorAll('a')].map(a=>a.getAttribute('href'))),metadata:metadata?.textContent||'',metadataTop:metadata?.getBoundingClientRect().top,metadataLeft:metadata?.getBoundingClientRect().left,detailTop:detail?.getBoundingClientRect().top,detailLeft:detail?.getBoundingClientRect().left,duplicate:!!d.querySelector('.operational-amcu-generated>.document-resolved-metadata'),history:d.querySelector('.operational-document-history')?.open,taskHistory:d.querySelector('.operational-history-details')?.textContent||''}}""")
                                    ok=info['count']==2 and info['headings']==['Підстава','Рішення УО'] and abs(info['widths'][0]-info['widths'][1])<1 and info['padding'][0]==info['padding'][1] and not info['overflow'] and info['right']<=info['viewport']+1 and not info['duplicate']
                                    ok=ok and info['viewport']==round(width/zoom)
                                    ok=ok and info['codeWeight']=='700' and info['labelWeight']=='400' and info['sameFont'] and info['copied']=='00000001'
                                    if width==1440:ok=ok and abs(info['tops'][0]-info['tops'][1])<1 and abs(info['headingTops'][0]-info['headingTops'][1])<1
                                    if width==390:ok=ok and abs(info['tops'][0]-info['tops'][1])>=1
                                    if variant=='missing':ok=ok and 'Не зазначено' in info['text'] and 'Не сформовано' in info['text']
                                    else:ok=ok and ns['DOC_NEW']['download_url'] in info['links'] and ns['DOC_OLD']['download_url'] not in info['links']
                                    if variant=='multiple':ok=ok and 'https://example.invalid/other-download' in info['links']
                                    if variant in ['missing','old-only']:ok=ok and info['metadata']==''
                                    else:
                                        ok=ok and 'Зміст протоколу' in info['metadata'] and 'ТЕКСТ АКТУАЛЬНОЇ ВЕРСІЇ' in info['metadata'] and 'ІНШЕ ЗБЕРЕЖЕНЕ ЗНАЧЕННЯ' in info['metadata'] and 'СТАРИЙ ТЕКСТ' not in info['metadata']
                                        if width==1440:ok=ok and abs(info['metadataTop']-info['detailTop'])<1 and info['metadataLeft']>info['detailLeft']
                                        page.locator('.operational-amcu-protocol-metadata [data-copy-resolved-metadata]').first.click(timeout=3000)
                                        ok=ok and page.evaluate('window.copiedMetadata').startswith('ТЕКСТ АКТУАЛЬНОЇ ВЕРСІЇ')
                                    ok=ok and 'generation1' in info['taskHistory'] and 'generation3' in info['taskHistory']
                                    ok=ok and 'Виключення підтверджено Prozorro' not in info['text'] and 'Кваліфікації, яких стосується рішення' in page.locator('#operationalTaskBody').text_content()
                                    if width==1440 and zoom==1 and mode=='modal' and variant not in ['missing','old-only']:
                                        page.locator('.operational-amcu-protocol-metadata [data-copy-resolved-metadata]').first.click(timeout=3000)
                                        ok=ok and page.evaluate('window.copiedMetadata').startswith('ТЕКСТ АКТУАЛЬНОЇ ВЕРСІЇ')
                                    history=page.locator('#operationalTaskBody .operational-document-history')
                                    if variant not in ['missing','single']:
                                        ok=ok and history.count()==1 and history.get_attribute('open') is None
                                        history.locator('summary').click(timeout=3000)
                                        ok=ok and history.get_attribute('open') is not None
                                        ok=ok and history.locator('a[href="'+ns['DOC_OLD']['download_url']+'"]').count()==1 and 'СТАРИЙ ТЕКСТ ВЕРСІЇ 9' in history.inner_text()
                                        ok=ok and history.locator('a[href="https://example.invalid/oldest-download"]').count()==1 and 'НАЙДАВНІШИЙ ЗБЕРЕЖЕНИЙ ТЕКСТ' in history.inner_text()
                                        history.locator('summary').click(timeout=3000);ok=ok and history.get_attribute('open') is None
                                    if variant!='active':ok=ok and page.locator('#operationalTaskSave').is_hidden() and page.locator('#operationalTaskBody input:not(:disabled),#operationalTaskBody textarea:not(:disabled),#operationalTaskBody select:not(:disabled)').count()==0
                                    if role=='viewer':ok=ok and page.locator('#operationalTaskBody .operational-generate-amcu:not(:disabled)').count()==0
                                    ok=ok and page.locator('[data-amcu-pdf-url],[data-download-protocol-pdf]').count()==0
                                    record('amcu-full-ui',f'{role}/{dark}/{zoom}/{width}/{mode}/{variant}',ok,info if not ok else {'metadataCurrent':bool(info['metadata']),'history':history.count()})
                ctx.close()
            record('safety','no mutation requests',not [r for r in ns['requests'] if r['method']!='GET'])
            record('browser','no uncaught errors',not errors,errors)
        finally:browser.close()

result={'status':'NOT_RUN','rows':rows,'diagnostics':diagnostics,'errors':errors,'categories':ACTUAL,'source':'Owner screenshot; final category explicitly corrected to Постіль УЗ','historical_pdf_B1':'BLOCKED in previous scope; current conversion criterion N/A, not PASS'}
try:run();result['status']='PASS'
except Exception as e:result['status']='FAIL';result['failure']=str(e);traceback.print_exc()
finally:(OUT/'ui-followup-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps({'status':result['status'],'cases':len(rows),'failure':result.get('failure')},ensure_ascii=False))
if result['status']!='PASS':sys.exit(1)
