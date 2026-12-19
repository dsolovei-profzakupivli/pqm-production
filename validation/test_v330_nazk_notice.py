"""Real Reader HTTP + existing full NAZK refresh; only upstream fetch is mocked."""
import json,threading,time,unittest
from unittest.mock import patch
import test_v330_successor as base
import v330_fixture as f
import nazk_v33 as v
import reference_directories as refs
S=f.server;CODE=base.CODE;OLD=base.OLD;NEW=base.NEW;THIRD='Коваленко Олена Іванівна'

class Notice(unittest.TestCase):
    setUpClass=classmethod(base.Successor.setUpClass.__func__)
    tearDownClass=classmethod(base.Successor.tearDownClass.__func__)
    setUp=base.Successor.setUp
    http=base.Successor.http;seed=base.Successor.seed;tasks=base.Successor.tasks;fact=base.Successor.fact;card=base.Successor.card

    def setUp(self):
        base.Successor.setUp(self)
        f.install_transport();f.GOOGLE_ROWS.update({'ЮО':[],'ФОП':[]});f.GOOGLE_CALLS.clear()

    def wait_reader(self,phases):
        for _ in range(1000):
            status,data=self.http('/api/supplier-edr-sync-status?sheet=%D0%AE%D0%9E&details=0')
            self.assertEqual(status,200,data)
            if data['phase'] in phases:return data
            time.sleep(.01)
        self.fail('Reader fixture timeout')

    def apply_rows(self,*rows):
        f.GOOGLE_ROWS['ЮО']=list(rows)
        status,data=self.http('/api/supplier-edr-sync/preview',{'sheet':'ЮО'});self.assertEqual(status,202,data)
        ready=self.wait_reader({'ready','failed'});self.assertEqual(ready['phase'],'ready',ready)
        status,data=self.http('/api/supplier-edr-sync',{'sheet':'ЮО','cycle_id':ready['cycle_id'],'preview_revision':ready['revision'],'confirmed':True})
        self.assertEqual(status,202,data)
        return self.wait_reader({'completed','failed'})

    def notice(self):
        status,data=self.http('/api/nazk-refresh-required');self.assertEqual(status,200,data);return data

    def registry_payload(self):
        records=[]
        for i,person in enumerate((OLD,NEW,THIRD)):
            parts=person.split()
            records.append({'id':str(i),'indLastNameOnOffenseMoment':parts[0],
                'indFirstNameOnOffenseMoment':parts[1],'indPatronymicOnOffenseMoment':parts[2],
                'sentenceDate':'2025-01-01','punishmentStart':'2025-01-02','courtCaseNumber':'fixture-'+str(i)})
        return json.dumps(records,ensure_ascii=False).encode()

    def wait_job(self):
        for _ in range(1000):
            with S.db() as con:
                row=con.execute("SELECT last_status,last_error FROM scheduler_job_state WHERE job_key='nazk_registry'").fetchone()
                lease=con.execute("SELECT 1 FROM scheduler_job_leases WHERE job_key='nazk_registry'").fetchone()
            with refs.NAZK_ACTIVE_LOCK:active=bool(refs.NAZK_ACTIVE)
            if row and row[0]!='running' and not lease and not active:return dict(status=row[0],error=row[1])
            time.sleep(.01)
        self.fail('Existing NAZK job fixture did not finish')

    def refresh(self,fetch=None):
        with patch.object(S.sandbox_runtime,'fetch_nazk_bytes',fetch or (lambda *args:self.registry_payload())):
            self.assertTrue(S.start_nazk_registry_refresh(manual_authorized=True,actor='v330.admin'))
            return self.wait_job()

    def test_apply_without_manager_change_has_no_notice(self):
        self.seed();before=self.tasks()
        data=self.apply_rows(f.cells(M='Only mirror changed'))
        self.assertEqual(data['result']['manager_updates'],0);self.assertFalse(self.notice()['required'])
        self.assertEqual(self.tasks(),before)

    def test_apply_stores_manager_and_notice_without_any_task_change(self):
        self.seed();before=self.tasks()
        data=self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        self.assertEqual(data['result']['manager_updates'],1);self.assertEqual(self.tasks(),before)
        self.assertEqual(self.notice()['suppliers'],1)
        with S.db() as con:self.assertEqual(v.manager(con,CODE)['manager_name'],NEW)
        self.cookie='';self.http('/api/login',{'username':'v330.admin','password':'LocalV330FixtureOnly!'})
        self.assertTrue(self.notice()['required'])

    def test_partial_apply_counts_only_committed_managers(self):
        self.seed();self.seed(code='00123457',count=0);self.seed(code='00123458',count=0)
        mark=v.mark_reader_manager_change
        def fault(con,code):
            mark(con,code)
            if code=='00123457':raise RuntimeError('intentional supplier rollback after marker')
        with patch.object(v,'mark_reader_manager_change',fault):
            data=self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'),
                f.cells('00123457',D=NEW,I='2026-12-16T12:00:00+02:00'),
                f.cells('00123458',D=NEW,I='2026-12-16T12:00:00+02:00',L=''))
        self.assertEqual(data['result']['manager_updates'],1);self.assertEqual(data['result']['errors'],1)
        self.assertEqual(data['result']['conflicts'],1);self.assertEqual(self.notice()['suppliers'],1)

    def test_failed_fetch_preserves_notice_and_old_tasks(self):
        self.seed();before=self.tasks();self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        def fail(*args):raise RuntimeError('intentional upstream NAZK failure')
        result=self.refresh(fail)
        self.assertEqual(result['status'],'error');self.assertTrue(self.notice()['required']);self.assertEqual(self.tasks(),before)

    def test_successful_full_refresh_reconciles_then_acknowledges(self):
        self.seed();self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        result=self.refresh();self.assertEqual(result['status'],'ok',result)
        self.assertFalse(self.notice()['required'])
        tasks=self.tasks();self.assertTrue(any(t['resolution_code']=='manager_changed' for t in tasks))
        self.assertEqual(sum(t['status'] not in ('completed','cancelled') for t in tasks),1)

    def test_change_after_refresh_started_is_not_acknowledged_prematurely(self):
        self.seed();self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        started=threading.Event();release=threading.Event()
        def fetch(*args):
            started.set()
            if not release.wait(10):raise RuntimeError('fixture release missing')
            return self.registry_payload()
        with patch.object(S.sandbox_runtime,'fetch_nazk_bytes',fetch):
            self.assertTrue(S.start_nazk_registry_refresh(manual_authorized=True,actor='v330.admin'))
            self.assertTrue(started.wait(3))
            try:self.apply_rows(f.cells(D=THIRD,I='2026-12-17T12:00:00+02:00'))
            finally:release.set()
            self.assertEqual(self.wait_job()['status'],'ok')
        self.assertTrue(self.notice()['required']);self.assertEqual(self.notice()['suppliers'],1)
        self.assertEqual(self.refresh()['status'],'ok');self.assertFalse(self.notice()['required'])

    def test_repeated_and_sequential_changes_keep_distinct_pending_suppliers(self):
        self.seed();self.seed(code='00123457',count=0)
        self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        self.apply_rows(f.cells(D=THIRD,I='2026-12-17T12:00:00+02:00'))
        self.assertEqual(self.notice()['suppliers'],1)
        self.apply_rows(f.cells('00123457',D=NEW,I='2026-12-16T12:00:00+02:00'))
        self.assertEqual(self.notice()['suppliers'],2)

    def test_interrupted_reconciliation_preserves_notice(self):
        self.seed();self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        original=v.registry_rebuild
        with patch.object(v,'registry_rebuild',side_effect=RuntimeError('intentional interrupted reconciliation')):
            with self.assertLogs('pqm.server',level='ERROR'):
                result=self.refresh()
        self.assertEqual(result['status'],'error');self.assertTrue(self.notice()['required'])
        self.assertEqual(self.refresh()['status'],'ok');self.assertFalse(self.notice()['required'])

    def test_incomplete_portions_never_acknowledge_and_retry_has_no_duplicates(self):
        for i in range(60):self.seed(code=f'{20000000+i:08}',count=int(i==0))
        self.apply_rows(*[f.cells(f'{20000000+i:08}',D=NEW,I='2026-12-16T12:00:00+02:00') for i in range(60)])
        original=v.reconcile;calls=[0]
        def fault(*args,**kwargs):
            calls[0]+=1
            if calls[0]==51:raise RuntimeError('intentional failure after one committed NAZK portion')
            return original(*args,**kwargs)
        with patch.object(v,'reconcile',fault),self.assertLogs('pqm.server',level='ERROR'):
            result=self.refresh()
        self.assertEqual(result['status'],'error');self.assertEqual(self.notice()['suppliers'],60)
        with S.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM operational_tasks WHERE resolution_code='manager_changed'").fetchone()[0],50)
        self.assertEqual(self.refresh()['status'],'ok');self.assertFalse(self.notice()['required'])
        with S.db() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM operational_tasks WHERE task_type='nazk_check' AND status NOT IN ('completed','cancelled')").fetchone()[0],60)

    def test_failed_job_completion_cannot_commit_notice_ack(self):
        self.seed();self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        finish=S.scheduler_runtime.finish
        def fault(*args,**kwargs):
            if kwargs.get('status')=='ok':raise RuntimeError('intentional finish failure before atomic acknowledgement')
            return finish(*args,**kwargs)
        with patch.object(S.scheduler_runtime,'finish',fault),self.assertLogs('pqm.server',level='ERROR'):
            result=self.refresh()
        self.assertEqual(result['status'],'error');self.assertTrue(self.notice()['required'])
        self.assertEqual(self.refresh()['status'],'ok');self.assertFalse(self.notice()['required'])

    def test_ack_failure_rolls_back_job_success_and_ack_together(self):
        self.seed();self.apply_rows(f.cells(D=NEW,I='2026-12-16T12:00:00+02:00'))
        original=v.acknowledge_notice
        def fault(con,snapshot):
            original(con,snapshot)
            self.assertFalse(v.notice(con)['required'])
            raise RuntimeError('intentional failure after ack UPDATE before job COMMIT')
        with patch.object(v,'acknowledge_notice',fault),self.assertLogs('pqm.server',level='ERROR'):
            result=self.refresh()
        self.assertEqual(result['status'],'error');self.assertTrue(self.notice()['required'])
        self.assertEqual(self.refresh()['status'],'ok');self.assertFalse(self.notice()['required'])

    def test_outdated_or_repeated_ack_cannot_erase_new_generation(self):
        self.seed()
        with S.db() as con:
            v.mark_reader_manager_change(con,CODE);snapshot=v.notice_snapshot(con)
            v.acknowledge_notice(con,snapshot);v.mark_reader_manager_change(con,CODE)
            v.acknowledge_notice(con,snapshot)
            self.assertTrue(v.notice(con)['required']);self.assertEqual(v.notice(con)['suppliers'],1)

if __name__=='__main__':unittest.main(verbosity=2)
