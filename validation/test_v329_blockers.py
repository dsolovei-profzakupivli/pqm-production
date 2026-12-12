"""Addressed negative contracts. No working DB, external API, or global override writes."""
import base64,csv,json,sys,tempfile,unittest,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import declension_overrides as store
from declension import OverrideStore

class FormsCAS(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='pqm-v329-blockers-');self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'overrides.csv'
  self.row=store.save_override(dict(entity_type='person',original='СИНТЕТИЧНА ОСОБА',genitive='РУЧНИЙ Р',dative='РУЧНИЙ Д',accusative='РУЧНИЙ З',instrumental='РУЧНИЙ О',locative='РУЧНИЙ М',vocative='РУЧНИЙ К',comment='ПРИМІТКА'),path=self.path)
 def save(self,payload,row=None):return store.save_override(payload,(row or self.row)['id'],self.path)
 def test_partial_full_clear_retry_and_legacy(self):
  row=self.save({'expected_revision':self.row['revision'],'comment':'НОВЕ'});self.assertEqual('РУЧНИЙ О',row['instrumental'])
  with self.assertRaises(store.OverrideRevisionError):self.save({'expected_revision':self.row['revision'],'instrumental':'STALE'})
  with self.assertRaises(store.OverrideRevisionError) as e:self.save({'comment':'OLD CLIENT'})
  self.assertEqual(428,e.exception.http_status)
  row=self.save({**{k:row.get(k,'') for k in store.FORM_FIELDS},'expected_revision':row['revision'],'comment':'','locative':''},row)
  self.assertEqual('',row['comment']);self.assertEqual('',row['locative']);self.assertEqual('РУЧНИЙ О',row['instrumental'])
  retry=self.save({'expected_revision':row['revision']},row);self.assertEqual(row['revision'],retry['revision'])
 def test_two_concurrent_clients_one_wins(self):
  barrier=threading.Barrier(2)
  def save(value):
   barrier.wait()
   try:return self.save({'expected_revision':self.row['revision'],'comment':value})['comment']
   except store.OverrideRevisionError:return 'CONFLICT'
  with ThreadPoolExecutor(2) as e:results=list(e.map(save,['CLIENT A','CLIENT B']))
  self.assertEqual(1,results.count('CONFLICT'))
 def test_schema_types_size_and_reserved_comments_rejected_before_write(self):
  before=self.path.read_bytes()
  for patch in [{'comment':'[[pqm-forms-v2:W10=]]'},{'comment':'[[pqm-forms-v2:@@@]]'},{'instrumental':{}},{'locative':[]},{'vocative':7},{'comment':False},{'instrumental':'X'*2001},{'comment':'X'*4001}]:
   with self.subTest(patch_type=next(iter(patch))):
    with self.assertRaises(ValueError):self.save({**patch,'expected_revision':self.row['revision']})
    self.assertEqual(before,self.path.read_bytes())
 def test_corrupt_variants_quarantined_without_losing_other_forms(self):
  for value in [[],None,1,{'version':3},{'version':True},{'version':2,'instrumental':{}},{'version':2,'locative':False},{'version':2,'vocative':'x'*2001},{'version':2,'extra':'bad'}]:
   encoded=base64.urlsafe_b64encode(json.dumps(value).encode()).decode()
   raw=dict(entity_type='person',original='ПОШКОДЖЕНИЙ',genitive='РУЧНА ФОРМА',dative='',accusative='',comment='Примітка\n[[pqm-forms-v2:'+encoded+']]')
   with self.path.open('a',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=store.FIELDS,delimiter=';',lineterminator='\n');w.writerow(raw)
   rows=store.list_overrides(self.path);bad=rows[-1];self.assertTrue(bad['storage_error']);self.assertNotIn('pqm-forms-',bad['comment']);self.assertEqual('РУЧНА ФОРМА',bad['genitive'])
   self.assertEqual('РУЧНА ФОРМА',OverrideStore(self.path).form('ПОШКОДЖЕНИЙ','person','genitive'))
   from declension import decline_name
   result=decline_name('ПОШКОДЖЕНИЙ','person','instrumental',OverrideStore(self.path));self.assertEqual('unresolved',result.status);self.assertEqual('storage_error',result.source)
   old=self.path.read_bytes();current=rows[0];self.save({'expected_revision':current['revision'],'comment':'ЗМІНЕНО'},current)
   self.assertIn(encoded.encode(),self.path.read_bytes())
   with self.assertRaises(ValueError):store.save_override({'expected_revision':bad['revision'],'comment':'repair'},bad['id'],self.path)
   repaired=store.save_override({'expected_revision':bad['revision'],'repair_storage':True,'comment':'Примітка','instrumental':'ВІДНОВЛЕНО О','locative':'ВІДНОВЛЕНО М','vocative':'ВІДНОВЛЕНО К'},bad['id'],self.path)
   self.assertFalse(repaired.get('storage_error'));self.assertEqual('РУЧНА ФОРМА',repaired['genitive'])
   store.delete_override(repaired['id'],self.path)
 def test_receipt_microseconds_and_offsets(self):
  from uo_work_queue import receipt_not_after
  now='2026-12-11T12:00:00.123900+02:00'
  self.assertEqual(1,receipt_not_after(now,now))
  self.assertEqual(1,receipt_not_after('2026-12-11T10:00:00.123899Z',now))
  self.assertEqual(0,receipt_not_after('2026-12-11T10:00:00.123901Z',now))
  self.assertEqual(0,receipt_not_after('invalid',now))
 def test_invalid_alphabet_is_not_ordinary_comment(self):
  row=store.decode_forms({'comment':'Користувацький текст\n[[pqm-forms-v2:###]]'})
  self.assertTrue(row['storage_error']);self.assertEqual('Користувацький текст',row['comment'])

if __name__=='__main__':unittest.main()
