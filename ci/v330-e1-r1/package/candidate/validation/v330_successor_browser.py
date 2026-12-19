"""Real UI/HTTP, native controls, both themes and seasonal preference, no egress."""
import hashlib,json,os,re,subprocess,sys,time,traceback
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];OUT=Path(sys.argv[1]).resolve();OUT.mkdir(exist_ok=True,parents=True)
py=os.environ.get('PQM_V330_TEST_PYTHON','D:/AI/Codex/Projects/.pqm-ui-release-venv-20261117/Scripts/python.exe')
process=subprocess.Popen([py,'-B',str(ROOT/'validation/v330_successor_fixture.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',cwd=ROOT,env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONDONTWRITEBYTECODE':'1'})
result={'status':'ERROR','matrix':[]}
try:
    line=process.stdout.readline()
    if not line:raise RuntimeError(process.stderr.read())
    fixture=json.loads(line);url=fixture['url']
    with sync_playwright() as p:
        browser=p.chromium.launch(channel='chrome',headless=True)
        ctx=browser.new_context(viewport={'width':1536,'height':790},device_scale_factor=1,accept_downloads=True)
        ctx.route('**/*',lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
        login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'})
        assert login.status==200
        cookie=login.headers['set-cookie'].split(';')[0]
        cookie_name,cookie_value=cookie.split('=',1)
        ctx.add_cookies([{'name':cookie_name,'value':cookie_value,'url':url,'httpOnly':True,'sameSite':'Strict'}])
        page=ctx.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto(url,wait_until='networkidle');page.wait_for_function("typeof currentMe!=='undefined'&&currentMe?.role==='admin'")
        warning=page.locator('#nazkRefreshRequiredNotice');warning.wait_for(state='visible')
        assert warning.locator('strong').inner_text()=='Необхідно оновити реєстр НАЗК'
        assert warning.get_attribute('data-suppliers')=='1'
        page.reload(wait_until='networkidle');warning.wait_for(state='visible')
        for theme in ('light','dark'):
            assert ctx.request.patch(url+'/api/account',data={'color_scheme':theme},headers={'Cookie':cookie}).status==200
            page.evaluate('(theme)=>PqmThemeUI.apply(theme)',theme)
            for winter in (False,True):
                page.wait_for_selector('#pqmWinterEnabled',state='attached')
                page.evaluate('(value)=>{const c=document.querySelector("#pqmWinterEnabled");c.checked=value;c.dispatchEvent(new Event("change",{bubbles:true}))}',winter)
                page.wait_for_function('(value)=>document.documentElement.dataset.pqmWinter===value',arg='on' if winter else 'off')
                page.evaluate('(id)=>openOperationalTask(id)',fixture['taskId'])
                page.locator('.operational-add-response').click()
                proof=page.locator('[data-nazk-coverage]');proof.wait_for(state='visible')
                assert proof.locator('[data-nazk-record]').count()==10
                assert page.locator('.operational-context-card a[href^="https://example.invalid/court/"]').count()==10
                control=proof.locator('[data-op="proof_kind"]');control.focus();page.keyboard.press('ArrowDown');page.keyboard.press('Tab')
                assert proof.locator('[data-op="certificate_date"]').evaluate('(e)=>document.activeElement===e')
                style=control.evaluate('e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();return {color:s.color,background:s.backgroundColor,border:s.borderColor,outline:s.outlineStyle,width:r.width,left:r.left,right:r.right}}')
                assert style['width']>80 and style['left']>=0 and style['right']<=1536,style
                assert style['color']!=style['background'],style
                def luminance(css):
                    rgb=[float(x)/255 for x in re.findall(r'[\d.]+',css)[:3]]
                    values=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in rgb]
                    return sum(x*y for x,y in zip(values,(.2126,.7152,.0722)))
                fg,bg=luminance(style['color']),luminance(style['background'])
                contrast=(max(fg,bg)+.05)/(min(fg,bg)+.05)
                assert contrast>=4.5,(contrast,style)
                assert warning.is_visible()
                page.locator('[data-identity-correct]').click()
                reason=page.locator('[data-tax-reason]');reason.focus();page.keyboard.press('Tab')
                assert page.locator('[data-tax-verified]').evaluate('(e)=>document.activeElement===e')
                page.locator('#operationalTaskDialog').screenshot(path=str(OUT/f'coverage-{theme}-{int(winter)}.png'))
                result['matrix'].append({'theme':theme,'seasonalPreference':winter,'recordCount':10,'keyboard':'PASS','identityConfirmation':'PASS','contrast':contrast,'computedStyle':style})
        # Download the actual stored PDF via its visible authenticated link.
        page.evaluate('(id)=>openOperationalTask(id)',fixture['taskId'])
        pdf_link=page.locator('a[href="'+fixture['pdfUrl']+'"]')
        assert pdf_link.count()>=1
        with page.expect_download() as download:
            pdf_link.first.focus();page.keyboard.press('Enter')
        saved=Path(download.value.path()).read_bytes()
        original=Path(fixture['pdf']).read_bytes();assert saved==original and saved.startswith(b'%PDF-')
        pdf=Path(fixture['pdf']);temp=Path(fixture['temp']).resolve();assert pdf.resolve().is_relative_to(temp)
        pdf.write_bytes(b'invalid synthetic PDF')
        invalid=ctx.request.get(url+fixture['pdfUrl']+'?probe=invalid',headers={'Cookie':cookie})
        result['invalidPdfDiagnostic']={'status':invalid.status,'bodyPrefix':invalid.body()[:100].decode('utf-8',errors='replace'),'filePrefix':pdf.read_bytes()[:20].decode()}
        assert invalid.status==404,result['invalidPdfDiagnostic']
        pdf.unlink();assert ctx.request.get(url+fixture['pdfUrl']+'?probe=missing',headers={'Cookie':cookie}).status==404
        anon=browser.new_context();assert anon.request.get(url+fixture['pdfUrl']).status in (401,403)
        anon.close()
        page.locator('#operationalTaskDialog').evaluate('(e)=>e.close()')
        assert warning.is_visible()
        assert ctx.request.post(url+'/api/logout',headers={'Cookie':cookie}).status==204
        login=ctx.request.post(url+'/api/login',data={'username':'v330.admin','password':'LocalV330FixtureOnly!'})
        assert login.status==200
        cookie=login.headers['set-cookie'].split(';')[0];cookie_name,cookie_value=cookie.split('=',1)
        ctx.add_cookies([{'name':cookie_name,'value':cookie_value,'url':url,'httpOnly':True,'sameSite':'Strict'}])
        page.reload(wait_until='networkidle');warning.wait_for(state='visible')
        assert ctx.request.post(url+'/api/nazk-registry/refresh',data={'confirmed':True},headers={'Cookie':cookie}).status==202
        deadline=time.monotonic()+30
        while True:
            flag=ctx.request.get(url+'/api/nazk-refresh-required',headers={'Cookie':cookie}).json()
            if flag['required'] is False:break
            assert time.monotonic()<deadline,flag
            time.sleep(.1)
        page.evaluate('async()=>{await window.PqmNazkRefreshNotice.refresh()}')
        warning.wait_for(state='hidden',timeout=15000)
        assert warning.is_hidden(),warning.evaluate('(e)=>({html:e.outerHTML,style:getComputedStyle(e).display})')
        result['persistentNotice']={'afterReload':'PASS','afterDialogClose':'PASS','afterRelogin':'PASS','hiddenAfterActualRefresh':'PASS'}
        result.update(status='PASS',pageErrors=errors,pdf={'browserDownload':'PASS','sha256':hashlib.sha256(saved).hexdigest(),'invalid':404,'missing':404,'anonymous':'DENIED'})
        assert not errors,errors
        ctx.close();browser.close()
except Exception:result.update(status='ERROR',traceback=traceback.format_exc())
finally:
    process.stdin.write('\n');process.stdin.flush()
    stdout,stderr=process.communicate(timeout=30)
    (OUT/'browser-fixture.stderr.log').write_text(stderr,encoding='utf-8')
    result['fixtureExit']=process.returncode
    if process.returncode or 'Traceback' in stderr:result['status']='ERROR'
    (OUT/'browser-successor.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'status':result['status'],'matrix':len(result['matrix']),'fixtureExit':process.returncode}))
sys.exit(0 if result['status']=='PASS' else 1)
