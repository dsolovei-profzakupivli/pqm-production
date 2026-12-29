def run(page,url,output,server):
 import json,uuid
 checks=[]
 def check(n,v):checks.append({'id':n,'PASS':bool(v)});assert v,n
 def api(path,method='GET',data=None):
  x=page.evaluate("async p=>{const r=await fetch('/api/declensions/'+p.path,{method:p.method,headers:{'Content-Type':'application/json'},...(p.data===null?{}:{body:JSON.stringify(p.data)})});return {status:r.status,data:await r.json()}}",{'path':path,'method':method,'data':data});assert x['status']==200,x;return x['data']
 for theme in ['light','dark']:
  name='REG14 OWN '+theme;source={'descriptor':{'entity_type':'other','full_original':name,'short_original':None}};ctx=api('context','POST',source)
  record=api('name-versions','POST',{**source,'descriptor_digest':ctx['descriptor_digest'],'reuse_digest':ctx['reuse_digest'],'expected_identity_revision':ctx['identity_revision'],'request_id':str(uuid.uuid4())})['record'];vid=record['name_version_id']
  fields={'full.genitive':'OWN SAVED FORM'};review=api('review','POST',{'name_version_id':vid,'fields':fields})
  api('records/'+vid,'PATCH',{'expected_revision':record['edit_revision'],'fields':fields,'field_receipts':review['field_receipts'],'statement_version':review['statement_version'],'request_id':str(uuid.uuid4())})
  history=api('records/'+vid+'/history')['forms']
  page.evaluate('(t)=>{PqmThemeUI.apply(t);showModule("references");setReferenceTab("declension")}',theme)
  row=page.locator('#declensionBody tr').filter(has_text=name);row.wait_for();buttons=row.locator('button');check(theme+' pencil/trash exactly two',buttons.count()==2)
  check(theme+' compact buttons',all((b:=buttons.nth(i).bounding_box()) and b['width']<=40 and b['height']<=40 for i in range(2)))
  row.locator('[data-declension-edit]').click();page.wait_for_selector('dialog.reg08-dialog[open]');check(theme+' actual shared editor',page.locator('dialog.reg08-dialog[open] [data-field="full.genitive"]').input_value()=='OWN SAVED FORM');page.locator('dialog.reg08-dialog[open] header button').click()
  page.once('dialog',lambda d:d.dismiss());row.locator('[data-declension-delete]').click();check(theme+' cancel delete retains forms',api('records/'+vid+'/history')['forms']==history and row.count()==1)
  page.screenshot(path=str(output/('reg14-'+theme+'.png')))
  page.once('dialog',lambda d:d.accept());row.locator('[data-declension-delete]').click();row.wait_for(state='detached')
  with server.db() as c:retired=c.execute('SELECT retired_at_change_set_id FROM declension_name_versions WHERE name_version_id=?',(vid,)).fetchone()[0]
  check(theme+' confirmed delete retains immutable history',bool(retired) and api('records/'+vid+'/history')['forms']==history)
 check('viewer real login',page.context.request.post(url+'/api/login',data={'username':'v330.viewer','password':'LocalV330FixtureOnly!'}).status==200)
 page.reload(wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'");page.evaluate('()=>{showModule("references");setReferenceTab("declension")}');page.wait_for_selector('#declensionBody tr')
 check('viewer has no edit/delete controls',page.locator('#declensionBody [data-declension-edit],#declensionBody [data-declension-delete]').count()==0)
 (output/'REG14-CONTROLS.json').write_text(json.dumps(checks,indent=2)+'\n',encoding='utf-8');return checks
