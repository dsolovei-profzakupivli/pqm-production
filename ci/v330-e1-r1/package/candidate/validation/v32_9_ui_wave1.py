"""Offline browser acceptance of V32.9 UI deltas using shipped HTML/scripts and synthetic HTTP responses.
All requests are intercepted. This is UI verification, not Live/backend/native-cache acceptance.
"""
import argparse, ast, hashlib, json, mimetypes, re, sys, traceback
from datetime import datetime, timezone
from types import SimpleNamespace
from pathlib import Path
from urllib.parse import urlparse, unquote
from playwright.sync_api import sync_playwright

parser=argparse.ArgumentParser()
parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
parser.add_argument('--out',type=Path,required=True)
parser.add_argument('--browser',type=Path)
args=parser.parse_args();ROOT=args.root.resolve();OUT=args.out.resolve();OUT.mkdir(parents=True,exist_ok=True)
CODE='01234567';NAME='ТОВАРИСТВО «ТЕСТОВИЙ ПОСТАЧАЛЬНИК»'
LONG='Тестовий повний текст без вилучення даних. '*35+'КІНЕЦЬ_ПОВНОГО_ТЕКСТУ'
CLASSIFICATION={'automatic':{'subject_type':'legal_entity','residency':'UA','reason_label':'Підтверджено первинними даними'},
 'effective':{'subject_type':'legal_entity','subject_type_label':'Юридична особа','residency':'UA','residency_label':'Україна','google_group_label':'Юридичні особи','target_sheet':'ЮО','revision':7},'manual':None,'history':[]}
RECORDS=[{'source_id':str(576672+i*2),'full_name':'ТЕСТОВА ОСОБА '+str(i+1),'offense_name':LONG if i==0 else 'Короткий текст','punishment':LONG if i==0 else 'Штраф','court_case_number':f'450/567{i+6}/26','sentence_date':'2026-11-19','punishment_start':'2026-12-01','decree_number':'ТЕСТ-1','decree_date':'2026-12-02','decision_url':'https://example.invalid/decision'} for i in range(4)]
APPEAL={'id':'fixture','report_id':'UA-D-TEST','status':'pending','reason':'signingRefusal','author_code':'12345678','author_name':'ТЕСТОВИЙ ЗАМОВНИК З ДОВГОЮ ПОВНОЮ НАЗВОЮ',
 'defendant_code':CODE,'defendant_name':NAME,'authority_code':'40996564','date_published':'2026-12-08T10:00:00+02:00','tender_pretty_id':'UA-TEST','description':LONG,
 'supplier_verified':{'full_name':NAME,'short_name':'ТОВ «ТЕСТ»'},'review':{'customer_verified_full_name':'ТЕСТОВИЙ ЗАМОВНИК','customer_verified_short_name':'ТЕСТ','internal_decision':'warning','decision_justification':'Збережене обґрунтування','review_status':'in_review'},
 'procurement_context':{'available':True,'contract_info_required':False},'deadline_control':{'supplier_official_deadline':'2026-12-09T00:00:00+02:00','supplier_ready':True},
 'review_ready':True,'protocol_readiness':{'ready':False,'reasons':[],'declensions':[]},'warning_summary':{'month':0,'three_months':0},
 'evidence_documents':[{'id':'e1','title':'Тестовий доказ','url':'https://example.invalid/evidence','file_unavailable':True}],
 'defendant_statements':[{'description':LONG,'documents':[{'id':'s1','title':'Тестове пояснення','url':'https://example.invalid/supplier'}]}]}
SUPPLIER={'code':CODE,'supplier_name':NAME,'summary':{'supplier_name':NAME,'qualifications_count':5,'active_count':3,'inactive_count':2},'edr_profile':{'full_name':NAME,'short_name':'ТОВ «ТЕСТ»'},'supplier_classification':CLASSIFICATION,
 'contacts':{'current':{'name':'ТЕСТОВА КОНТАКТНА ОСОБА','email':'test@example.invalid','telephone':'+380000000000','submission_id':'S1'},'history':[]},'supplier_note':{'note':''},'nazk':RECORDS,
 'violation_summary':{'submitted':4,'satisfied':2,'current_month':0,'current_month_limit':3,'three_calendar_months':0,'three_calendar_months_limit':5,'current_month_from':'2026-12-01','three_calendar_months_from':'2026-10-01','calculated_to':'2026-12-10','thresholds_note':'Періоди включні'},'application_history_groups':[{'framework_id':'FRAME','framework_pretty_id':'UA-F-TEST','applications_count':6,'applications':[]}], 'capabilities':{}}
QUEUE={'page':1,'pages':1,'total':0,'items':[],'kpi':{},'qualification_summary':{'total':28,'officers':[{'officer':'Не визначено','protocol_card_officer_key':'unassigned','applications':28}], 'categories':[{'category':'Категорія '+str(i+1),'applications':1000+i} for i in range(7)],'protocol':{'total':28,'from':'2026-12-08','to':'2026-12-09','officers':[],'categories':[{'category':'Категорія '+str(i+1),'applications':1000+i} for i in range(7)]},'publication_control':{}}}
DOC_NEW={'id':'new','version':1,'created_at':'2026-12-10T10:00:00Z','display_filename':'Новий фактичний протокол.docx','download_url':'/api/operational-tasks/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/documents/new/download','pdf_url':'/api/operational-tasks/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/documents/new/pdf','resolved_metadata':[{'metadata_key':'subject','label':'Фактична тема','resolved_text':'МЕТАДАНІ НОВОГО ДОКУМЕНТА','version':1}]}
DOC_OLD={'id':'old','version':9,'created_at':'2026-12-09T10:00:00Z','display_filename':'Історичний протокол.docx','download_url':'/api/operational-tasks/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/documents/old/download','pdf_url':'/api/operational-tasks/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/documents/old/pdf','resolved_metadata':[{'metadata_key':'subject','label':'Історична тема','resolved_text':'МЕТАДАНІ СТАРОГО ДОКУМЕНТА','version':9}]}
AMCU={'id':'a'*32,'task_type':'amcu_exclusion','status':'completed','supplier_name_snapshot':NAME,'supplier_code':CODE,'assigned_officer_name':'ТЕСТОВА УО','created_at':'2026-12-01','protocol_number':'TEST-1','protocol_date':'2026-12-10','basis_items':[{'kind':'amcu_decision','number':'ТЕСТ-2','date':'2026-12-01','reference':'https://example.invalid/basis'}],'officer_decision':{'number':'TEST-1','date':'2026-12-10','documents':[DOC_NEW]},'document_generation':{'documents':[DOC_NEW,DOC_OLD]},'events':[{'event_type':'generation-new'},{'event_type':'generation-old'}]}
checks=[];requests=[];errors=[];unknown=[]
def check(ok,label,details=None):
    checks.append({'check':label,'status':'PASS' if ok else 'FAIL','details':details})
    if not ok:raise AssertionError(label+': '+str(details))

def identity(role):
    keys=['applications.read','applications.edit','applications.check','profiles.edit','protocol.generate','suppliers.read','suppliers.classification','suppliers.nazk','appeals.read','appeals.update','tasks.read','tasks.manage','work.read','frameworks.read','references.read','declension.read','references.update','messages.write']
    return {'authenticated':True,'username':'fixture-'+role,'display_name':'Тестовий '+role,'role':role,'permissions':{k:(role!='viewer' or k.endswith('.read')) for k in keys}}

role='admin'
LEGACY_HEADINGS='ПІБ|Порушення|Вид стягнення|Номер судової справи|Дата рішення|Дата набрання законної сили|Посилання на рішення|№ наказу|Дата наказу|ID запису'
def legacy_table_key():
    signature='operationalTaskBody:'+LEGACY_HEADINGS
    h=2166136261
    for c in signature:h=((h^ord(c))*16777619)&0xffffffff
    slug=re.sub(r'[^\w]+','-',signature.strip().lower()).strip('-')
    return ('operationalTaskDialog:table:'+slug[:70]+':'+format(h,'x'))[:120]

# Execute only the pure HTML decorator function, without importing runtime/server
# or starting any application, scheduler, database or integration.
tree=ast.parse((ROOT/'sandbox_runtime.py').read_text(encoding='utf-8'))
decorator=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='decorate_html')
namespace={'ROOT':ROOT,'os':SimpleNamespace(environ={'PQM_SANDBOX':'1'})}
exec(compile(ast.Module(body=[decorator],type_ignores=[]),'sandbox_runtime.py:decorate_html','exec'),namespace)
SERVED_HTML=namespace['decorate_html']((ROOT/'index.html').read_bytes())

def route_handler(route):
    request=route.request;u=urlparse(request.url);path=unquote(u.path)
    if u.netloc!='pqm-ui.local':
        route.abort();return
    if path.startswith('/api/'):
        requests.append({'method':request.method,'path':path})
        if request.method!='GET':
            route.fulfill(status=409,json={'error':'Offline test: mutation denied'});return
        if path=='/api/auth/me':data=identity(role)
        elif path=='/api/account':data={**identity(role),'theme':'light','start_view':'applications'}
        elif path.startswith('/api/supplier-profile/'):data=SUPPLIER
        elif path.startswith('/api/supplier-classifications/'):data=CLASSIFICATION
        elif path=='/api/violation-reports/fixture':data=APPEAL
        elif path=='/api/operational-tasks/'+'a'*32:data=AMCU
        elif path=='/api/nazk-registry':data={'items':RECORDS,'courts':[],'page':1,'pages':1,'total':len(RECORDS)}
        elif path=='/api/uo-work-queue':data=QUEUE
        elif path=='/api/table-widths':data={'tables':{legacy_table_key():{'full_name':333,'offense_name':390,'punishment':170,'source_id':90,'__order__':['source_id','punishment','full_name','offense_name'],'__visible__':['full_name','offense_name','punishment','source_id'],'__columns__':['full_name','offense_name','punishment','source_id']}}}
        elif path=='/api/admin/access-roles':data={'roles':[],'functions':[]}
        elif path=='/api/application-profiles':data={'items':[]}
        else:
            unknown.append(path)
            data={'items':[],'roles':[],'functions':[],'tables':{},'courts':[],'total':0,'pages':1,'page':1,'status':'idle','kpis':{},'filters':{},'filter_options':{},'period':{},'trend':[],'officers':[],'statistics':[],'permissions':{},'enabled':False}
        route.fulfill(status=200,json=data);return
    target=(ROOT/(path.lstrip('/') or 'index.html')).resolve()
    if not target.is_relative_to(ROOT) or not target.is_file():route.fulfill(status=404,body='');return
    mime=mimetypes.guess_type(str(target))[0] or 'application/octet-stream'
    if target.suffix=='.js':mime='application/javascript'
    route.fulfill(status=200,body=SERVED_HTML if target==ROOT/'index.html' else target.read_bytes(),content_type=mime)

def close_dialogs(page):
    page.evaluate("document.querySelectorAll('dialog[open]').forEach(d=>d.close())")

def run():
    global role
    versions=json.loads((ROOT/'pqm-public-assets.json').read_text())
    check(all(hashlib.sha256((ROOT/k).read_bytes()).hexdigest()==v for k,v in versions.items()),'All active public-asset digests match')
    for f in ['pqm_winter.js','pqm_winter_render.js']:
        for name,digest in re.findall(r'/([A-Za-z0-9_./-]+)\?sha256=([0-9a-f]{64})',(ROOT/f).read_text()):
            check(versions.get(name)==digest,'Versioned runtime asset URL: '+f+' → '+name)
    with sync_playwright() as p:
        executable=args.browser or Path.home()/'AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe'
        browser=p.chromium.launch(headless=True,executable_path=str(executable) if executable.is_file() else None)
        result['browser_version']=browser.version
        try:
            for role in ['admin','officer','viewer']:
                context=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,timezone_id='Europe/Kyiv',locale='uk-UA',service_workers='block')
                context.route('**/*',route_handler)
                page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
                page.clock.install(time=datetime(2026,12,10,12,tzinfo=timezone.utc))
                page.goto('https://pqm-ui.local/',wait_until='load')
                page.wait_for_selector('#pqmWinterEnabled',state='attached')
                page.wait_for_timeout(700)
                check(page.evaluate("typeof violationDetailHtml==='function'&&typeof PqmSupplierClassification==='object'"),'Actual app boot: '+role)
                deadlines=page.evaluate("""()=>{const now=Date.parse('2026-12-10T12:00:00+02:00'),make=(raw,ready=false)=>violationOfficialDeadlineHtml({deadline_control:{supplier_official_deadline:raw,supplier_ready:ready}},now);return {future:make('2026-12-12T05:00:00+02:00'),dateOnly:make('2026-12-12'),missing:make(''),invalid:make('not-a-timestamp')}}""")
                check('Залишилося 1 д. 17 год.' in deadlines['future'],'Official countdown uses exact instant: '+role)
                check('12.12.2026' in deadlines['dateOnly'] and '00:00' not in deadlines['dateOnly'],'Date-only source does not invent midnight: '+role)
                check('не зазначено' in deadlines['missing'] and 'неможливо визначити' in deadlines['invalid'],'Missing/invalid official deadline stays unknown: '+role)
                page.evaluate("window.copyText=(text)=>{window.testCopied=text};window.confirm=()=>true")
                for dark in [False,True]:
                    for winter in [False,True]:
                        tag=f'{role}/dark={dark}/winter={winter}'
                        close_dialogs(page)
                        nav_before=page.locator('#mainNav').bounding_box()
                        page.evaluate("""({dark,winter})=>{document.documentElement.dataset.theme=dark?'dark':'light';const input=document.querySelector('#pqmWinterEnabled');input.checked=winter;input.dispatchEvent(new Event('change',{bubbles:true}))}""",{'dark':dark,'winter':winter})
                        page.wait_for_function("expected=>document.documentElement.dataset.pqmWinter===expected",arg='on' if winter else 'off')
                        nav_after=page.locator('#mainNav').bounding_box()
                        check(all(abs(nav_before[k]-nav_after[k])<1 for k in ['x','y','width','height']),'Seasonal switch keeps navigation geometry: '+tag)
                        if winter:
                            page.wait_for_function("document.querySelector('#winter-nav-star img')?.naturalWidth>0")
                            check('blue-snowflake-bauble.png?sha256=' in page.locator('#winter-nav-star img').get_attribute('src'),'Reference blue bauble is loaded: '+tag)
                            check(page.locator('#winter-nav-star').evaluate("n=>getComputedStyle(n).pointerEvents")=='none','Ornament cannot intercept navigation: '+tag)
                        check(page.locator('#applicationsView .heading-metrics').evaluate("n=>getComputedStyle(n).backgroundColor")=='rgba(0, 0, 0, 0)' if dark else True,'K2a dark KPI backing remains transparent: '+tag)
                        page.evaluate("openViolationReportById('fixture')")
                        page.wait_for_selector('.violation-evidence-grid')
                        page.wait_for_timeout(120)
                        layout=page.evaluate("""()=>{const p=document.querySelector('.violation-top-row'),cols=[...p.children].map(n=>n.getBoundingClientRect()),e=[...document.querySelectorAll('.violation-evidence-side')].map(n=>n.getBoundingClientRect());return {widths:cols.map(n=>n.width),tops:cols.map(n=>n.top),evidence:e.map(n=>({x:n.x,width:n.width})),overflow:document.querySelector('#requestDetailsDialog').getBoundingClientRect().right>innerWidth}}""")
                        check(len(layout['widths'])==3 and layout['widths'][2]<layout['widths'][0] and not layout['overflow'],'Appeal 3-column compact header: '+tag,layout)
                        check(layout['evidence'][1]['x']>layout['evidence'][0]['x'],'Two evidence columns: '+tag)
                        check('00:00' in page.locator('.violation-official-deadline').first.inner_text(),'Official time preserved: '+tag)
                        check('Строк завершено' in page.locator('.violation-official-deadline').first.inner_text(),'Expired official deadline: '+tag)
                        alignment=page.evaluate("""()=>{const parts=document.querySelector('.violation-top-row').children;return [parts[0].children[2].getBoundingClientRect().top,parts[1].children[2].getBoundingClientRect().top,parts[0].children[3].getBoundingClientRect().top,parts[1].children[3].getBoundingClientRect().top]}""")
                        check(abs(alignment[0]-alignment[1])<2 and abs(alignment[2]-alignment[3])<2,'Full and short party names align: '+tag,alignment)
                        box=page.locator('.violation-evidence-grid .pqm-expandable').first
                        check('КІНЕЦЬ_ПОВНОГО_ТЕКСТУ' in box.text_content(),'Full appeal text retained: '+tag)
                        button=box.locator('button');check(button.is_visible(),'Disclosure shown only for long text: '+tag)
                        before=len(requests);button.click();check(button.get_attribute('aria-expanded')=='true','Expand: '+tag);button.click()
                        check(len(requests)==before,'Disclosure sends no requests: '+tag)
                        if role!='viewer':
                            field=page.locator('[data-review="decision_justification"]');field.fill('Поточне незбережене обґрунтування')
                            page.locator('#requestCopyJustification').click()
                            check(page.evaluate('window.testCopied')=='Поточне незбережене обґрунтування','Header copies current draft: '+tag)
                        check('defendant_srn='+CODE in page.locator('#requestHeaderMarketplace a').get_attribute('href'),'Zakupivli link retained: '+tag)
                        if role=='admin' and winter:
                            page.locator('.violation-top-row').scroll_into_view_if_needed();page.screenshot(path=str(OUT/('appeal-dark.png' if dark else 'appeal-light.png')))
                        close_dialogs(page)
                        page.evaluate("openSupplierProfile('01234567')")
                        page.wait_for_selector('.manual-classification-profile')
                        page.wait_for_timeout(100)
                        supplier_layout=page.evaluate("""()=>{const overview=document.querySelector('.supplier-profile-overview'),blocks=[...overview.children].map(n=>n.getBoundingClientRect()),cards=[...document.querySelectorAll('.supplier-profile-stats>div,.supplier-profile-stats>button')].filter(n=>!n.hidden).map(n=>n.getBoundingClientRect());return {overview:blocks.map(n=>({top:n.top,width:n.width})),cards:cards.map(n=>({top:n.top,height:n.height}))}}""")
                        check(len(supplier_layout['overview'])==3 and max(n['top'] for n in supplier_layout['overview'])-min(n['top'] for n in supplier_layout['overview'])<2,'Supplier overview one row: '+tag,supplier_layout)
                        check(supplier_layout['overview'][1]['width']>supplier_layout['overview'][0]['width'],'Contacts receive most space: '+tag)
                        cards=supplier_layout['cards'];check(len(cards)==5 and max(n['top'] for n in cards)-min(n['top'] for n in cards)<2 and max(n['height'] for n in cards)-min(n['height'] for n in cards)<2 and cards[0]['height']<80,'Five compact equal-height supplier cards: '+tag,cards)
                        check(page.locator('.supplier-appeal-ratios').inner_text().replace('\n',' ')== '0/3 0/5','Appeal formulas/ratios preserved: '+tag)
                        if role=='admin' and winter:page.screenshot(path=str(OUT/('supplier-dark.png' if dark else 'supplier-light.png')))
                        if role!='viewer':
                            page.locator('[data-edit-supplier-classification]').click()
                            page.wait_for_selector('#supplierClassificationDialog[open]')
                            check(NAME in page.locator('#supplierClassificationScope').inner_text() and CODE in page.locator('#supplierClassificationScope').inner_text(),'Classification header name and code: '+tag)
                            facts=page.locator('.supplier-classification-facts>div').evaluate_all('(ns)=>ns.map(n=>n.getBoundingClientRect().top)')
                            check(len(facts)==6 and len({round(v) for v in facts})==2,'Classification 2×3 layout: '+tag,facts)
                            page.evaluate("document.querySelector('#supplierClassificationDialog').close()")
                        else:check(page.locator('[data-edit-supplier-classification]').count()==0,'Viewer has no classification mutation control: '+tag)
                        close_dialogs(page)
                        page.evaluate("""records=>{const item={status:'needs_review',nazk_records:records,current_manager:{manager_name:'ТЕСТОВА ОСОБА'},task_person_is_current:true};document.querySelector('#operationalTaskBody').innerHTML=operationalNazkContext(item);document.querySelector('#operationalTaskDialog').showModal()}""",RECORDS)
                        page.wait_for_timeout(100)
                        check(page.locator('#operationalTaskBody tbody tr').count()==4,'All NAZK records retained: '+tag)
                        check(page.locator('#operationalTaskBody th[data-column-key="source_id"]').count()==0 and page.locator('#operationalTaskBody .pqm-record-id').count()==4,'NAZK ID under name, no separate column: '+tag)
                        check(page.locator('#operationalTaskBody table').get_attribute('data-system-table')==legacy_table_key(),'NAZK table keeps V32.8 preference identity: '+tag)
                        check(page.locator('#operationalTaskBody th').first.get_attribute('data-column-key')=='punishment','Old column order survives removed ID: '+tag)
                        check(page.locator('#operationalTaskBody th[data-column-key="full_name"]').evaluate("n=>parseFloat(n.style.width)")==333,'Saved width survives removed ID: '+tag)
                        check(not page.locator('#operationalTaskBody tbody tr').nth(1).locator('.pqm-expand-toggle').first.is_visible(),'Short NAZK text has no expander: '+tag)
                        if role=='admin' and dark and winter:page.screenshot(path=str(OUT/'nazk-dark.png'))
                        close_dialogs(page)
                        page.evaluate("openOperationalTask('aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')")
                        page.wait_for_selector('.operational-amcu-decision-cards>article')
                        amcu=page.locator('.operational-amcu-decision-cards>article').evaluate_all("ns=>ns.map(n=>({width:n.getBoundingClientRect().width,top:n.getBoundingClientRect().top,text:n.textContent}))")
                        check(len(amcu)==2 and abs(amcu[0]['width']-amcu[1]['width'])<2 and abs(amcu[0]['top']-amcu[1]['top'])<2,'AMCU equal compact basis/decision: '+tag,amcu)
                        metadata=page.locator('.operational-amcu-protocol-metadata').inner_text()
                        check('МЕТАДАНІ НОВОГО ДОКУМЕНТА' in metadata and 'МЕТАДАНІ СТАРОГО ДОКУМЕНТА' not in metadata,'AMCU saved metadata/current document does not choose max version: '+tag)
                        check(page.locator('a[href="'+DOC_NEW['download_url']+'"]').count()>0 and page.locator('a[href="'+DOC_NEW['pdf_url']+'"]').count()>0,'AMCU DOCX/PDF links retained: '+tag)
                        if role=='admin' and dark and winter:page.screenshot(path=str(OUT/'amcu-dark.png'))
                        close_dialogs(page)
                page.evaluate("showModule('workQueue');openWorkQueueView()")
                page.wait_for_timeout(250)
                cats=page.locator('#queueProtocolCategoryCards>button').evaluate_all('(ns)=>ns.map(n=>({y:n.getBoundingClientRect().y,width:n.getBoundingClientRect().width}))')
                check(len(cats)==7 and max(n['y'] for n in cats)-min(n['y'] for n in cats)<2,'Seven category cards on one row: '+role,cats)
                check(not page.locator('[data-queue-display="table"]').is_checked(),'New user table default off: '+role)
                check(all(page.locator('[data-queue-display="'+k+'"]').is_checked() for k in ['kpis','trend','distribution']),'Other defaults remain on: '+role)
                page.evaluate("""()=>{const input=document.querySelector('[data-queue-display="table"]');input.checked=true;input.dispatchEvent(new Event('change',{bubbles:true}))}""")
                check(page.locator('[data-queue-display="table"]').is_checked(),'Explicit table preference retained: '+role)
                page.evaluate("""()=>{const k='pqm.workQueue.statistics.v1:'+encodeURIComponent(currentAuthUser),saved=JSON.parse(localStorage.getItem(k));saved.settings.display.kpis=false;localStorage.setItem(k,JSON.stringify(saved))}""")
                page.reload(wait_until='load');page.wait_for_timeout(250)
                page.evaluate("showModule('workQueue');openWorkQueueView()")
                page.wait_for_timeout(120)
                check(page.locator('[data-queue-display="table"]').is_checked() and not page.locator('[data-queue-display="kpis"]').is_checked(),'Saved preferences survive real reload without default overwrite: '+role)
                page.evaluate("document.querySelector('#queueStatisticsDisplayReset').click()")
                check(not page.locator('[data-queue-display="table"]').is_checked(),'Reset uses same table-off default: '+role)
                if role=='admin':page.screenshot(path=str(OUT/'work-queue.png'))
                if role=='admin':
                    page.locator('#mainNav').screenshot(path=str(OUT/'navigation-bauble.png'))
                    for width in [1366,1536]:
                        page.set_viewport_size({'width':width,'height':790});page.wait_for_timeout(100)
                        check(page.locator('#winter-nav-star img').evaluate('n=>n.naturalWidth>0'),'Bauble remains loaded after viewport change '+str(width))
                    page.emulate_media(reduced_motion='reduce')
                    check(page.locator('#winter-nav-star').evaluate('n=>getComputedStyle(n).animationName')=='none','Bauble respects reduced motion')
                    page.emulate_media(reduced_motion='no-preference')
                    page.evaluate("window.dispatchEvent(new Event('blur'));window.dispatchEvent(new Event('focus'))")
                    page.wait_for_timeout(120)
                    check(page.locator('#winter-nav-star').count()==1,'Focus/resize does not duplicate ornament')
                page.evaluate("showModule('references');loadReferenceRegistry('nazk')")
                page.wait_for_timeout(150)
                check(page.locator('#refNazkBody tr').count()==4,'Reference keeps all NAZK rows: '+role)
                check(page.locator('#refNazkBody .registry-secondary-label').first.evaluate("n=>getComputedStyle(n).display")=='block','Reference ID has separate line: '+role)
                close_dialogs(page)
                page.evaluate("document.querySelector('#accountSettingsDialog').showModal()")
                body=page.locator('#accountSettingsForm>.account-settings-body')
                check(body.evaluate("n=>['auto','scroll'].includes(getComputedStyle(n).overflowY)"),'Cabinet scroll body retained: '+role)
                close_dialogs(page)
                if role=='admin':
                    page.evaluate("showModule('administration');setAdminTab('accounts')")
                    page.wait_for_timeout(100)
                    check(page.locator('#accessPanel').count()==1 and page.locator('#accessAccountsPanel').count()==1,'Accounts/roles collapsible sections reused')
                context.close()
            check(not [r for r in requests if r['method']!='GET'],'No UI business mutation requests',requests[-3:])
            check(not errors,'No uncaught browser errors',errors)
        finally:browser.close()

result={'status':'NOT_RUN','checks':checks,'errors':errors,'limitations':['Synthetic intercepted HTTP responses; no backend/Live/native-cache acceptance.']}
try:
    run();result['status']='PASS'
except Exception as exc:
    result['status']='FAIL';result['failure']=str(exc);traceback.print_exc()
finally:
    result['requests']=len(requests);result['fallback_fixture_endpoints']=sorted(set(unknown))
    (OUT/'browser-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'status':result['status'],'checks':len(checks),'errors':errors,'failure':result.get('failure')},ensure_ascii=False))
if result['status']!='PASS':sys.exit(1)
