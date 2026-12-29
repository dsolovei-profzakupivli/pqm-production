"""Permanent full browser contracts, driven by an explicitly owned HTTP fixture."""
import json
from pathlib import Path

def run(ctx,page,S,T,F,native,R,mode,save):
    assert Path(S.DB_PATH).resolve().is_relative_to(Path(F.TEMP).resolve())
    helper=native.HistoricalReview(methodName='runTest');results=[];network=[]
    def record(name,details):
        results.append({'id':name,'outcome':'PASS','details':details});save('BROWSER-OUTCOMES.json',results)
    def observed(response):
        if '/api/operational-tasks/'in response.url:
            network.append({'url':response.url,'method':response.request.method,'payload':response.request.post_data_json if response.request.post_data else None,'status':response.status,'response':response.json()});save('BROWSER-HTTP.json',network)
    page.on('response',observed)
    def open_form(tid):
        page.evaluate('async id=>await openOperationalTask(id)',tid);page.locator('.operational-edit-response').first.click();form=page.locator('.v332-information-form');form.wait_for();return form
    def fill(form,certificate=False,missing=False):
        form.locator('[data-op=information_source]').select_option('certificate'if certificate else'other')
        form.locator('[data-op=information_result]').select_option('refutes')
        if certificate:form.locator('[data-op=certificate_date]').fill('2026-11-25')
        else:form.locator('[data-op=document_reference]').fill('Власний висновок щодо іншої особи');form.locator('[data-op=response_date]').fill('2026-11-25')
        form.locator('[data-op=incoming_number]').fill('OWN-2471');form.locator('[data-op=reference_url]').fill('https://example.invalid/own-proof')
        form.locator('[data-op=summary]').fill('Власна незмінна чернетка REG-12')
        form.locator('[data-comment-toggle]').check();form.locator('[data-op=comment]').fill('Документально досліджено реквізити та належність запису іншій особі')
        if not certificate or missing:
            for box in form.locator('[data-nazk-record]').all():box.check()
        if missing:form.locator('[data-nazk-missing]').check()
        form.locator('[data-information-document]').check()
    def preview(form):
        with page.expect_response(lambda r:r.request.method=='POST'and'/responses/'in r.url and r.url.endswith('/preview'))as rr:form.locator('[data-inline-save]').click()
        assert rr.value.status==200,rr.value.text()
        form.locator('[data-impact-reason]').wait_for();return rr.value.json()
    def finish(form):
        form.locator('[data-impact-reason]').fill('Власне захищене уточнення в браузері');form.locator('[data-impact-confirm]').check();form.locator('[data-information-document]').check()
        with page.expect_response(lambda r:r.request.method=='PATCH'and'/responses/'in r.url)as rr:form.locator('[data-inline-save]').click()
        assert rr.value.status==200,rr.value.text();page.wait_for_function('!document.querySelector(".v332-information-form")');return rr.value.json()
    def close():
        if page.locator('#operationalTaskDialog').evaluate('(e)=>e.open'):page.locator('#operationalTaskDialog').evaluate('(e)=>e.close()')
    def wire():return page.evaluate('''()=>JSON.parse(JSON.stringify(unifiedNazkPayload(document.querySelector('.v332-information-form'),activeOperationalTask,activeOperationalTask.responses[0])))''')
    for theme in ('light','dark'):
        page.evaluate('t=>PqmThemeUI.apply(t)',theme)
        for tag,cycle,certificate,missing,count,number in [('historical-individual',False,False,False,2,False),('cycle-individual',True,False,False,1,True),('historical-certificate',False,True,False,1,True),('historical-missing-date',False,True,True,1,False)]:
            T.setUp();tid,cid,eid=helper.seed(cycle,count,number,date=''if missing else'2026-11-20');before=helper.stored(cid)
            form=open_form(tid);assert form.locator('[data-edit-historical-tax]').count()==0;fill(form,certificate,missing)
            p=wire();assert len(p['record_fingerprints'])==count and all(len(v)==64 for v in p['record_fingerprints'].values())
            preview(form);saved=finish(form);reopened=T.card(tid);after=helper.stored(cid)
            assert reopened['status']=='completed'and reopened['responses'][0]['canonical_version_count']==2
            assert before['check']==after['check']and before['documents']==after['documents']and before['evidence'][0]==after['evidence'][0]and before['sources']==after['sources']
            page.screenshot(path=str(R/(tag+'-'+theme+'.png')));record('REG12.'+tag+'.'+theme,{'actualBrowserPayload':p,'httpSave':200,'status':reopened['status'],'canonicalVersions':2,'historicalDecisionAndOriginalDocumentUnchanged':True});close()
        # Actual changed data while protected impact token is already displayed.
        T.setUp();tid,cid,eid=helper.seed(True);form=open_form(tid);fill(form);first_preview=preview(form)
        with S.db()as con:
            data=json.loads(con.execute('SELECT payload_json FROM nazk_v33_facts WHERE check_id=?',(cid,)).fetchone()[0]);data['court_case_number']='OWN new case after preview'
            con.execute('UPDATE nazk_v33_facts SET payload_json=?,fingerprint=?WHERE check_id=?',(S.nazk_v33.packed(data),S.nazk_v33.fingerprint(data),cid))
        form.locator('[data-impact-reason]').fill('Стара підстава');form.locator('[data-impact-confirm]').check();form.locator('[data-information-document]').check()
        with page.expect_response(lambda r:r.request.method=='PATCH'and'/responses/'in r.url)as refused:form.locator('[data-inline-save]').click()
        assert refused.value.status==400 and refused.value.json()['code']=='NAZK_RECORD_FINGERPRINT_STALE'
        form.locator('[data-nazk-context-reload]').wait_for();assert not form.locator('[data-information-document]').is_checked();assert form.locator('[data-document-impact]').count()==0
        form.locator('[data-nazk-context-reload]').click();page.wait_for_function('!document.querySelector("[data-nazk-context-confirm]").disabled')
        diff=form.locator('[data-context-diff]').inner_text();assert '591/6985/18'in diff and'OWN new case after preview'in diff
        assert form.locator('[data-op=summary]').input_value()=='Власна незмінна чернетка REG-12'
        assert not form.locator('[data-information-document]').is_checked()and not form.locator('[data-nazk-context-confirm]').is_checked()
        before_calls=len([r for r in network if r['method']in('POST','PATCH') and'/responses/'in r['url']]);form.locator('[data-information-document]').check();form.locator('[data-inline-save]').click();page.wait_for_timeout(100)
        assert len([r for r in network if r['method']in('POST','PATCH') and'/responses/'in r['url']])==before_calls
        # A local reapproval guard must not create an impact panel or issue a save.
        assert form.locator('[data-document-impact]').count()==0
        form.locator('[data-nazk-context-confirm]').check();form.locator('[data-information-document]').check();second_preview=preview(form);assert second_preview['impact_token']!=first_preview['impact_token']
        page.screenshot(path=str(R/('requisites-diff-'+theme+'.png')));finish(form)
        record('REG12.refresh-changed-context.'+theme,{'diff':diff,'draftRetained':True,'previousApprovalsReset':True,'newImpactToken':True,'actualHTTPRefusalThenSave':True});close()
        # First protected request loses a hash at an owned transport boundary.
        T.setUp();tid,cid,eid=helper.seed(False);form=open_form(tid);fill(form)
        root=T.card(tid)['responses'][0]['canonical_root_key'].replace(':','');url=T.url+'/api/operational-tasks/'+tid+'/responses/'+root+'/preview';intercepted=[]
        def incomplete(route):
            p=route.request.post_data_json;p['record_fingerprints']={};intercepted.append(p);route.continue_(post_data=json.dumps(p))
        page.route(url,incomplete,times=1)
        with page.expect_response(lambda r:r.url==url)as refused:form.locator('[data-inline-save]').click()
        assert refused.value.status==400 and refused.value.json()['code']=='NAZK_RECORD_CONTEXT_INCOMPLETE'
        assert 'змінилися'not in refused.value.json()['error'];form.locator('[data-nazk-context-reload]').click();page.wait_for_function('!document.querySelector("[data-nazk-context-confirm]").disabled')
        assert 'реквізити не змінилися'in form.locator('[data-context-diff]').inner_text();form.locator('[data-nazk-context-confirm]').check();form.locator('[data-information-document]').check();preview(form);finish(form)
        record('REG12.refresh-incomplete-context.'+theme,{'missingHashRejected':True,'notMisreportedAsChanged':True,'rereadAndExplicitReapproval':True,'httpSave':200});close()
        # Pure stale impact token and a locally changed draft have explicit recovery.
        T.setUp();tid,cid,eid=helper.seed(False);form=open_form(tid);fill(form);preview(form)
        form.locator('[data-op=summary]').fill('Власна змінена чернетка після Preview');form.locator('[data-information-document]').check();form.locator('[data-inline-save]').click()
        assert form.get_attribute('data-mutation-unknown')is None and form.locator('[data-document-impact]').count()==0
        preview(form);form.evaluate("e=>{e._impact.preview.impact_token='0'.repeat(64)}")
        form.locator('[data-impact-reason]').fill('Власний negative control');form.locator('[data-impact-confirm]').check();form.locator('[data-information-document]').check()
        with page.expect_response(lambda r:r.request.method=='PATCH'and'/responses/'in r.url)as refused:form.locator('[data-inline-save]').click()
        assert refused.value.status==400;form.locator('[data-nazk-context-reload]').click();page.wait_for_function('!document.querySelector("[data-nazk-context-confirm]").disabled')
        assert form.locator('[data-op=summary]').input_value()=='Власна змінена чернетка після Preview'
        assert not form.locator('[data-information-document]').is_checked()and form.locator('[data-document-impact]').count()==0
        form.locator('[data-nazk-context-confirm]').check();form.locator('[data-information-document]').check();preview(form);finish(form)
        record('REG12.refresh-stale-impact-token.'+theme,{'invalidImpactTokenRejected':True,'localDraftChangeNotMisreportedAsUnknownMutation':True,'draftPreserved':True,'allApprovalsReentered':True,'httpSave':200});close()
        # Same historical identity condition in both deployment modes: absent then documented.
        for fop in (False,True):
            T.setUp();ident='3410817614'if fop else'1234567890';code='3410817614'if fop else'00123456';tid,cid,eid=helper.seed(True,code=code,ident=ident,sheet='ФОП'if fop else'ЮО')
            with S.db()as con:
                con.execute("UPDATE supplier_nazk_checks SET person_tax_id=''WHERE id=?",(cid,))
                if fop:
                    con.execute("UPDATE supplier_edr_profiles SET manager_name='Іваненко Іван Іванович',source_sheet='ФОП'WHERE supplier_code=?",(code,))
                    con.execute("UPDATE supplier_managers SET manager_tax_id='',manager_tax_id_verified_at='',manager_tax_id_verified_by=''WHERE supplier_code=?",(code,))
                    assert S.nazk_v33.trusted_person_tax(con,S.nazk_v33.manager(con,code))==ident
            form=open_form(tid);assert form.locator('[data-edit-historical-tax]').count()==1;fill(form)
            form.locator('[data-edit-historical-tax]').fill(ident);form.locator('[data-edit-same-person]').check()
            form.locator('[data-information-document]').check();preview(form);finish(form);form=open_form(tid)
            assert form.locator('[data-edit-historical-tax]').count()==0
            record('REG12.historical-identity-condition.'+('fop'if fop else'legal')+'.'+theme,{'unknownIdentityNeedsDocumentaryConfirmation':True,'confirmedHistoricalIdentityNotRequestedAgain':True,'currentFOPIdentifierNotCopiedAutomatically':fop,'mode':mode});close()
        # REG-10: same long name and long remarks in the actual registry row.
        T.setUp();T.seed(count=0);T.seed(code='00987654',count=0);T.seed(code='3410817614',count=0,sheet='ФОП')
        long_name='ТОВАРИСТВО З ОБМЕЖЕНОЮ ВІДПОВІДАЛЬНІСТЮ «ВЛАСНА ДУЖЕ ДОВГА НАЗВА УЧАСНИКА ДЛЯ ПЕРЕВІРКИ ПОВНОГО ВІДОБРАЖЕННЯ БЕЗ СКОРОЧЕННЯ ТА ОБРІЗАННЯ У РЕЄСТРІ ЗАЯВОК»'
        remarks=('Власне довге зауваження; його згортання має зберегтися. '*14).strip();fop_name='ФОП Марченко Сергій Миколайович'
        with S.db()as con:
            for code,name in [('00123456',long_name),('00987654','ТОВ «Коротка назва»'),('3410817614',fop_name)]:con.execute('UPDATE submissions SET supplier_name=?WHERE supplier_code=?',(name,code))
            con.execute('UPDATE application_fields SET protocol_remarks=?WHERE submission_id=?',(remarks,'v330-00123456'))
        page.evaluate("async()=>{showModule('applications');await loadRows()}")
        original_widths=page.evaluate('getCols().map(c=>[c.key,c.width])')
        for density in ('comfortable','compact'):
            page.evaluate('v=>{document.body.dataset.density=v;render()}',density)
            row=page.locator('#applicationsTable tbody tr[data-id="v330-00123456"]');row.wait_for()
            cell=row.locator('[data-column-key=participant]');page.wait_for_timeout(200)
            assert cell.locator('.pqm-expand-toggle,.pqm-expandable').count()==0;assert long_name in cell.inner_text()
            assert row.locator('[data-column-key=protocolRemarks] .pqm-expand-toggle').count()>0
            geometry=cell.evaluate('''e=>{const main=e.querySelector('.cell-main'),range=document.createRange();range.selectNodeContents(main);const a=range.getBoundingClientRect(),b=e.getBoundingClientRect();return{width:b.width,height:b.height,textHeight:a.height,textRight:a.right,cellRight:b.right,scrollHeight:main.scrollHeight,clientHeight:main.clientHeight}}''')
            assert geometry['scrollHeight']<=geometry['clientHeight']+1 and geometry['textRight']<=geometry['cellRight']+1,geometry
            short=page.locator('#applicationsTable tbody tr[data-id="v330-00987654"]');assert row.evaluate('e=>e.getBoundingClientRect().height')>short.evaluate('e=>e.getBoundingClientRect().height')
            cell.locator('[data-copy-key=participant]').click();assert page.evaluate('navigator.clipboard.readText()')==long_name
            selected=row.locator('.row-check');selected.check();assert page.evaluate("selected.has('v330-00123456')");selected.uncheck();assert not page.evaluate("selected.has('v330-00123456')")
            assert page.evaluate('getCols().map(c=>[c.key,c.width])')==original_widths
            for code,name in [('00987654','ТОВ «Коротка назва»'),('3410817614',fop_name)]:
                other=page.locator('#applicationsTable tbody tr[data-id="v330-'+code+'"] [data-column-key=participant]');assert name in other.inner_text()and other.locator('.pqm-expand-toggle').count()==0
            # Toggle real remarks control; participant stays fully visible.
            toggle=row.locator('[data-column-key=protocolRemarks] .pqm-expand-toggle').first;toggle.click();assert toggle.get_attribute('aria-expanded')=='true';toggle.click();assert toggle.get_attribute('aria-expanded')=='false'
            assert cell.locator('.pqm-expand-toggle').count()==0;page.screenshot(path=str(R/('participant-'+theme+'-'+density+'.png')))
            record('REG10.registry-names.'+theme+'.'+density,{'fullLegalName':long_name,'fopName':fop_name,'noNameCollapse':True,'clipboardExact':True,'remarksCollapseRetained':True,'checkboxSelectionRetained':True,'columnWidthsUnchanged':True,'geometry':geometry})
    return results
