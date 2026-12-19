"""Real local HTTP/SQLite browser checks; synthetic external Google boundary only."""
import json,os,subprocess,sys,time
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];OUT=Path(sys.argv[1]).resolve();OUT.mkdir(exist_ok=True,parents=True)
PYTHON=os.environ.get('PQM_V330_TEST_PYTHON',r'D:\AI\Codex\Projects\.pqm-ui-release-venv-20261117\Scripts\python.exe')
env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONDONTWRITEBYTECODE':'1'}
process=subprocess.Popen([PYTHON,'-B',str(ROOT/'validation/v330_fixture.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',env=env,cwd=ROOT)
results={'boundary':'shipped browser + real HTTP handlers + synthetic owned DB + mock external OAuth/Google GET','viewport':{'width':1536,'height':790},'themes':{}}
try:
    line=process.stdout.readline()
    if not line:raise RuntimeError(process.stderr.read())
    ready=json.loads(line);url=ready['url'];results['temp']=ready['temp']
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        context=browser.new_context(viewport=results['viewport'],device_scale_factor=1)
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
        response=context.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'})
        assert response.status==200,response.text()
        cookie=response.headers['set-cookie'].split(';')[0].split('=',1)
        context.add_cookies([{'name':cookie[0],'value':cookie[1],'url':url,'httpOnly':True,'sameSite':'Strict'}])
        page=context.new_page();errors=[];http_errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('response',lambda response:http_errors.append({'url':response.url,'status':response.status}) if response.status>=500 else None)
        page.goto(url,wait_until='networkidle');page.wait_for_function("typeof currentMe !== 'undefined' && currentMe?.role === 'admin'")
        assert page.locator('#loginOverlay').is_hidden() if page.locator('#loginOverlay').count() else True
        for theme in ('light','dark'):
            response=context.request.patch(url+'/api/account',data={'color_scheme':theme})
            assert response.status==200,response.text()
            page.evaluate('(theme)=>PqmThemeUI.apply(theme)',theme)
            page.evaluate("showModule('edrMonitoring');loadEdrMonitoring();loadSupplierEdrStatus()")
            page.locator('#edrMonitoringSync').wait_for(state='visible');page.locator('#edrMonitoringSync').click()
            page.locator('#googleReaderDialog').wait_for(state='visible')
            page.locator('#googleReaderSheet').select_option('ЮО')
            page.locator('#googleReaderPreview').click()
            page.wait_for_function("document.querySelector('#googleReaderPhase').textContent.includes('Preview готовий')")
            assert '88' in page.locator('#googleReaderApply').inner_text()
            page.evaluate('() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))')
            geometry=page.evaluate('''() => {
              const d=document.querySelector('#googleReaderDialog'),s=document.querySelector('#googleReaderScroll');
              const rect=n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,bottom:r.bottom}};
              return {dialog:rect(d),header:rect(d.querySelector('header')),footer:rect(d.querySelector('form>footer')),scroll:rect(s),scrollHeight:s.scrollHeight,clientHeight:s.clientHeight,dialogOverflow:getComputedStyle(d).overflow,background:getComputedStyle(d).backgroundColor,color:getComputedStyle(d).color,control:getComputedStyle(document.querySelector('#googleReaderSheet')).backgroundColor,focus:getComputedStyle(document.querySelector('#googleReaderApply')).getPropertyValue('--focus-ring').trim(),pageOverflow:document.documentElement.scrollWidth>innerWidth};
            }''')
            assert geometry['dialog']['y']>=0 and geometry['dialog']['bottom']<=790,geometry
            assert geometry['scrollHeight']>geometry['clientHeight'],geometry
            assert not geometry['pageOverflow'],geometry
            before=geometry['header']['y'];footer=geometry['footer']['y']
            page.locator('#googleReaderScroll').evaluate('(n)=>n.scrollTop=n.scrollHeight')
            geometry['headerAfter']=page.locator('#googleReaderDialog form>header').bounding_box()
            geometry['footerAfter']=page.locator('#googleReaderDialog form>footer').bounding_box()
            results['themes'][theme]={'geometry':geometry}
            page.locator('#googleReaderDialog').screenshot(path=str(OUT/f'diagnostic-reader-{theme}.png'))
            assert abs(geometry['headerAfter']['y']-before)<1,geometry
            assert abs(geometry['footerAfter']['y']-footer)<1,geometry
            page.locator('#googleReaderFilter').select_option('conflict');assert page.locator('.google-reader-item').count()==2
            with page.expect_download() as download:page.locator('#googleReaderExport').click()
            assert download.value.suggested_filename.endswith('.xlsx')
            page.locator('#googleReaderFilter').select_option('all')
            page.locator('#googleReaderDialog').screenshot(path=str(OUT/f'reader-{theme}.png'))
            # Closing the dialog preserves server cycle; reopening needs no new Preview.
            page.locator('#googleReaderDialog .dialog-close').click();page.locator('#edrMonitoringSync').click()
            page.wait_for_function("document.querySelector('#googleReaderPhase').textContent.includes('Preview готовий')")
            if theme=='dark':
                page.locator('#googleReaderApply').click();page.wait_for_function("document.querySelector('#googleReaderPhase').textContent.includes('Apply завершено')")
                assert '88' in page.locator('#googleReaderSummary').inner_text()
                assert page.locator('#googleReaderApply').is_disabled()
            page.locator('#googleReaderDialog .dialog-close').click()
            page.evaluate("showModule('administration');setAdminTab('sync')")
            page.wait_for_function("document.querySelectorAll('#schedulerJobs > article,#schedulerJobs > .google-runtime-panel').length===4")
            cards=page.locator('#schedulerJobs > *').evaluate_all('(nodes)=>nodes.map(n=>{const r=n.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,text:n.innerText,background:getComputedStyle(n).backgroundColor}})')
            assert len(cards)==4 and max(c['y'] for c in cards)-min(c['y'] for c in cards)<2,cards
            assert max(c['height'] for c in cards)-min(c['height'] for c in cards)<2,cards
            assert not page.locator('[data-admin-tab="sheets"]').count()
            assert not page.locator('[id^="googleWriter"]').count()
            assert 'Сформувати Preview' not in page.locator('.google-runtime-panel').inner_text()
            page.locator('#schedulerJobs').screenshot(path=str(OUT/f'admin-{theme}.png'))
            page.evaluate("PqmSupplierClassification.openSingle('10000000','СИНТЕТИЧНИЙ ПОСТАЧАЛЬНИК')")
            page.locator('#supplierClassificationDialog [name="subject"]').wait_for(state='visible')
            page.locator('#supplierClassificationDialog [name="subject"]').select_option('nonexistent')
            assert 'Неіснуючі' in page.locator('#supplierClassificationDialog [name="subject"] option:checked').inner_text()
            page.locator('#supplierClassificationDialog .dialog-close').click()
            results['themes'][theme]={'geometry':geometry,'cards':cards}
        assert not errors,errors
        assert not http_errors,http_errors
        results['pageErrors']=errors;results['http5xx']=http_errors;results['status']='PASS'
        context.close();browser.close()
finally:
    process.stdin.write('stop\n');process.stdin.flush()
    stdout,stderr=process.communicate(timeout=20)
    (OUT/'browser-fixture.stderr.txt').write_text(stderr,encoding='utf-8')
    results['fixtureExit']=process.returncode
    (OUT/'browser.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'status':results.get('status','ERROR'),'themes':list(results['themes']),'fixtureExit':process.returncode}))
