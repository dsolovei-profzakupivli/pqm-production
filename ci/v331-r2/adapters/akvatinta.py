"""Isolated 45571023 identity/coverage/repeat fixtures; no live identity inference."""
from pathlib import Path
import hashlib,json,os,socket,sys,tempfile,unittest
sys.dont_write_bytecode=True
R=Path(os.environ['PQM_V330_R2_RUN_HOME']);C=Path('/candidate');mode=sys.argv[1]
assert mode in ('sandbox','production')
out=R/'evidence'/('akvatinta-'+mode+'-a1');out.mkdir(exist_ok=False);(out/'tmp').mkdir()
for k in list(os.environ):
    if k.startswith(('PQM_','RENDER','GOOGLE_')) or k=='NODE_OPTIONS':os.environ.pop(k,None)
os.environ.update(PQM_R2_TEST_MODE=mode,PQM_V330_JOB_HOME=str(out),PQM_LOG_DIR=str(out/'logs'),PYTHONDONTWRITEBYTECODE='1')
tempfile.tempdir=str(out/'tmp');native=socket.socket.connect
def local(sock,address):
    if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):raise RuntimeError('OWN_FIXTURE_EGRESS_DENIED')
    return native(sock,address)
socket.socket.connect=local;sys.path[:0]=[str(C),str(C/'validation')]
import test_v332_current as prior
from validation.v330_gate_core import run
S=prior.S;v=prior.v;CODE='45571023';observations=[]
class Addressed(prior.Current):
    def own_history(self,verified=True,partial=False):
        self.seed(code=CODE,count=0,identity='1234567890')
        person='Ковальчук Олександр Анатолійович'
        with S.db() as con:
            con.execute('UPDATE supplier_managers SET manager_name=?,normalized_name=? WHERE supplier_code=?',(person,S.normalize_manager_name(person),CODE))
            con.execute('UPDATE application_fields SET manager_name=? WHERE submission_id=?',(person,'v330-'+CODE))
            con.execute('UPDATE supplier_edr_profiles SET manager_name=? WHERE supplier_code=?',(person,CODE))
            self.fact(con,'556943','2026-03-12',person=person)
            if partial:self.fact(con,'556944','2026-12-22',person=person)
            v.reconcile(con,CODE)
        original=self.tasks(CODE);self.assertEqual(len(original),1);tid=original[0]['id'];cid=json.loads(original[0]['source_context'])['nazk_check_id']
        with S.db() as con:
            oldManager=dict(con.execute('SELECT * FROM supplier_managers WHERE supplier_code=? AND is_current=1',(CODE,)).fetchone())
            con.execute("UPDATE operational_tasks SET status='completed',resolution_code='nazk_refuted',resolved_at='2026-09-11',resolved_by='legacy.officer' WHERE id=?",(tid,))
            con.execute("UPDATE supplier_nazk_checks SET workflow_status='completed',result='refuted',completed_at='2026-09-11',result_at='2026-09-11',result_by='legacy.officer',person_tax_id='1234567890' WHERE id=?",(cid,))
            eid=S.nazk_evidence.add_evidence(con,cid,{'source':'supplier','response_date':'2026-08-25','incoming_number':'OWN-2471107','reference_url':'https://example.invalid/owned-certificate','information_result':'neutral'},'legacy.officer',post_close=False,source_task_id=tid)
            con.execute('UPDATE supplier_managers SET is_current=0 WHERE id=?',(oldManager['id'],))
            new={**oldManager,'id':oldManager['id']+1000,'is_current':1}
            if not verified:new.update(manager_tax_id='',manager_tax_id_verified_at='',manager_tax_id_verified_by='')
            columns=list(new);con.execute('INSERT INTO supplier_managers('+','.join(columns)+')VALUES('+','.join('?' for _ in columns)+')',[new[n] for n in columns])
            v.reconcile(con,CODE)
            v.mark_reader_manager_change(con,CODE)
        active=[x for x in self.tasks(CODE) if x['status'] not in ('completed','cancelled')];self.assertEqual(len(active),1)
        return tid,cid,eid,active[0]['id'],oldManager['id'],new['id']
    def check_case(self,verified=True,partial=False):
        tid,cid,eid,target,oldId,newId=self.own_history(verified,partial)
        self.assertNotEqual(oldId,newId)
        with S.db() as con:
            beforeCheck=tuple(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone())
            beforeNotice=[tuple(x) for x in con.execute('SELECT * FROM nazk_refresh_required_v33')]
            beforeSync=[tuple(x) for x in con.execute('SELECT * FROM reference_sync_state')]
        status,data=self.http('/api/operational-tasks/'+tid+'/historical-proof',self.historical_payload(tid,eid));self.assertEqual(status,200,data)
        current=self.card(target);cancelled=verified and not partial
        self.assertEqual(current['status']=='cancelled',cancelled)
        if cancelled:
            self.assertEqual(current['resolution_code'],'covered_by_historical_evidence');self.assertIsNone(current['assigned_officer_id'])
            self.assertIsNone(current['nazk_current_state'].get('result'))
        if partial:
            coverage=current['nazk_record_coverage'];self.assertEqual(len(coverage),2);self.assertEqual(sum(bool(x) for x in coverage.values()),1)
        beforeTasks=self.tasks(CODE)
        with S.db() as con:
            self.assertEqual(beforeCheck,tuple(con.execute('SELECT * FROM supplier_nazk_checks WHERE id=?',(cid,)).fetchone()))
            self.assertEqual(beforeNotice,[tuple(x) for x in con.execute('SELECT * FROM nazk_refresh_required_v33')]);self.assertEqual(beforeSync,[tuple(x) for x in con.execute('SELECT * FROM reference_sync_state')])
            for _ in range(3):v.reconcile(con,CODE)
        afterTasks=self.tasks(CODE)
        self.assertEqual({x['id'] for x in afterTasks},{x['id'] for x in beforeTasks})
        if cancelled:self.assertFalse(any(x['status'] not in ('completed','cancelled') for x in afterTasks))
        observations.append({'case':self.id(),'supplier':CODE,'source':'556943','oldManagerId':oldId,'newManagerId':newId,'syntheticIdentityVerified':verified,'partial':partial,'HTTP':status,'targetStatus':current['status'],'sameTaskIdsAfterThreeReconciliations':True,'originalOfficerDecisionUnchanged':True,'noticeAndLastSuccessUnchanged':True,'liveIdentityEqualityClaimed':False})
    def test_verified_same_person_different_internal_id_no_recreation(self):self.check_case()
    def test_partial_one_of_two_keeps_active(self):self.check_case(partial=True)
    def test_unverified_name_and_new_id_are_not_identity_proof(self):self.check_case(verified=False)
names=[n for n in Addressed.__dict__ if n.startswith('test_')]
result=run(unittest.TestSuite(Addressed(n) for n in names),[__name__+'.Addressed.'+n for n in names],str(out/'results.json'))
(out/'observations.json').write_text(json.dumps(observations,ensure_ascii=False,indent=2),encoding='utf8')
(out/'process.json').write_text(json.dumps({'status':'PASS' if result.wasSuccessful() and not result.skipped else 'FAIL','sourceBinding':{p.relative_to(C).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in C.rglob('*') if p.is_file()},'mode':mode,'cases':len(names),'syntheticOnly':True},indent=2),encoding='utf8')
if prior.f.TEMP.exists():prior.f.cleanup()
raise SystemExit(0 if result.wasSuccessful() and not result.skipped else 1)
