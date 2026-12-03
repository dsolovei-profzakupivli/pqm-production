import unittest,json,sqlite3,time,threading
from datetime import date,timedelta,datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch
from validation.v31_4.fixtures import f,reset,contract,registry

class CalendarTests(unittest.TestCase):
 def setUp(self):self.c=reset();self.addCleanup(self.c.close)
 def test_freshness_29_30_59_60_89_90_without_writes(self):
  checked=date(2026,10,1);self.c.execute("UPDATE supplier_edr_profiles SET edr_checked_at='2026-10-01T12:00:00+03:00'");self.c.commit()
  class Clock(date):
   value=checked
   @classmethod
   def today(cls):return cls.value
  last=None;data_version=self.c.total_changes
  with patch.object(contract,'date',Clock),patch.object(f.sync,'date',Clock):
   for age,expected in [(29,'lt30'),(30,'gt30'),(59,'gt30'),(60,'gt60'),(89,'gt60'),(90,'gt90')]:
    Clock.value=checked+timedelta(days=age)
    bundle=f.server._edr_monitoring_bundle();self.assertTrue(all(r['freshness']==expected for r in bundle.rows))
    self.assertIsNot(last,bundle);last=bundle
  self.assertEqual(data_version,self.c.total_changes)
 def test_sqlite_utc_qualification_expiry_without_write(self):
  self.c.execute("UPDATE frameworks SET raw_json=?",(json.dumps({'qualificationPeriod':{'endDate':'2026-12-03T23:59:59+02:00'}}),));self.c.commit()
  def setup(day):
   def register(c):
    f.server._edr_monitoring_read_setup(c)
    c.create_function('date',-1,lambda *a:day if a==('now',) else str(a[0])[:10])
   return register
  before=registry.CACHE.get(f.server.DB_PATH,setup('2026-12-03'),registry.load)
  after=registry.CACHE.get(f.server.DB_PATH,setup('2026-12-04'),registry.load)
  self.assertIsNot(before,after);self.assertTrue(all(r['prozorro_status']=='Активний' for r in before.rows));self.assertTrue(all(r['prozorro_status']=='Неактивний' for r in after.rows))
 def test_kyiv_dst_day_key_is_calendar_not_ambiguous_wall_clock(self):
  for day in [(2026,10,25),(2027,3,28)]:
   instants=[datetime(*day,3,30,tzinfo=ZoneInfo('Europe/Kyiv'),fold=fold) for fold in (0,1)]
   for stamp in instants:
    class Clock(date):
     @classmethod
     def today(cls):return stamp.date()
    with patch.object(contract,'date',Clock):
     with contract.snapshot(f.server.DB_PATH) as (_,state):self.assertEqual(state.calendar[0],stamp.date().isoformat())

if __name__=='__main__':unittest.main()
