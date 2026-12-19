"""Deterministic current cohort tests; period-based contract; historical today-only assertions remain in v1."""
import unittest
from datetime import date,datetime,timezone,timedelta
from unittest.mock import patch
from validation import test_v329_queue_contract as original
import uo_work_queue as queue
class FixedDate(date):
 @classmethod
 def today(cls):return cls(2026,12,11)
class FixedClock(datetime):
 @classmethod
 def now(cls,tz=None):
  value=cls(2026,12,11,13,0,0,tzinfo=timezone.utc)
  return value.astimezone(tz)if tz else value.replace(tzinfo=None)
class UoWorkQueueTests(original.UoWorkQueueTests):
 def setUp(self):
  for target,name,value in [(original,'date',FixedDate),(queue,'datetime',FixedClock)]:
   patcher=patch.object(target,name,value);patcher.start();self.addCleanup(patcher.stop)
  super().setUp()
 def test_exact_past_equal_future_ids(self):
  now=FixedClock.now(timezone.utc)
  self.con.execute('DELETE FROM submissions');self.con.execute('DELETE FROM application_fields')
  for name,stamp in [('past',now-timedelta(microseconds=1)),('equal',now),('future',now+timedelta(microseconds=1))]:
   self.con.execute("INSERT INTO submissions VALUES (?,'f1','SYNTHETIC','12345678',?,'q-pending')",(name,stamp.isoformat()))
  queue.register_current_clock(self.con);clause,args,_=queue.current_qualification_scope("2026-12-11",now)
  got={r[0]for r in self.con.execute('SELECT s.id FROM submissions s JOIN frameworks f ON f.id=s.framework_id JOIN qualifications q ON q.id=s.qualification_id WHERE '+clause,args)}
  self.assertEqual({'past','equal'},got)
 def test_queue_drilldown_preserves_the_matching_time_cohort(self):
  from pathlib import Path
  source=Path('app.js').read_text(encoding='utf-8');start=source.index('window.queueQualificationScope=');drilldown=source[start:source.index("$('#queueQualificationCards')",start)]
  for token in ["date_from:protocol?protocolFrom:currentFrom","date_to:protocol?protocolTo:''","queue_current:'1'","queue_as_of:renderedWorkQueue.asOf"]:self.assertIn(token,drilldown)
  self.assertIn('protocolFrom:protocol.from,protocolTo:protocol.to,currentFrom:summary.from',source);self.assertNotIn('localIsoDate',drilldown)
 # Explicit successor of the owner's superseded today-only case; no historical file changed.
 test_current_block_today_excludes_future = None
 def test_current_block_starts_after_protocol_to(self):
  self.con.execute("UPDATE submissions SET date_published='2026-12-09T09:00:00+02:00' WHERE id='s1'")
  for end,count in [('2026-12-08',1),('2026-12-09',0),('2026-12-10',0),('2026-12-11',0)]:
   summary=queue.get_current_qualification_summary(self.con,{'protocol_from':end,'protocol_to':end})
   self.assertEqual(summary['from'],(date.fromisoformat(end)+timedelta(days=1)).isoformat())
   self.assertEqual(summary['to'],'');self.assertEqual(summary['total'],count)
 def test_explicit_lower_bound_has_no_calendar_upper_and_excludes_future(self):
  now=FixedClock.now(timezone.utc);self.con.execute('DELETE FROM submissions')
  values=[('old','2026-12-08T23:59:59+02:00'),('start','2026-12-09T00:00:00+02:00'),('day2','2026-12-10T12:00:00Z'),('now',now.isoformat()),('future',(now+timedelta(microseconds=1)).isoformat())]
  self.con.executemany("INSERT INTO submissions VALUES (?,'f1','SYNTHETIC','1',?,'q-pending')",values)
  queue.register_current_clock(self.con);clause,args,_=queue.current_qualification_scope('2026-12-09',now)
  got={r[0]for r in self.con.execute('SELECT s.id FROM submissions s JOIN frameworks f ON f.id=s.framework_id JOIN qualifications q ON q.id=s.qualification_id WHERE '+clause,args)}
  self.assertEqual({'start','day2','now'},got)
 def test_month_year_and_weekend_derived_boundaries(self):
  for end,start in [('2026-12-31','2027-01-01'),('2026-11-30','2026-12-01'),('2026-12-13','2026-12-14')]:
   summary=queue.get_current_qualification_summary(self.con,{'protocol_from':end,'protocol_to':end});self.assertEqual(summary['from'],start)
  self.assertEqual(queue.default_protocol_period(date(2026,12,14)),('2026-12-11','2026-12-13'))
 def test_weekend_accumulation_keeps_protocol_and_current_cohorts_distinct(self):
  class MondayClock(datetime):
   @classmethod
   def now(cls,tz=None):return datetime(2026,12,14,12,tzinfo=timezone.utc)
  self.con.execute('DELETE FROM submissions');self.con.execute('DELETE FROM application_fields')
  for name,day in [('fri',11),('sat',12),('sun',13),('mon',14),('future',15)]:
   self.con.execute("INSERT INTO submissions VALUES (?,'f1','SYNTHETIC','1',?,'q-pending')",(name,f'2026-12-{day}T09:00:00+02:00'))
  with patch.object(queue,'datetime',MondayClock):summary=queue.get_current_qualification_summary(self.con)
  self.assertEqual((summary['protocol']['from'],summary['protocol']['to'],summary['protocol']['total']),('2026-12-11','2026-12-13',3));self.assertEqual((summary['from'],summary['total']),('2026-12-14',1))
 def test_invalid_bound_period_and_naive_clock_fail_closed(self):
  for value in ['',None,'bad','2026-02-30','20261211']:
   with self.assertRaises(ValueError):queue.current_qualification_scope(value,FixedClock.now(timezone.utc))
  with self.assertRaises(ValueError):queue.current_qualification_scope('2026-12-11',datetime(2026,12,11))
  for filters in [{'protocol_to':'bad'},{'protocol_from':'2026-12-12','protocol_to':'2026-12-11'}]:
   with self.assertRaises(ValueError):queue.get_current_qualification_summary(self.con,filters)
if __name__=='__main__':unittest.main(verbosity=2)
