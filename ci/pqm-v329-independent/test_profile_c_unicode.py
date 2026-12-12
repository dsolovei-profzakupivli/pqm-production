"""C-01/C-02 exact-value tests; no network, product writes or profile expansion."""
import ast,json,os,re,sqlite3,unittest
from pathlib import Path
from cohort_contract import SPEC,CohortError
from profile_c_fixture import canonical_text_contract,verify_unicode_values

SOURCE=Path(os.environ.get('PQM_C2_CANONICAL_SOURCE',str(Path(__file__).resolve().parents[2])))
OLD=Path(os.environ.get('PQM_C2_PREVIOUS_FIXTURE','C:/Users/User/Documents/Codex/pqm-v329-profile-c-20261212/files/ci/pqm-v329-independent/profile_c_fixture.py'))

def previous_literals():
 tree=ast.parse(OLD.read_text(encoding='utf-8'));roles=[];basis={}
 for node in ast.walk(tree):
  if isinstance(node,ast.Constant)and isinstance(node.value,str)and node.value.startswith('INSERT INTO authorized_officers'):
   roles+=re.findall(r"VALUES \(\?,\?,'([^']+)'",node.value)
  if isinstance(node,ast.Call)and isinstance(node.func,ast.Attribute)and node.func.attr=='update':
   args={k.arg:k.value for k in node.keywords}
   if 'legal_basis'in args:
    kind='nazk_check'if'nazk'in args else'amcu_exclusion'if'amcu_decisions'in args else None
    if kind:basis[kind]=ast.literal_eval(args['legal_basis'])
 assert len(roles)==1 and set(basis)=={'nazk_check','amcu_exclusion'}
 return roles[0],basis

class UnicodeContractTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close);self.db.row_factory=sqlite3.Row
  self.db.executescript("CREATE TABLE authorized_officers(id INTEGER PRIMARY KEY,full_name TEXT,role TEXT DEFAULT 'УО',active INTEGER);CREATE TABLE operational_tasks(id TEXT PRIMARY KEY,task_type TEXT,document_context TEXT,supplier_code TEXT,supplier_name_snapshot TEXT,assigned_officer_id INTEGER);")
  self.basis={'nazk_check':'пп. 3 п. 40','amcu_exclusion':'пп. 7 п. 40'}
  for o in SPEC['officers']:self.db.execute('INSERT INTO authorized_officers VALUES (?,?,?,1)',(o['id'],o['full_name'],'УО'))
  for t in SPEC['operationalTasks']:self.db.execute('INSERT INTO operational_tasks VALUES (?,?,?,?,?,?)',(t['id'],t['type'],json.dumps({'legal_basis':self.basis[t['type']]}),'70000000','SYNTHETIC',32901))
 def verify(self):return verify_unicode_values(self.db,SOURCE)
 def test_exact_unicode_and_sqlite_bytes_for_all_six_rows(self):
  proof=self.verify();self.assertEqual(len(proof['officers']),2);self.assertEqual(len(proof['tasks']),4)
  self.assertTrue(all(o['role']=='УО'and o['codepoints']==['U+0423','U+041E']and o['utf8hex']=='D0A3D09E'for o in proof['officers']))
  for t in proof['tasks']:self.assertEqual(t['legal_basis'],self.basis[t['type']]);self.assertEqual(t['utf8hex'],self.basis[t['type']].encode().hex().upper())
 def test_exact_canonical_producer_and_context_builder_parity(self):
  mapping,builder,pins=canonical_text_contract(SOURCE);self.assertEqual(mapping,self.basis)
  for kind,value in self.basis.items():self.assertEqual(builder({'task_type':kind,'document_context':{'legal_basis':value}})['legal_basis'],value)
  self.assertEqual(pins['producers'],['materialize_nazk_tasks','build'])
 def test_each_corrupt_roster_row_rejected(self):
  role,_=previous_literals()
  for o in SPEC['officers']:
   with self.subTest(officer=o['id']):
    self.db.execute('SAVEPOINT corrupt');self.db.execute('UPDATE authorized_officers SET role=? WHERE id=?',(role,o['id']))
    with self.assertRaisesRegex(CohortError,'C-01'):self.verify()
    self.db.execute('ROLLBACK TO corrupt');self.db.execute('RELEASE corrupt')
  self.verify()
 def test_each_corrupt_task_legal_basis_rejected(self):
  _,basis=previous_literals()
  for t in SPEC['operationalTasks']:
   with self.subTest(task=t['id']):
    self.db.execute('SAVEPOINT corrupt');self.db.execute("UPDATE operational_tasks SET document_context=json_set(document_context,'$.legal_basis',?) WHERE id=?",(basis[t['type']],t['id']))
    with self.assertRaisesRegex(CohortError,'C-02'):self.verify()
    self.db.execute('ROLLBACK TO corrupt');self.db.execute('RELEASE corrupt')
  self.verify()
 def test_previous_fixture_values_fail_before_fix(self):
  role,basis=previous_literals();self.db.execute('UPDATE authorized_officers SET role=?',(role,))
  for kind,value in basis.items():self.db.execute("UPDATE operational_tasks SET document_context=json_set(document_context,'$.legal_basis',?) WHERE task_type=?",(value,kind))
  with self.assertRaisesRegex(CohortError,'C-01'):self.verify()
  self.db.execute("UPDATE authorized_officers SET role='УО'")
  with self.assertRaisesRegex(CohortError,'C-02'):self.verify()
 def test_swapped_legal_bases_rejected(self):
  self.db.execute("UPDATE operational_tasks SET document_context=json_set(document_context,'$.legal_basis','пп. 3 п. 40') WHERE task_type='amcu_exclusion'")
  with self.assertRaisesRegex(CohortError,'C-02'):self.verify()
 def test_missing_legal_basis_rejected(self):
  self.db.execute("UPDATE operational_tasks SET document_context='{}' WHERE id=?",(SPEC['operationalTasks'][0]['id'],))
  with self.assertRaisesRegex(CohortError,'C-02'):self.verify()
 def test_auth_role_cannot_substitute_roster_role(self):
  self.db.execute("UPDATE authorized_officers SET role='officer'")
  with self.assertRaisesRegex(CohortError,'C-01'):self.verify()

if __name__=='__main__':unittest.main(verbosity=2)
