"""Addressed appeal regressions after shared DOCX-only action changes; offline full UI."""
from pathlib import Path
import json,copy
from datetime import datetime,timezone
from playwright.sync_api import sync_playwright
source=Path(__file__).with_name('v32_9_ui_followup.py')
env={'__file__':str(source),'__name__':'followup_inputs'}
code=source.read_text(encoding='utf-8');exec(compile(code[:code.index('\nrows=[]')],str(source),'exec'),env)
ns=env['ns'];out=env['OUT'];rows=[];errors=[]
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True,executable_path=str(Path.home()/'AppData/Local/ms-playwright/chromium-1228/chrome-win64/chrome.exe'))
 try:
  for role in ['admin','officer','viewer']:
   ns['role']=role;c=browser.new_context(viewport={'width':1536,'height':790},timezone_id='Europe/Kyiv',locale='uk-UA');c.route('**/*',env['route'])
   page=c.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.clock.install(time=datetime(2026,12,10,12,tzinfo=timezone.utc))
   page.goto('https://pqm-ui.local/',wait_until='load');page.wait_for_timeout(500)
   page.evaluate('window.copyText=text=>window.copied=text')
   for dark in [False,True]:
    for winter in [False,True]:
     page.evaluate("x=>{document.querySelectorAll('dialog[open]').forEach(d=>d.close());document.documentElement.dataset.theme=x.dark?'dark':'light';const i=document.querySelector('#pqmWinterEnabled');i.checked=x.winter;i.dispatchEvent(new Event('change',{bubbles:true}));openViolationReportById('fixture')}",{'dark':dark,'winter':winter})
     page.wait_for_selector('.violation-evidence-grid')
     box=page.locator('.violation-evidence-grid .pqm-expandable').first
     assert 'КІНЕЦЬ_ПОВНОГО_ТЕКСТУ' in box.text_content()
     before=len(ns['requests']);button=box.locator('button');button.click();assert button.get_attribute('aria-expanded')=='true';button.click();assert button.get_attribute('aria-expanded')=='false';assert len(ns['requests'])==before
     if role!='viewer':
      page.locator('[data-review="decision_justification"]').fill('НЕЗБЕРЕЖЕНЕ ОБҐРУНТУВАННЯ');page.locator('#requestCopyJustification').click();assert page.evaluate('window.copied')=='НЕЗБЕРЕЖЕНЕ ОБҐРУНТУВАННЯ'
     assert 'defendant_srn='+ns['CODE'] in page.locator('#requestHeaderMarketplace a').get_attribute('href')
     assert page.locator('[data-amcu-pdf-url],[data-download-protocol-pdf]').count()==0
     actions=page.evaluate("protocolDocumentActions({docxUrl:'/saved.docx',storedPdfUrl:'/saved.pdf'})")
     assert '/saved.docx' in actions and '/saved.pdf' in actions and '<button' not in actions
     assert '/saved.pdf' not in page.evaluate("protocolDocumentActions({docxUrl:'/saved.docx'})")
     rows.append({'role':role,'dark':dark,'winter':winter,'status':'PASS'})
   c.close()
  assert not errors;assert not [r for r in ns['requests'] if r['method']!='GET']
 finally:browser.close()
(out/'appeals-followup-results.json').write_text(json.dumps({'status':'PASS','rows':rows,'errors':errors,'scope':'Shared actions, full text/disclosure/copy, 3 roles × 2 themes × 2 seasons; no API writes'},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print('Appeal follow-up: 12 PASS; no browser errors or mutations')
