from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib,json,re,sys
from playwright.sync_api import sync_playwright
def function(src,name):
 start=src.index('function '+name+'(');line=src[start:src.index('\n',start)]
 return line if line.endswith('}')else src[start:src.index('\n}',start)+2]
def observe(request,mapping,R,cookie):
 app=Path(mapping['app.js']).read_text('utf8');index=Path(mapping['index.html']).read_text('utf8');styles=list(dict.fromkeys(re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"?]+)',index)))
 script="const esc=v=>String(v??'').replace(/[&<>\"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;',\"'\":'&#39;'}[c]));\n"+'\n'.join(function(app,n)for n in ['displayDate','displayDateOnly','supplierEdrDatesHtml'])
 rows=[];errors=[];calls=[]
 from adapters.v333_browser_home import private_browser_environment
 with private_browser_environment(R)as browser_env,sync_playwright()as pw:
  browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,env=browser_env,args=['--no-sandbox','--no-proxy-server','--disable-background-networking'])
  try:
   for theme in ['light','dark']:
    ctx=browser.new_context(viewport={'width':1100,'height':420},locale='uk-UA',timezone_id='Europe/Kyiv')
    name,value=cookie.split('=',1);ctx.add_cookies([{'name':name,'value':value,'url':request['url']}]);ctx.route('**/*',lambda r:r.continue_()if r.request.url.startswith(request['url']+'/')else r.abort())
    page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:calls.append({'method':r.method,'url':r.url}))
    page.route('**/__independent_t0_retest',lambda r:r.fulfill(status=200,content_type='text/html',body='<html lang="uk"><meta charset="utf-8"><body><main style="padding:24px"><h2>Незалежний REG07-T0-READ retest</h2><dl id="profile" class="supplier-profile-grid"></dl></main></body></html>'))
    page.goto(request['url']+'/__independent_t0_retest')
    for n in styles:
     if n in mapping:page.add_style_tag(content=Path(mapping[n]).read_text('utf8'))
    page.evaluate('t=>document.documentElement.dataset.theme=t',theme);page.add_script_tag(content=script)
    actual=page.evaluate("""async code=>{const r=await fetch('/api/supplier-profile/'+code);if(!r.ok)throw Error('Native API '+r.status);const d=await r.json();document.querySelector('#profile').innerHTML=supplierEdrDatesHtml(d.edr_profile);const e=document.querySelector('.v331-verification-date'),dd=e.querySelector('dd');return{HTTP:r.status,profile:d.edr_profile,canonical:d.edr_canonical,label:e.querySelector('dt').innerText,display:dd.innerText,tooltip:dd.title,background:getComputedStyle(document.body).backgroundColor,color:getComputedStyle(document.body).color,box:dd.getBoundingClientRect().toJSON()}}""",request['code'])
    expected=datetime.fromisoformat(request['stamp'].replace('Z','+00:00')).astimezone(ZoneInfo('Europe/Kyiv')).strftime('%d.%m.%Y, %H:%M')
    assert actual['profile']['edr_checked_at']==actual['canonical']['verification_date']==request['stamp']
    assert actual['profile']['verification_source']==actual['canonical']['verification_event']['source']=='Prozorro qualification.date'
    assert actual['display']==expected and actual['label']=='Дата актуалізації'and request['stamp']in actual['tooltip'],actual
    page.locator('.v331-verification-date dd').hover();page.screenshot(path=str(R/('independent-profile-'+theme+'.png')))
    rows.append({'id':'actual-native-profile-'+theme,'outcome':'PASS','actual':actual});ctx.close()
  finally:browser.close()
 assert not errors and rows[0]['actual']['background']!=rows[1]['actual']['background']
 assert all(c['method']=='GET'and c['url'].startswith(request['url']+'/')for c in calls)
 (R/'BROWSER-INDEPENDENT.json').write_text(json.dumps({'outcomes':rows,'errors':errors,'calls':calls,'appSHA256':hashlib.sha256(Path(mapping['app.js']).read_bytes()).hexdigest(),'scope':'Exact unchanged renderer/CSS; actual authenticated native API while marker missing; no full UI acceptance repeated'},ensure_ascii=False,indent=2)+'\n',encoding='utf8')
