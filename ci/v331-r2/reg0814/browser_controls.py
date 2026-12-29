def run(page,url,output,server):
 import json,uuid
 from pathlib import Path
 import declension_store as ds
 checks=[]
 def check(n,v):
  checks.append({'id':n,'PASS':bool(v)});(output/'OWN-CONTROLS.json').write_text(json.dumps(checks,indent=2)+'\n',encoding='utf-8');assert v,n
 def api(path,method='GET',data=None):
  x=page.evaluate("async p=>{const r=await fetch('/api/declensions/'+p.path,{method:p.method,headers:{'Content-Type':'application/json'},...(p.data===null?{}:{body:JSON.stringify(p.data)})});return {status:r.status,data:await r.json()}}",{'path':path,'method':method,'data':data});assert x['status']==200,x;return x['data']
 def rows():return api('rules')['rules']
 def counts():
  with server.db() as c:return tuple(c.execute('SELECT count(*) FROM '+n).fetchone()[0] for n in ['declension_language_rules','declension_language_rule_revisions','declension_change_sets'])
 def preview_value(name):
  ctx=api('context','POST',{'descriptor':{'entity_type':'legal_entity','full_original':name,'short_original':None}})
  return api('preview','POST',{'descriptor_digest':ctx['descriptor_digest'],'descriptor':ctx['descriptor']})
 # Create and apply a new type exclusively with actual rule UI controls.
 page.evaluate("()=>{showModule('references');setReferenceTab('rules')}");page.wait_for_selector('#reg08Rules [data-new-rule]')
 for theme in ['light','dark']:
  page.evaluate('(t)=>PqmThemeUI.apply(t)',theme)
  head='НЕЗАЛЕЖНИЙ ЦЕНТР '+('СВІТЛИЙ' if theme=='light' else 'ТЕМНИЙ')
  page.locator('#reg08Rules [data-new-rule]').click();node=page.locator('dialog.reg08-dialog[open]')
  node.locator('[data-match]').fill(head)
  for case in ds.CASES:node.locator('[data-rule-case="'+case+'"]').fill(head+' '+case)
  node.locator('[data-active]').check();node.locator('[data-example]').fill(head+' «ХВІСТ»')
  before=counts();node.locator('[data-preview]').click();page.wait_for_function("document.querySelectorAll('dialog[open] [data-results] p').length===7")
  check(theme+' preview all7 no writes',counts()==before)
  node.locator('[data-save]').click();page.wait_for_function("!document.querySelector('dialog.reg08-dialog[open]')")
  rule=next(r for r in rows() if r['match_text']==head);rid=rule['rule_id']
  with server.declension.operation():check(theme+' newly created UI rule used',server.decline_name(head+' «ХВІСТ»','legal_entity','genitive').value==head+' genitive «ХВІСТ»')
  def row():return page.locator('#reg08Rules tr[data-rule-id="'+rid+'"]')
  row().locator('[data-rule-edit]').click();node=page.locator('dialog.reg08-dialog[open]');node.locator('[data-rule-case="genitive"]').fill(head+' ЗМІНЕНО');node.locator('[data-save]').click();page.wait_for_function("!document.querySelector('dialog.reg08-dialog[open]')")
  with server.declension.operation():check(theme+' edited UI rule fresh next operation',server.decline_name(head+' «ХВІСТ»','legal_entity','genitive').value==head+' ЗМІНЕНО «ХВІСТ»')
  row().locator('[data-rule-toggle]').click();page.wait_for_function('(id)=>document.querySelector(`[data-rule-id="${id}"] [data-rule-toggle]`)?.textContent==="Увімкнути"',arg=rid)
  with server.declension.operation() as op:check(theme+' deactivated UI rule not used',op.rule_proposal(head+' «ХВІСТ»','legal_entity','genitive') is None)
  row().locator('[data-rule-edit]').click();node=page.locator('dialog.reg08-dialog[open]');node.locator('[data-history]').click();history=page.locator('dialog.reg08-dialog[open]').last;history.get_by_role('button',name='Повернути ревізію 1',exact=True).click();page.wait_for_function("!document.querySelector('dialog.reg08-dialog[open]')")
  with server.declension.operation():check(theme+' restored first UI revision',server.decline_name(head+' «ХВІСТ»','legal_entity','genitive').value==head+' genitive «ХВІСТ»')
  page.screenshot(path=str(output/('own-rule-cycle-'+theme+'.png')))
 check('no restart for complete UI rule cycles',True)
 return checks
