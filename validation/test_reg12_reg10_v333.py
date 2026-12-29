"""Permanent addressed REG-12 contracts. Explicit owned fixture injection only."""
import hashlib,json,sqlite3,unittest
from pathlib import Path
S=T=F=None
def configure(server,case,fixture):
    global S,T,F
    S,T,F=server,case,fixture
    assert Path(S.DB_PATH).resolve().is_relative_to(Path(F.TEMP).resolve()), 'Owned fixture required'

class HistoricalReview(unittest.TestCase):
    def setUp(self):
        assert S is not None and T is not None, 'configure with owned fixture before running'
        T.setUp()

    def seed(self,cycle=False,count=1,number=True,date='2026-11-20',code='00123456',ident='1234567890',sheet='ЮО'):
        with S.db()as con:
            for i in range(count):
                sid=str(576824+i);T.fact(con,sid,date,'Іваненко Іван Іванович')
                con.execute('UPDATE nazk_registry SET court_case_number=?WHERE source_id=?',('591/6985/18'if number else'',sid))
        T.seed(code=code,count=0,identity=ident,sheet=sheet);card=T.card(code=code);tid=card['id'];cid=card['nazk_check_id']
        with S.db()as con:
            con.execute("UPDATE operational_tasks SET status='completed',resolution_code='nazk_refuted',resolved_at='2026-12-01T10:00:00Z',resolved_by='own.original'WHERE id=?",(tid,))
            con.execute("UPDATE supplier_nazk_checks SET workflow_status='completed',result='refuted',completed_at='2026-12-01T10:00:00Z',result_at='2026-12-01T10:00:00Z',result_by='own.original'WHERE id=?",(cid,))
            eid=S.nazk_evidence.add_evidence(con,cid,{'source':'supplier','response_date':'2026-11-25','incoming_number':'OWN-2471','reference_url':'https://example.invalid/own-proof','document_reference':'Власний документ','information_result':'neutral'},'own.original',post_close=False,source_task_id=tid)
            if not cycle:con.execute('DELETE FROM nazk_v33_facts WHERE check_id=?',(cid,))
        return tid,cid,eid

    def payload(self,tid,certificate=False,missing=False):
        item=T.card(tid);document=item['responses'][0];c=document['canonical_edit_context']
        p={'information_source':'certificate'if certificate else'other','information_result':'refutes','source':'other','response_date':'2026-11-25','incoming_number':'OWN-2471','reference_url':'https://example.invalid/own-proof','document_reference':'Власний документ','summary':'Власний висновок','comment':'Документальні дані підтверджують іншу особу','proof_kind':'certificate'if certificate else'person_mismatch','certificate_date':'2026-11-25'if certificate else'','record_ids':[str(r['source_id'])for r in item['nazk_records']]if not certificate or missing else[],'record_fingerprints':{str(r['source_id']):r.get('fact_fingerprint')for r in item['nazk_records']},'approve_missing_date':missing,'supporting_documents':[],'document_verified':True,'identity_verified':True,'expected_version':item['version'],'expected_manager_id':c['manager_id'],'expected_tax_id':c['person_tax_id'],'expected_manager_tax_id':c['manager_tax_id'],'canonical_root_key':document['canonical_root_key'],'canonical_version':document['canonical_version']}
        return item,p,'/api/operational-tasks/'+tid+'/responses/'+document['canonical_root_key'].replace(':','')

    def stored(self,cid):
        with S.db()as con:
            return {'check':dict(con.execute('SELECT *FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone()),'documents':[dict(r)for r in con.execute('SELECT *FROM supplier_nazk_check_documents WHERE check_id=?ORDER BY id',(cid,))],'evidence':[dict(r)for r in con.execute('SELECT *FROM supplier_nazk_check_evidence WHERE check_id=?ORDER BY id',(cid,))],'sources':[tuple(r)for r in con.execute('SELECT *FROM nazk_registry_evidence_sources ORDER BY source_id')]}

    def save(self,tid,certificate=False,missing=False):
        item,p,url=self.payload(tid,certificate,missing)
        code,preview=T.http(url+'/preview',p);self.assertEqual(code,200,preview)
        p.update(impact_confirmed=True,impact_token=preview['impact_token'],protected_reason='Власний контроль захищеного уточнення')
        code,saved=T.http(url,p,'PATCH');self.assertEqual(code,200,saved)
        return saved

    def test_R1201_historical_projection_and_full_http_save(self):
        for cycle,count,number in [(False,1,True),(False,2,False),(True,2,True)]:
            with self.subTest(cycle=cycle,count=count,number=number):
                T.setUp();tid,cid,eid=self.seed(cycle,count,number);before=self.stored(cid)
                item,p,url=self.payload(tid);self.assertEqual(len(item['nazk_records']),count)
                for r in item['nazk_records']:self.assertEqual(r['fact_fingerprint'],S.nazk_v33.fingerprint(r))
                if not cycle:self.assertTrue(all('_fact_version'not in r for r in item['nazk_records']))
                context=T.http('/api/operational-tasks/'+tid+'/historical-proof')[1]
                self.assertEqual(p['record_fingerprints'],{r['source_id']:r['fact_fingerprint']for r in context['records']})
                saved=self.save(tid);after=self.stored(cid);self.assertEqual(saved['status'],'completed');self.assertEqual(before['check'],after['check']);self.assertEqual(before['documents'],after['documents']);self.assertEqual(before['evidence'][0],after['evidence'][0]);self.assertEqual(before['sources'],after['sources'])

    def test_R1202_certificate_date_and_missing_date(self):
        for cycle,missing in [(False,False),(False,True),(True,True)]:
            with self.subTest(cycle=cycle,missing=missing):
                T.setUp();tid,cid,eid=self.seed(cycle,date=''if missing else'2026-11-20');saved=self.save(tid,True,missing);self.assertEqual(saved['save_result']['covered'],1)

    def test_R1203_missing_wrong_fingerprint_and_stale_version_fail_closed(self):
        tid,cid,eid=self.seed();_,p,url=self.payload(tid);before=self.stored(cid)
        for change,expected in [({'record_fingerprints':{}},'NAZK_RECORD_CONTEXT_INCOMPLETE'),({'record_fingerprints':{i:'0'*64 for i in p['record_ids']}},'NAZK_RECORD_FINGERPRINT_STALE')]:
            code,error=T.http(url+'/preview',{**p,**change});self.assertEqual(code,400,error);self.assertEqual(error['code'],expected);self.assertEqual(self.stored(cid),before)
        code,error=T.http(url+'/preview',{**p,'expected_version':-1});self.assertEqual(code,400,error);self.assertEqual(self.stored(cid),before)

    def test_R1204_impact_token_and_identity_guards(self):
        tid,cid,eid=self.seed();_,p,url=self.payload(tid);before=self.stored(cid)
        for changed in ({'expected_manager_id':-1},{'expected_tax_id':'9876543210'},{'identity_verified':False},{'document_verified':False}):
            self.assertEqual(T.http(url+'/preview',{**p,**changed})[0],400);self.assertEqual(self.stored(cid),before)
        code,preview=T.http(url+'/preview',p);self.assertEqual(code,200)
        bad={**p,'impact_confirmed':True,'impact_token':'0'*64,'protected_reason':'Власний negative control'}
        self.assertEqual(T.http(url,bad,'PATCH')[0],400);self.assertEqual(self.stored(cid),before)
        self.assertEqual(T.http(url,{**bad,'impact_token':preview['impact_token'],'impact_confirmed':False},'PATCH')[0],400);self.assertEqual(self.stored(cid),before)

    def test_R1205_actual_changed_requisites_reject_old_hash(self):
        tid,cid,eid=self.seed(True);_,p,url=self.payload(tid)
        with S.db()as con:
            data=json.loads(con.execute('SELECT payload_json FROM nazk_v33_facts WHERE check_id=?',(cid,)).fetchone()[0]);data['court_case_number']='OWN changed case'
            con.execute('UPDATE nazk_v33_facts SET payload_json=?,fingerprint=?WHERE check_id=?',(S.nazk_v33.packed(data),S.nazk_v33.fingerprint(data),cid))
        code,error=T.http(url+'/preview',p);self.assertEqual(code,400);self.assertEqual(error['code'],'NAZK_RECORD_FINGERPRINT_STALE')
        self.save(tid)

    def test_R1206_repeated_clarification_preserves_canonical_history(self):
        tid,cid,eid=self.seed();first=self.save(tid);second=self.save(tid)
        self.assertEqual(first['responses'][0]['canonical_root_key'],second['responses'][0]['canonical_root_key'])
        self.assertEqual(second['responses'][0]['canonical_version_count'],first['responses'][0]['canonical_version_count']+1)

    def test_R1207_related_same_and_other_supplier_not_covered_by_different_hash(self):
        for cycle in (True,False):
            with self.subTest(cycle=cycle):
                T.setUp();tid,cid,eid=self.seed(cycle)
                with S.db()as con:S.nazk_v33.reconcile(con,'00123456','own repeat')
                same=next(x['id']for x in T.tasks()if x['status']not in('completed','cancelled'))
                T.seed(code='00987654',count=0,identity='1234567890');other=T.card(code='00987654')['id']
                with S.db()as con:con.execute("UPDATE operational_tasks SET created_at='2026-12-21T10:00:00Z'WHERE id IN(?,?)",(same,other))
                saved=self.save(tid)
                with S.db()as con:states=[con.execute('SELECT status FROM operational_tasks WHERE id=?',(i,)).fetchone()[0]for i in(same,other)]
                self.assertEqual(states,['cancelled','cancelled']if cycle else['in_progress','in_progress'])
                self.assertEqual(saved['status'],'completed')

    def test_R1208_missing_history_not_fabricated_and_schema_unchanged(self):
        tid,cid,eid=self.seed()
        with S.db()as con:before=[tuple(r)for r in con.execute('SELECT type,name,sql FROM sqlite_master ORDER BY type,name')]
        self.save(tid)
        with S.db()as con:after=[tuple(r)for r in con.execute('SELECT type,name,sql FROM sqlite_master ORDER BY type,name')]
        self.assertEqual(before,after)
        record={'source_id':'missing','registry_source':'missing_evidence'}
        with self.assertRaises(S.nazk_v33.RecordContextError)as caught:S.nazk_v33.require_record_fingerprints({'missing':record},['missing'],{'missing':S.nazk_v33.fingerprint(record)})
        self.assertEqual(caught.exception.code,'NAZK_HISTORICAL_RECORD_UNAVAILABLE')

    def test_R1209_protected_acl_preserved(self):
        tid,cid,eid=self.seed();_,p,url=self.payload(tid)
        for role in ('officer','viewer'):
            T.cookie='';self.assertEqual(T.http('/api/login',{'username':'v330.'+role,'password':'LocalV330FixtureOnly!'})[0],200)
            self.assertEqual(T.http(url+'/preview',p)[0],403)
            self.assertEqual(T.http('/api/operational-tasks/'+tid+'/historical-proof')[0],403)

    def test_R1210_fop_current_identifier_and_confirmed_historical_identity(self):
        for fop in (False,True):
            with self.subTest(fop=fop):
                T.setUp();code='3410817614'if fop else'00123456';ident='3410817614'if fop else'1234567890'
                T.seed(code=code,count=1,identity=ident,sheet='ФОП'if fop else'ЮО');item=T.card(code=code);tid=item['id'];cid=item['nazk_check_id']
                with S.db()as con:
                    con.execute("UPDATE operational_tasks SET status='completed',resolution_code='nazk_refuted',resolved_at='2026-12-01T10:00:00Z'WHERE id=?",(tid,))
                    con.execute("UPDATE supplier_nazk_checks SET workflow_status='completed',result='refuted',completed_at='2026-12-01T10:00:00Z',person_tax_id=''WHERE id=?",(cid,))
                    if fop:
                        con.execute("UPDATE supplier_edr_profiles SET manager_name='Іваненко Іван Іванович',source_sheet='ФОП'WHERE supplier_code=?",(code,))
                        con.execute("UPDATE supplier_managers SET manager_tax_id='',manager_tax_id_verified_at='',manager_tax_id_verified_by=''WHERE supplier_code=?",(code,))
                    eid=S.nazk_evidence.add_evidence(con,cid,{'source':'supplier','response_date':'2026-11-25','incoming_number':'OWN-history','reference_url':'https://example.invalid/identity','document_reference':'Власний документ','information_result':'neutral'},'own.original',post_close=False,source_task_id=tid)
                    if fop:self.assertEqual(S.nazk_v33.trusted_person_tax(con,S.nazk_v33.manager(con,code)),ident)
                card=T.card(tid);self.assertEqual(card['responses'][0]['canonical_edit_context']['person_tax_id'],'')
                # A trusted current identifier alone does not invent historical identity.
                _,p,url=self.payload(tid);self.assertEqual(T.http(url+'/preview',p)[0],400)
                p.update(historical_tax_id=ident,same_person_confirmed=True,identity_source_kind='existing',identity_evidence_id=eid)
                status,preview=T.http(url+'/preview',p);self.assertEqual(status,200,preview)
                p.update(impact_confirmed=True,impact_token=preview['impact_token'],protected_reason='Власне первинне документальне підтвердження історичної особи')
                status,saved=T.http(url,p,'PATCH');self.assertEqual(status,200,saved)
                self.assertEqual(T.card(tid)['responses'][0]['canonical_edit_context']['person_tax_id'],ident)
