"""Addressed code/UI rollback on the very same post-cutover synthetic SQLite."""
def run(page,url,output,server,switch):
 import json,uuid
 cases=[]
 def check(name,value):
  assert value,name
  cases.append({'id':name,'status':'PASS'})
 def api(path,method='GET',data=None):
  response=page.evaluate("async p=>{const r=await fetch('/api/declensions/'+p.path,{method:p.method,headers:{'Content-Type':'application/json'},...(p.data===null?{}:{body:JSON.stringify(p.data)})});return {status:r.status,data:await r.json()}}",{'path':path,'method':method,'data':data})
  assert response['status']==200,(path,response['status'],response['data'])
  return response['data']
 def snapshot():
  with server.db()as c:
   return {table:[tuple(row)for row in c.execute('SELECT * FROM '+table+' ORDER BY 1')]for table in
    ('declension_subjects','declension_name_versions','declension_form_revisions','declension_form_heads','declension_change_sets','declension_legacy_origins','declension_language_rules','declension_language_rule_revisions')}
 page.evaluate("()=>openDeclensionEditor({entity_type:'other',original:'ROLLBACK OWNED SUBJECT'})")
 page.wait_for_selector('dialog.reg08-dialog [data-field="full.genitive"]')
 node=page.locator('dialog.reg08-dialog[open]')
 node.locator('[data-field="full.genitive"]').fill('MANUAL FORM BEFORE ROLLBACK')
 node.locator('[data-confirm]').check();node.locator('[data-save]').click()
 page.wait_for_function("!document.querySelector('dialog.reg08-dialog[open]')")
 records=api('records')['records'];record=next(r for r in records if r.get('full_original')=='ROLLBACK OWNED SUBJECT');vid=record['name_version_id']
 rule=next(r for r in api('rules')['rules']if r['engine_source_key'])
 import declension_store as ds
 payload={'match_text':rule['match_text'],'forms':{c:rule[c]for c in ds.CASES},'entity_types':['legal_entity'],'name_kinds':['full','short'],'active':True,
          'expected_revision':rule['edit_revision'],'request_id':str(uuid.uuid4())}
 payload['forms']['genitive']='ЗМІНЕНО ДО СУМІСНОГО РЕЖИМУ'
 api('rules/'+rule['rule_id'],'PATCH',payload)
 before=snapshot();before_csv=server.declension.DEFAULT_OVERRIDES_PATH
 before_csv=(before_csv.read_bytes()if before_csv.exists()else None)
 switch['active']=True
 page.reload(wait_until='domcontentloaded');page.wait_for_function("document.documentElement.dataset.pqmBoot==='ready'")
 check('same8 SQLite tables and every row survive code/UI switch',snapshot()==before)
 check('new manual form readable through compatibility API',api('records/'+vid)['fields']['full.genitive']['value_text']=='MANUAL FORM BEFORE ROLLBACK')
 check('new rule head survives compatibility switch',next(r for r in api('rules')['rules']if r['rule_id']==rule['rule_id'])['genitive']==payload['forms']['genitive'])
 page.evaluate('(id)=>openDeclensionEditor({id})',vid)
 page.wait_for_selector('dialog.reg08-dialog [data-field="full.genitive"]');node=page.locator('dialog.reg08-dialog[open]')
 check('identified compatibility build actually loaded','сумісний ручний режим'in node.locator('h2').inner_text())
 check('automatic UI proposal disabled without CSV fallback',not node.locator('[data-generate]').is_visible())
 check('postcutover manual value visible',node.locator('[data-field="full.genitive"]').input_value()=='MANUAL FORM BEFORE ROLLBACK')
 node.locator('[data-field="full.dative"]').fill('MANUAL FORM AFTER ROLLBACK')
 node.locator('[data-confirm]').check();node.locator('[data-save]').click()
 page.wait_for_function("!document.querySelector('dialog.reg08-dialog[open]')")
 current=api('records/'+vid)
 check('compatibility saves new confirmed forms atomically',current['fields']['full.dative']['value_text']=='MANUAL FORM AFTER ROLLBACK'and current['fields']['full.dative']['verification_state']=='confirmed')
 history=api('records/'+vid+'/history')
 check('before and after forms retained with history',set(r['value_text']for r in history['forms'])>={'MANUAL FORM BEFORE ROLLBACK','MANUAL FORM AFTER ROLLBACK'})
 page.evaluate("()=>{showModule('references');setReferenceTab('rules')}")
 page.wait_for_selector('#reg08Rules tr[data-rule-id]')
 row=page.locator('#reg08Rules tr[data-rule-id="'+rule['rule_id']+'"]');row.locator('[data-rule-edit]').click()
 node=page.locator('dialog.reg08-dialog[open]');node.locator('[data-rule-case="genitive"]').fill('ЗМІНЕНО У СУМІСНОМУ РЕЖИМІ');node.locator('[data-save]').click()
 page.wait_for_function("!document.querySelector('dialog.reg08-dialog[open]')")
 check('compatibility retains managed rule editing without deployment',next(r for r in api('rules')['rules']if r['rule_id']==rule['rule_id'])['genitive']=='ЗМІНЕНО У СУМІСНОМУ РЕЖИМІ')
 check('all prior immutable table rows retained',all(set(rows)<=set(snapshot()[table])for table,rows in before.items()if table in('declension_form_revisions','declension_change_sets','declension_legacy_origins','declension_language_rule_revisions')))
 csv_path=server.declension.DEFAULT_OVERRIDES_PATH
 check('CSV unchanged and SQLite remains sole authority',(csv_path.read_bytes()if csv_path.exists()else None)==before_csv and api('state')['authority']=='sqlite')
 for theme in('light','dark'):
  page.evaluate('(theme)=>PqmThemeUI.apply(theme)',theme);page.screenshot(path=str(output/('compatibility-'+theme+'.png')))
 (output/'ROLLBACK-ROW-CONSERVATION.json').write_text(json.dumps({'tables':{k:{'before':len(v),'after':len(snapshot()[k])}for k,v in before.items()},'cases':cases},indent=2)+'\n',encoding='utf-8')
 return cases
