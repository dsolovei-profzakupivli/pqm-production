"""Full real server namespace, real initialized schema and original hook outcomes."""
import os,json,unittest
from unittest.mock import patch
import v330_fixture as f
import supplier_evidence_shadow_hooks_v3 as hooks
S=f.server
CODE='2077003493';CHECK='2026-10-05T10:00:00+03:00';NOW='2026-10-06T12:00:00+03:00';OFFICER='Тестова УО SANDBOX'
class Ingestion(unittest.TestCase):
    def test_full_namespace_ingestion_hooks(self):
        framework={'id':'v330','prettyID':'fixture','status':'active','agreementID':'a','procuringEntity':{'identifier':{'id':S.ORGANIZER_EDRPOU}}}
        with S.db() as con:
            for name in ('20261005_supplier_evidence_v3.sql','20261006_supplier_evidence_recording_v3.sql'):
                con.executescript((f.ROOT/'migrations'/name).read_text(encoding='utf-8'))
            con.execute("INSERT OR REPLACE INTO framework_service_directory(pretty_id,framework_id,responsible_officer,source,synced_at)VALUES('fixture','v330',?,'PQM',?)",(OFFICER,NOW))
        submissions=[dict(id='real-admit',datePublished=CHECK,qualificationID='qa',tenderers=[dict(name='Supplier',identifier=dict(id=CODE))])]
        qualifications=[dict(id='qa',submissionID='real-admit',status='active',dateModified=NOW)]
        with patch.dict(os.environ,{hooks.FLAG:'1','PQM_SANDBOX':'1','RENDER_SERVICE_ID':hooks.SANDBOX_ID}),patch.object(S,'scoped_pages',lambda _,kind,cursor=None:iter([submissions if kind=='submissions' else qualifications])),patch.object(S,'paginated_pages',lambda *args:iter([])),patch.object(S,'enqueue_contract_experience_search',lambda *args:None):
            result=S.sync_one_framework('v330',framework)
            self.assertEqual(result['qualifications'],1)
            with S.db() as con:
                events=con.execute('SELECT source_event_at,actor_display FROM supplier_evidence_events_v3').fetchall()
                self.assertEqual(events[0][0],CHECK);self.assertEqual(events[0][1],OFFICER)
            submissions[:]=[dict(submissions[0],id='real-reject',qualificationID='qr')]
            qualifications[:]=[dict(id='qr',submissionID='real-reject',status='unsuccessful',dateModified=NOW)]
            S.sync_one_framework('v330',framework)
            with S.db() as con:
                self.assertEqual(con.execute('SELECT COUNT(*) FROM supplier_evidence_events_v3').fetchone()[0],1)
                self.assertTrue(con.execute("SELECT 1 FROM supplier_evidence_observations_v3 WHERE source_object='rejection'").fetchone())
