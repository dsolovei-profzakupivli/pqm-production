"""Additive UI read model: synthetic sources, no live DB or network."""
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

import operational_tasks as tasks


ROOT=Path(__file__).resolve().parent
if not (ROOT/'app.js').exists():
    ROOT=ROOT.parents[1]


def fixture():
    con=sqlite3.connect(':memory:'); con.row_factory=sqlite3.Row
    con.create_function('DIGITS',1,lambda value:''.join(x for x in str(value or '') if x.isdigit()))
    con.executescript('''
      CREATE TABLE amcu_registry(row_key TEXT,decision_no TEXT,decision_date TEXT,court_case_no TEXT);
      CREATE TABLE operational_task_amcu_decisions(task_id TEXT,amcu_decision_id TEXT,extract_url TEXT);
      CREATE TABLE qualifications(id TEXT,submission_id TEXT,framework_id TEXT);
      CREATE TABLE submissions(id TEXT,supplier_code TEXT);
      CREATE TABLE frameworks(id TEXT,status TEXT,raw_json TEXT);
      CREATE TABLE registry_contracts(id TEXT,qualification_id TEXT,supplier_code TEXT,status TEXT,framework_id TEXT);
      CREATE TABLE operational_task_qualifications(task_id TEXT,qualification_id TEXT);
      INSERT INTO frameworks VALUES('f','active','{}');
      INSERT INTO submissions VALUES('s','123');
      INSERT INTO qualifications VALUES('q1','s','f'),('q2','s','f'),('q3','s','f');
      INSERT INTO registry_contracts VALUES('c1','q1','123','active','f'),('c2','q1','123','active','f'),
        ('c3','q2','123','terminated','f'),('c4','q3','123','active','f');
      INSERT INTO operational_task_qualifications VALUES('t','q1'),('t','q1'),('t','q2');
      INSERT INTO amcu_registry VALUES('a','D1','2026-09-01','CASE1'),
        ('b','D2','2026-10-01','CASE2'),('c',NULL,NULL,'CASE3');
      INSERT INTO operational_task_amcu_decisions VALUES('t','a','https://example.test/a'),
        ('t','b','https://example.test/b'),('t','c','');
    ''')
    con.commit(); con.execute('PRAGMA query_only=ON')
    allowed={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_TRANSACTION}
    con.set_authorizer(lambda action,a,b,db,trigger:sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
    return con


def item(kind='amcu_exclusion',**values):
    return {'id':'t','supplier_code':'123','task_type':kind,'source_context':{},**values}


class OperationalUiSummaryTests(unittest.TestCase):
    def setUp(self): self.con=fixture()
    def tearDown(self): self.con.close()

    def test_multiple_decisions_and_no_case_number_fallback(self):
        value=tasks.task_ui_summary(self.con,item())
        self.assertEqual([x['number'] for x in value['basis_items']],['D2','D1',None])
        self.assertEqual(value['latest_basis_date'],'2026-10-01')
        self.assertNotIn('CASE3',json.dumps(value))

    def test_missing_invalid_dates_are_not_fabricated(self):
        for value in ('','invalid','2026-02-30',None):
            self.assertIsNone(tasks._basis_date(value))
        self.assertEqual(tasks._basis_date('2026-10-01T12:00:00+03:00'),'2026-10-01')

    def test_read_model_cannot_write(self):
        before=self.con.total_changes
        tasks.task_ui_summary(self.con,item()); tasks.qualification_ui_summary(self.con,item())
        self.assertEqual(self.con.total_changes,before)
        for sql in ('DELETE FROM qualifications','CREATE TABLE bad(x)','PRAGMA user_version=1'):
            with self.assertRaises(sqlite3.DatabaseError): self.con.execute(sql)

    def test_distinct_counts_and_residual_are_not_completion_guards(self):
        value=tasks.qualification_ui_summary(self.con,item())
        self.assertEqual(value['current']['active'],2)
        self.assertEqual(value['current']['inactive'],1)
        self.assertEqual(value['current']['total'],3)
        self.assertEqual(value['coverage']['linked'],2)
        self.assertEqual(value['residual']['linked_active'],1)
        self.assertEqual(value['residual']['outside_linked_active'],1)
        self.assertFalse(value['residual']['coverage_complete'])

    def test_linkage_is_not_historical_snapshot(self):
        coverage=tasks.qualification_ui_summary(self.con,item())['coverage']
        for key in ('captured_active','historically_excluded','historically_remaining','captured_at'):
            self.assertIsNone(coverage[key])

    def test_creation_snapshot_not_reconstructed_from_current(self):
        value=item('termination_exclusion',source_context={'snapshot_created_at':'2026-09-01',
            'affected_qualifications':[{'qualification_id':'q1'},{'qualification_id':'q2'}]})
        coverage=tasks.qualification_ui_summary(self.con,value)['coverage']
        self.assertEqual(coverage['captured_active'],2)
        self.assertEqual(coverage['current_linked_active'],1)
        self.assertIsNone(coverage['historically_excluded'])
        self.assertEqual(coverage['captured_at'],'2026-09-01')

    def test_unstamped_snapshot_is_unproven(self):
        value=item('termination_exclusion',source_context={'affected_qualifications':[{'qualification_id':'q1'}]})
        self.assertIsNone(tasks.qualification_ui_summary(self.con,value)['coverage']['captured_active'])

    def test_exclusion_count_only_from_explicit_sync_receipt(self):
        value=item(events=[{'event_type':'amcu_exclusion_confirmed_by_sync','created_at':'2026-10-01',
                            'metadata':{'qualification_ids':['q2','q2']}}])
        coverage=tasks.qualification_ui_summary(self.con,value)['coverage']
        self.assertEqual(coverage['historically_excluded'],1)
        self.assertIsNone(coverage['historically_remaining'])
        self.assertEqual(coverage['exclusion_provenance'][0]['at'],'2026-10-01')

    def test_canonical_nazk_results(self):
        for code,label in [('confirmed','підтверджено'),('refuted','спростовано'),('insufficient','Недостатньо')]:
            with self.subTest(code=code):
                result=tasks.task_ui_summary(self.con,item('nazk_check',nazk_current_state={'result':code}))['result_summary']
                self.assertEqual(result['code'],code); self.assertIn(label,result['label'])

    def test_not_current_is_not_old_confirmed_result(self):
        result=tasks.task_ui_summary(self.con,item('nazk_check',resolution_code='nazk_not_current',nazk_current_state={'result':'confirmed'}))['result_summary']
        self.assertEqual(result['code'],'not_current')

    def test_missing_protocol_never_uses_request_number(self):
        value=tasks.task_ui_summary(self.con,item('nazk_check',source_context={'request_number':'REQ99'}))
        self.assertIsNone(value['officer_decision']['number'])
        self.assertEqual(value['officer_decision']['documents'],[])

    def test_termination_record_is_labelled_as_record(self):
        value=tasks.task_ui_summary(self.con,item('termination_exclusion',source_context={'termination':{'record_number':'EDR1','record_date':'2026-10-01'}}))
        self.assertEqual(value['basis_items'][0]['kind'],'edr_record')

    def test_documents_request_vs_protocol(self):
        con=sqlite3.connect(':memory:')
        con.execute('CREATE TABLE generated_documents(id TEXT)')
        docs=[{'document_type':'nazk_supplier_request','status':'generated','filename':'Request'},
              {'document_type':'amcu_exclusion_protocol','status':'generated','filename':'Protocol'},
              {'document_type':'amcu_exclusion_protocol','status':'failed','filename':'Bad'}]
        with patch('task_documents.documents',return_value=docs):
            value=tasks.task_ui_summary(con,item('manual'))
        self.assertEqual([x['filename'] for x in value['supplier_requests']],['Request'])
        self.assertEqual([x['filename'] for x in value['officer_decision']['documents']],['Protocol'])
        con.close()

    def test_nazk_sentence_number_not_court_case(self):
        con=sqlite3.connect(':memory:')
        con.executescript('CREATE TABLE supplier_nazk_check_matches(id);CREATE TABLE nazk_registry(id);')
        with patch('nazk_registry_evidence.registry_records',return_value=[{'source_id':'n',
             'sentence_number':'S1','court_case_number':'CASE','sentence_date':'2026-10-01'}]):
            value=tasks.task_ui_summary(con,item('nazk_check',source_context={'nazk_check_id':1}))
        self.assertEqual(value['basis_items'][0]['number'],'S1');con.close()

    def test_basis_sort_both_directions_missing_last_and_filters_preserved(self):
        con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
        con.executescript('''CREATE TABLE operational_tasks(id TEXT,task_type TEXT,status TEXT,
          assigned_officer_id INTEGER,priority TEXT,created_at TEXT,source_context TEXT,
          supplier_name_snapshot TEXT,supplier_code TEXT);
          CREATE TABLE authorized_officers(id INTEGER,full_name TEXT);
          CREATE TABLE supplier_nazk_checks(id INTEGER,responsible_officer_id INTEGER,
          responsible_officer_name TEXT,workflow_status TEXT,result TEXT,manager_name TEXT,completed_at TEXT,updated_at TEXT);
          INSERT INTO operational_tasks VALUES('a','manual','new',NULL,'high','2026-01-01','{}','',''),
          ('b','manual','new',NULL,'high','2026-01-01','{}','',''),
          ('c','manual','new',NULL,'high','2026-01-01','{}','',''),
          ('d','manual','completed',NULL,'high','2026-01-01','{}','','');''')
        def projected(connection,row):
            return {**dict(row),'latest_basis_date':{'a':'2026-09-01','b':'2026-10-01','c':None}.get(row['id'])}
        with patch.object(tasks,'_task',side_effect=projected):
            for direction,expected in [('asc',['a','b','c']),('desc',['b','a','c'])]:
                result=tasks.list_tasks(con,{'sort':'latest_basis_date','direction':direction,'type':'manual'})
                self.assertEqual([x['id'] for x in result['items']],expected)
                self.assertEqual(result['kpis']['completed'],1)
            with self.assertRaises(ValueError): tasks.list_tasks(con,{'sort':'latest_basis_date','direction':'BAD'})
        con.close()

    def test_warning_requisites_from_attached_decision(self):
        con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
        con.executescript('''CREATE TABLE operational_task_blocking_decisions(task_id TEXT,
        protocol_number TEXT,decision_date TEXT,document_url TEXT,prozorro_url TEXT);
        INSERT INTO operational_task_blocking_decisions VALUES('t','P40','2026-10-01','https://example.test/document','');''')
        result=tasks.task_ui_summary(con,item('warning_block'))
        self.assertEqual(result['officer_decision']['number'],'P40')
        self.assertEqual(result['officer_decision']['reference'],'https://example.test/document')
        con.close()


class OperationalUiJsTests(unittest.TestCase):
    def test_repeat_detail_get_model_has_no_writes(self):
        from test_warning_task_card import fixture as warning_fixture
        con,task_id=warning_fixture();con.commit()
        con.execute('PRAGMA query_only=ON')
        allowed={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION,sqlite3.SQLITE_TRANSACTION}
        con.set_authorizer(lambda action,a,b,db,trigger:sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY)
        before=con.total_changes
        first=tasks.detail(con,task_id);second=tasks.detail(con,task_id)
        self.assertEqual(first,second)
        self.assertIn('basis_items',first);self.assertIn('qualification_summary',first)
        self.assertEqual(con.total_changes,before)
        con.close()

    def test_summary_and_terminal_interactions(self):
        node=shutil.which('node') or 'C:/Users/User/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const src=fs.readFileSync('app.js','utf8');
const names=['operationalSummaryLink','operationalBasisHtml','operationalDecisionHtml','operationalQualificationHtml','operationalResultHtml','operationalTerminalHtml','operationalTaskHumanState'];
const c={esc:x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),displayDateOnly:x=>x||''};vm.createContext(c);
for(const name of names){const line=src.split('\n').find(x=>x.startsWith('function '+name+'('));assert(line,name);vm.runInContext(line,c)}
const value={task_type:'nazk_check',status:'completed',result_summary:{label:'Спростовано'},officer_decision:{number:'P1',date:'2026-10-01',documents:[]},supplier_requests:[{filename:'Request',download_url:'/api/operational-tasks/t/documents/1/download'}]};
assert.equal(c.operationalTaskHumanState(value),'Спростовано');
const terminal=c.operationalTerminalHtml(value);assert(terminal.includes('Спростовано'));assert(terminal.includes('P1'));assert(terminal.includes('не рішення УО'));assert(!terminal.includes('Потребує опрацювання'));assert(!terminal.includes('<button'));assert(!terminal.includes('Підготувати'));
assert(!c.operationalSummaryLink('javascript:alert(1)','Unsafe').includes('<a'));
assert(!c.operationalSummaryLink('//evil.test','Unsafe').includes('<a'));
const basis=c.operationalBasisHtml({basis_items:[{kind:'amcu_decision',number:'D1',date:'2026-10-01'},{kind:'amcu_decision',number:'<script>',date:null}]});assert(basis.includes('<details>'));assert(basis.includes('&lt;script>'));assert(basis.includes('Інші підстави (1)'));
const q=c.operationalQualificationHtml({task_type:'amcu_exclusion',qualification_summary:{coverage:{linked:2,captured_active:null},residual:{linked_active:1,outside_linked_active:4,limitation:'NOT PROVEN'}}});assert(q.includes('Зафіксовано активних: —'));assert(q.includes('NOT PROVEN'));assert(q.includes('Інформаційно'));
assert(src.includes("textarea,summary,details"));
assert(src.includes("confirmed=!terminal&&result==='confirmed'"));
assert(src.includes("operationalTerminalHtml(item)+operationalNazkWorkspace(item)"));
assert(src.includes("hidden=['completed','cancelled'].includes(item.status)"));
console.log('Operational UI interactions PASS');
'''
        result=subprocess.run([node,'-e',script],cwd=ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


class OperationalV2TargetTests(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(':memory:');self.con.row_factory=sqlite3.Row
        self.con.executescript('''
          CREATE TABLE operational_task_qualifications(task_id,qualification_id,registry_contract_id,relation_type);
          CREATE TABLE qualifications(id,submission_id,framework_id,status);
          CREATE TABLE submissions(id,supplier_code,framework_id);
          CREATE TABLE frameworks(id,dk_code,title);
          CREATE TABLE registry_contracts(id,qualification_id,supplier_code,status,milestones_json,framework_id);
          INSERT INTO qualifications VALUES('q','s','f','active');
          INSERT INTO submissions VALUES('s','123','f');
          INSERT INTO frameworks VALUES('f','12300000','Selection');
          INSERT INTO operational_task_qualifications VALUES('t','q','exact','targeted_exclusion');
          INSERT INTO registry_contracts VALUES('exact','q','123','terminated','[]','f'),
            ('latest','q','123','active','[]','f');
        ''')
    def tearDown(self): self.con.close()
    def rows(self,events=None):
        return tasks.amcu_target_ui_rows(self.con,item(events=events or []))
    def test_exact_target_not_latest_contract_and_inactivity_not_proof(self):
        row=self.rows()[0]
        self.assertEqual(row['registry_contract_id'],'exact')
        self.assertEqual(row['registry_status'],'terminated')
        self.assertEqual(row['submission_id'],'s')
        self.assertEqual(row['sync_evidence'],[])

    def test_exact_submission_status_and_framework_limitation(self):
        self.con.execute('ALTER TABLE submissions ADD COLUMN status')
        self.con.execute("UPDATE submissions SET status='pending' WHERE id='s'")
        self.con.execute("INSERT INTO submissions VALUES('unrelated','123','f','active')")
        row=self.rows()[0]
        self.assertEqual(row['submission_status'],'pending')
        self.assertEqual(row['qualification_status'],'active')
        self.assertEqual(row['registry_status'],'terminated')
        self.assertEqual(row['framework_id'],'f')
        self.con.execute("UPDATE submissions SET framework_id='other' WHERE id='s'")
        row=self.rows()[0]
        self.assertFalse(row['source_identity_proven'])
        self.assertIn('FRAMEWORK_IDENTITY_NOT_PROVEN',row['limitations'])
        self.assertIn('DECISION_SPECIFIC_EXCLUSION_NOT_PROVEN',row['limitations'])
    def test_sync_requires_both_exact_identities(self):
        event={'id':9,'event_type':'amcu_exclusion_confirmed_by_sync','created_at':'2026-09-16',
               'metadata':{'qualification_ids':['q'],'registry_contract_ids':['latest']}}
        self.assertFalse(self.rows([event])[0]['sync_evidence'])
        event['metadata']['registry_contract_ids']=['exact']
        self.assertEqual(self.rows([event])[0]['sync_evidence'][0]['event_id'],9)
    def test_document_resource_identity_not_filename_protocol_proof(self):
        payload=[{'id':'m','type':'activation','documents':[{'id':'doc','url':'https://example.test/signed',
                                                         'title':'706.pdf.asice.zip'}]}]
        self.con.execute('UPDATE registry_contracts SET milestones_json=? WHERE id=?',(json.dumps(payload),'exact'))
        doc=self.rows()[0]['registry_documents'][0]
        self.assertEqual(doc['registry_contract_id'],'exact')
        self.assertEqual(doc['document_id'],'doc')
        self.assertEqual(doc['protocol_identity'],'NOT_PROVEN')
        self.assertFalse(doc['exclusion_proof'])
    def test_conflicting_source_and_malformed_documents_fail_closed(self):
        self.con.execute("UPDATE registry_contracts SET qualification_id='other',milestones_json='invalid' WHERE id='exact'")
        row=self.rows()[0]
        self.assertFalse(row['source_identity_proven'])
        self.assertFalse(row['registry_documents'])
        self.assertIn('SOURCE_IDENTITY_NOT_PROVEN',row['limitations'])
    def test_target_model_query_only(self):
        self.con.commit();self.con.execute('PRAGMA query_only=ON')
        allowed={sqlite3.SQLITE_SELECT,sqlite3.SQLITE_READ,sqlite3.SQLITE_FUNCTION}
        self.con.set_authorizer(lambda a,*rest:sqlite3.SQLITE_OK if a in allowed else sqlite3.SQLITE_DENY)
        before=self.con.total_changes
        self.assertEqual(self.rows(),self.rows())
        self.assertEqual(self.con.total_changes,before)

    def test_minimal_source_without_document_metadata_is_explicit_not_proven(self):
        self.con.execute('ALTER TABLE registry_contracts DROP COLUMN milestones_json')
        row=self.rows()[0]
        self.assertEqual(row['registry_documents'],[])
        self.assertIn('REGISTRY_DOCUMENT_METADATA_NOT_AVAILABLE',row['limitations'])

    def test_multiple_contracts_explicit_ambiguity_and_malformed_receipt(self):
        self.con.execute("INSERT INTO operational_task_qualifications VALUES('t','q','latest','targeted_exclusion')")
        event={'event_type':'amcu_exclusion_confirmed_by_sync','created_at':'2026-09-16',
               'metadata':{'qualification_ids':'q','registry_contract_ids':'exact'}}
        rows=self.rows([event])
        self.assertEqual(len(rows),2)
        for row in rows:
            self.assertFalse(row['sync_evidence'])
            self.assertIn('MULTIPLE_LINKED_CONTRACTS_DISPLAYED_SEPARATELY',row['limitations'])


class OperationalV2JsTests(unittest.TestCase):
    def test_filter_loading_error_empty_rows_and_stale_response(self):
        node=shutil.which('node') or 'C:/Users/User/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert'),src=fs.readFileSync('app.js','utf8');
const elements={};for(const id of ['#operationalTasksBody','#operationalActionHeader','#operationalTaskStatus','#operationalTasksCount'])elements[id]={innerHTML:'',value:'active',hidden:false};
const pending=[];const c={API:'/api',$:s=>elements[s],$$:()=>[],request:()=>new Promise((resolve,reject)=>pending.push({resolve,reject})),URLSearchParams,operationalTaskParams:()=>({}),renderOperationalTaskTypes:()=>{},renderOperationalOfficerFilter:()=>{},esc:x=>String(x),operationalTaskEmptyMessage:()=> 'Порожньо',operationalTaskTypeMarker:()=>'',operationalTriggerHtml:()=>'',operationalListAction:()=>'',operationalTaskStatusLabel:()=>'',displayDate:()=>'',operationalBasisHtml:()=>'',operationalResultHtml:()=>'',operationalDecisionHtml:()=>''};vm.createContext(c);
vm.runInContext(src.split('\n').find(x=>x.startsWith('function operationalActionColumnVisible(')),c);
vm.runInContext(src.split('\n').find(x=>x.startsWith('const titleCaseWord=')),c);
vm.runInContext(src.split('\n').find(x=>x.startsWith('const formatOfficerName=')),c);
vm.runInContext(src.slice(src.indexOf('let operationalListGeneration='),src.indexOf("$('#operationalTasksNav').onclick=")),c);
(async()=>{
 for(const status of ['completed','active','historical','']){
  elements['#operationalTaskStatus'].value=status;const promise=c.loadOperationalTasks();
  assert.equal(elements['#operationalActionHeader'].hidden,status==='completed');assert(elements['#operationalTasksBody'].innerHTML.includes(`colspan="${status==='completed'?9:10}"`));
  const row={id:'one',status:'completed',assigned_officer_name:'СВІТЛАНА НАМЯСЕНКО'};
  pending.shift().resolve({items:[row]});await promise;
  assert(elements['#operationalTasksBody'].innerHTML.includes('Світлана НАМЯСЕНКО'));assert.equal(row.assigned_officer_name,'СВІТЛАНА НАМЯСЕНКО');
  assert.equal(elements['#operationalTasksBody'].innerHTML.includes('<td hidden>'),status==='completed');
  const empty=c.loadOperationalTasks();pending.shift().resolve({items:[]});await empty;assert(elements['#operationalTasksBody'].innerHTML.includes(`colspan="${status==='completed'?9:10}"`));
  const failed=c.loadOperationalTasks();pending.shift().reject(Error('test'));await failed;assert(elements['#operationalTasksBody'].innerHTML.includes(`colspan="${status==='completed'?9:10}"`));
 }
 elements['#operationalTaskStatus'].value='completed';const old=c.loadOperationalTasks();elements['#operationalTaskStatus'].value='active';const fresh=c.loadOperationalTasks();
 pending[1].resolve({items:[]});await fresh;pending[0].resolve({items:[{id:'stale'}]});await old;
 assert(!elements['#operationalTasksBody'].innerHTML.includes('stale'));assert(!elements['#operationalActionHeader'].hidden);
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run([node,'-e',script],cwd=ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_v2_identity_formatting_visibility_and_safe_documents(self):
        node=shutil.which('node') or 'C:/Users/User/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe'
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert'),src=fs.readFileSync('app.js','utf8');
const c={esc:v=>String(v).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),displayDateOnly:x=>x||'',displayDate:x=>x||'',operationalListTrigger:()=> 'Виявлено запис у Реєстрі НАЗК',operationalListAction:x=>x.status==='completed'?'':'Перевірити'};vm.createContext(c);
for(const name of ['operationalCapturedPerson','operationalPersonHtml','operationalTriggerHtml','operationalResultHtml','operationalActionColumnVisible','operationalSummaryLink','operationalBasisHtml','operationalDecisionHtml','operationalTerminalHtml','operationalSubmissionStatus','operationalTargetDocumentIcon','operationalFrameworkName','operationalAmcuTargetsHtml'])vm.runInContext(src.split('\n').find(x=>x.startsWith('function '+name+'(')),c);
const item={task_type:'nazk_check',status:'completed',source_context:{person_name:'CAPTURED <PERSON>'},current_manager:{manager_name:'CHANGED'},result_summary:{label:null}};
assert(c.operationalTriggerHtml(item).includes('CAPTURED &lt;PERSON>'));assert(!c.operationalTriggerHtml(item).includes('CHANGED'));
assert(c.operationalPersonHtml({...item,source_context:{}}).includes('data-person-defect'));
assert(c.operationalPersonHtml({...item,source_context:{person_name:['ONE','TWO']}}).includes('data-person-defect'));
assert.equal(c.operationalResultHtml(item),'');assert.equal(c.operationalDecisionHtml(item),'');
assert.equal(c.operationalDecisionHtml({officer_decision:{number:'706'}}),'№ 706');
assert.equal(c.operationalDecisionHtml({officer_decision:{date:'2026-09-16'}}),'від 2026-09-16');
assert(!c.operationalTerminalHtml(item).includes('Рішення УО'));
assert(!c.operationalActionColumnVisible('completed'));for(const filter of ['active','historical','cancelled','needs_action',''])assert(c.operationalActionColumnVisible(filter));
assert.equal(c.operationalBasisHtml({basis_items:[{kind:'nazk_sentence'}]}),'Запис у Реєстрі НАЗК');
assert(c.operationalBasisHtml({basis_items:[{kind:'nazk_sentence',number:'706'},{kind:'nazk_sentence',date:'2026-09-16'}]}).includes('Інші підстави (1)'));
const table=c.operationalAmcuTargetsHtml({amcu_target_rows:[{qualification_id:'q',registry_contract_id:'exact',submission_id:'s',registry_status:'terminated',registry_documents:[{document_id:'d',url:'javascript:evil',title:'706.pdf.asice.zip'}]}]});
assert(table.includes('Немає доказового підтвердження'));assert(!table.includes('href="javascript:'));assert(table.includes('exact'));
assert.equal((table.match(/<th>/g)||[]).length,4);assert(table.includes('<th>Код ДК</th><th>Назва фреймворку</th><th>Виключення</th><th>Документ</th>'));assert(!table.includes('<th>Статус заявки</th>'));assert(table.includes('Статус заявки:'));
c.URL=URL;
const target={source_identity_proven:true,framework_id:'f',submission_framework_id:'f',dk_code:'123',framework_title:'Full <title>',submission_status:'pending',qualification_id:'q',registry_contract_id:'exact',registry_documents:[{document_id:'d',qualification_id:'q',registry_contract_id:'exact',provenance:'linked',url:'https://example.test/doc',title:'"706.pdf.asice.zip'}]};
const icon=c.operationalTargetDocumentIcon(target);assert(icon.includes('title="&quot;706'));assert(icon.includes('href="https://example.test/doc"'));assert(!icon.includes('>"706'));
assert(icon.includes('>📎</a>'));assert(!icon.includes('>↗</a>'));
for(const bad of [{source_identity_proven:false},{registry_documents:[]},{limitations:['MULTIPLE_LINKED_CONTRACTS_DISPLAYED_SEPARATELY']},{registry_documents:[...target.registry_documents,...target.registry_documents]},{registry_documents:[{...target.registry_documents[0],qualification_id:'wrong'}]},{registry_documents:[{...target.registry_documents[0],url:'https://user:pass@example.test'}]}])assert.equal(c.operationalTargetDocumentIcon({...target,...bad}),'—');
const rendered=c.operationalAmcuTargetsHtml({amcu_target_rows:[target]});assert(rendered.includes('<strong>123</strong>'));assert(rendered.includes('Full &lt;title>'));assert(rendered.includes('Очікує розгляду'));assert(rendered.includes('Немає доказового підтвердження'));
const repeated=c.operationalAmcuTargetsHtml({amcu_target_rows:[target,{...target,framework_id:'f2',submission_framework_id:'f2',framework_title:'Different framework',sync_evidence:[{at:'2026-09-16 20:09'}]}]});assert.equal((repeated.match(/<strong>123<\/strong>/g)||[]).length,2);assert(repeated.includes('Different framework'));assert(repeated.includes('<strong>Підтверджено</strong><small>2026-09-16 20:09</small>'));assert(!repeated.includes('Підтверджено синхронізацією'));assert(rendered.includes('source: pending'));
assert.equal(c.operationalFrameworkName({...target,framework_title:'123 — Повна назва'}),'Повна назва');assert.equal(c.operationalFrameworkName({...target,framework_title:'1234 Інший код'}),'1234 Інший код');assert.equal(c.operationalFrameworkName({...target,framework_title:'123'}),'123');
const info=c.operationalAmcuTargetsHtml({amcu_target_rows:[{...target,framework_title:'123 — <Повна назва>'}]});assert(info.includes('<span class="operational-framework-title">&lt;Повна назва></span>'));assert(info.includes('aria-label="Джерела та обмеження">ⓘ</summary>'));assert(info.includes('Source title: 123 — &lt;Повна назва>'));assert(info.includes('protocol: NOT_PROVEN'));assert(!info.includes('<summary>Джерела та обмеження</summary>'));assert(info.includes('кваліфікація: q'));
vm.runInContext(src.split('\n').find(x=>x.startsWith('const titleCaseWord=')),c);
vm.runInContext(src.split('\n').find(x=>x.startsWith('const formatOfficerName='))+';globalThis.officerFormat=formatOfficerName',c);
assert.equal(c.officerFormat('СВІТЛАНА НАМЯСЕНКО'),'Світлана НАМЯСЕНКО');assert(src.includes('esc(formatOfficerName(item.assigned_officer_name))'));
assert(!c.operationalAmcuTargetsHtml({amcu_target_rows:[{...target,submission_framework_id:'wrong'}]}).includes('<strong>123</strong>'));
vm.runInContext(src.slice(src.indexOf('function operationalV2Layout('),src.indexOf('const openOperationalTaskPolished=')),c);
class Element{
 constructor(kind){this.kind=kind;this.children=[];this.parentNode=null;this.innerHTML='';this.textContent=''}
 append(...nodes){for(const n of nodes){if(n.parentNode)n.parentNode.children=n.parentNode.children.filter(x=>x!==n);this.children.push(n);n.parentNode=this}}
 prepend(n){this.append(n);this.children.unshift(this.children.pop())}
 insertBefore(n,before){this.append(n);this.children.pop();this.children.splice(this.children.indexOf(before),0,n)}
 remove(){if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(x=>x!==this);this.parentNode=null}
 querySelector(s){if(s===':scope > .operational-targets')return this.children.find(x=>x.kind==='targets');if(s==='h3'&&['coverage','targets'].includes(this.kind))return {textContent:'Кваліфікації, яких стосується рішення'};if(s==='h3'&&this.kind==='basis')return {textContent:'Підстава'};if(s==='h3'&&this.kind==='result')return {textContent:'Результат'};if(s==='.operational-history-details')return this.children.find(x=>x.kind==='history');return null}
 querySelectorAll(s){return s===':scope > .operational-targets'?this.children.filter(x=>x.kind==='targets'):[]}
 get firstElementChild(){return new Element('targets')}
}
c.document={createElement:kind=>new Element(kind)};
{
 const workspace=new Element('workspace'),basis=new Element('basis'),result=new Element('result'),history=new Element('history');const handler=()=>{};result.onclick=handler;workspace.append(basis,result,history);
 c.operationalV2Layout({task_type:'amcu_exclusion',status:'new'}, {querySelector:s=>s==='.operational-workspace'?workspace:null});
 const group=workspace.children.find(x=>x.className==='operational-amcu-overview');assert(group);assert.equal(group.children[0],basis);assert.equal(group.children[1],result);assert.equal(result.onclick,handler);assert.equal(workspace.children.at(-1),history);
 const css=fs.readFileSync('styles.css','utf8');assert(css.includes('@media(max-width:750px)'));assert(css.includes('.operational-amcu-overview{flex-direction:column}'));
 assert(css.includes('container-name:amcu-overview'));assert(css.includes('@container amcu-overview (max-width:600px)'));assert(css.includes('width:max-content'));assert(css.includes('max-width:45%'));assert(css.includes('flex:1 1 20rem'));assert(css.includes('min-width:min(100%,20rem)'));
 assert(!css.includes('.operational-amcu-overview{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr)'));
}
for(const type of ['nazk_check','amcu_exclusion','warning_block','termination_exclusion'])for(const status of ['new','completed']){
 const workspace=new Element('workspace'),history=new Element('history'),coverage=new Element('coverage'),person=new Element('person');workspace.append(history,coverage);
 const body={querySelector:s=>s==='.operational-workspace'?workspace:person};
 c.operationalV2Layout({task_type:type,status,source_context:{person_name:'CAPTURED'},nazk_current_state:{result:'refuted'},qualification_summary:{coverage:{linked:0},residual:{linked_active:0,outside_linked_active:0}},amcu_target_rows:type==='amcu_exclusion'?[{}]:[],events:[]},body);
 assert.equal(workspace.children.at(-1),history,type+' '+status+' history last');
 if(type==='nazk_check'||type==='warning_block')assert(!workspace.children.includes(coverage));
 if(type==='nazk_check')assert(person.innerHTML.includes('CAPTURED'));
}
{
 const workspace=new Element('workspace'),history=new Element('history'),coverage=new Element('coverage');workspace.append(history,coverage);
 c.operationalV2Layout({task_type:'nazk_check',status:'in_progress',source_context:{person_name:'CAPTURED'},nazk_current_state:{result:'confirmed'},qualification_summary:{coverage:{linked:1},residual:{}}},{querySelector:s=>s==='.operational-workspace'?workspace:null});
 assert(workspace.children.includes(coverage));assert.equal(workspace.children.at(-1),history);
}
assert(src.includes("confirmed=!terminal&&result==='confirmed'"));
assert(src.includes("generation.can_manage"));assert(src.includes('installSharedDetailWindow'));
{
 const workspace=new Element('workspace'),coverage=new Element('coverage'),history=new Element('history'),proof=new Element('proof');coverage.append(proof);workspace.append(coverage,history);
 const item={task_type:'amcu_exclusion',status:'new',amcu_target_rows:[target],qualification_summary:{coverage:{linked:1},residual:{}}},body={querySelector:()=>workspace};
 c.operationalV2Layout(item,body);assert.equal(workspace.children.filter(x=>['coverage','targets'].includes(x.kind)).length,1);const targets=workspace.children.find(x=>x.kind==='targets');assert(targets.children[0].children.includes(proof));
 c.operationalV2Layout(item,body);assert.equal(workspace.children.filter(x=>x.kind==='targets').length,1);assert.equal(workspace.children.at(-1),history);assert.equal(history.open,false);
 item.status='completed';c.operationalV2Layout(item,body);assert.equal(workspace.children.filter(x=>x.kind==='targets').length,1);assert.equal(workspace.children.at(-1),history);
 const css=fs.readFileSync('styles.css','utf8');assert(css.includes('table-layout:fixed'));assert(css.includes('width:16%'));assert(css.includes('width:48%'));assert(css.includes('width:29%'));assert(css.includes('width:7%'));assert(css.includes('align-items:start'));assert(css.includes('white-space:nowrap'));assert(css.includes('.operational-target-source-details[open]'));assert(css.includes('.operational-amcu-overview+.operational-targets'));
}
console.log('Operational v2 JS assertions PASS');
'''
        result=subprocess.run([node,'-e',script],cwd=ROOT,capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__=='__main__': unittest.main()
