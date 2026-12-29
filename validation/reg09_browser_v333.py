"""REG09 actual native confirm dialogs and last-trigger projection, no manual run."""
from pathlib import Path
def run(page,S,T,F,R,mode,save):
    assert Path(S.DB_PATH).resolve().is_relative_to(Path(F.TEMP).resolve())
    T.setUp();results=[];dialogs=[];requests=[]
    def on_dialog(dialog):dialogs.append(dialog.message);dialog.dismiss()
    def on_request(request):requests.append({'method':request.method,'url':request.url})
    page.on('dialog',on_dialog);page.on('request',on_request)
    try:
        with S.db()as con:before=[tuple(r)for r in con.execute('SELECT *FROM scheduler_job_settings ORDER BY job_key')]
        for name,expression in [('applications','sync()'),('suppliers','refreshSupplierRegistry()'),('appeals','syncViolationReports()'),('frameworks','refreshFrameworksFromProzorro()'),('nazk','refreshReference("nazk")')]:
            n=len(dialogs);page.evaluate('async()=>await '+expression);assert len(dialogs)==n+1
            assert 'Налаштування автоматичного розкладу не зміняться.'in dialogs[-1]and'залишиться вимкненим'not in dialogs[-1]
            results.append({'id':'REG09.confirmation.'+name,'outcome':'PASS','details':{'actualDialog':dialogs[-1],'cancelled':True,'mode':mode}});save('REG09-BROWSER-OUTCOMES.json',results)
        manual_paths=('/api/sync','/api/violation-reports/sync','/api/frameworks/refresh','/api/nazk-registry/refresh')
        assert not any(r['method']=='POST'and any(r['url'].endswith(path)for path in manual_paths)for r in requests)
        with S.db()as con:after=[tuple(r)for r in con.execute('SELECT *FROM scheduler_job_settings ORDER BY job_key')]
        assert before==after
        for trigger,label in [('manual','Ручний запуск'),('scheduled','Плановий запуск'),('startup_catchup','Запуск після відновлення'),('unknown-trigger','Останній запуск')]:
            with S.db()as con:con.execute("UPDATE scheduler_job_state SET last_started_at='2026-12-28T12:00:00Z',last_finished_at='2026-12-28T12:01:00Z',last_status='ok',last_trigger=?,last_owner=''WHERE job_key='violation_reports'",(trigger,))
            page.evaluate('async()=>{showModule("requests");await loadViolationReports()}');text=page.locator('#requestsSyncStatus').inner_text();assert text.startswith(label),text
            if trigger!='manual':assert not text.startswith('Ручний запуск')
            results.append({'id':'REG09.last-trigger.'+trigger,'outcome':'PASS','details':{'last_trigger':trigger,'actualText':text,'mode':mode}});save('REG09-BROWSER-OUTCOMES.json',results)
        save('REG09-NETWORK.json',{'requests':requests,'noManualUpdatePOST':True,'settingsBefore':before,'settingsAfter':after,'SQLUpdatesWereOwnFixtureLastTriggerOnly':True})
        return results
    finally:page.remove_listener('dialog',on_dialog);page.remove_listener('request',on_request)
