"""Offline validators; real HTTP/Chromium evidence is separate, never mocked."""
import unittest,copy,hashlib,json
from datetime import datetime,timezone,timedelta
from pathlib import Path
from cohort_contract import *

class CalendarTests(unittest.TestCase):
 def setUp(self):self.now=datetime.fromisoformat('2026-12-12T10:00:00Z');self.c=make_context(self.now)
 def test_context_roundtrip_and_no_hidden_seed_date(self):self.assertEqual(validate_context(self.c),self.c);self.assertEqual(self.c['protocolTo'],'2026-12-11')
 def test_weekend_period_accumulates(self):self.assertEqual(protocol_period(date(2026,12,14)),('2026-12-11','2026-12-13'))
 def test_new_year_includes_previous_year_statistics(self):
  c=make_context(datetime.fromisoformat('2027-01-01T10:00:00Z'));self.assertEqual(c['statisticsFrom'],'2026-12-31');self.assertEqual(c['currentFrom'],'2027-01-01')
 def test_dst_stamp_uses_offset_of_each_date(self):
  c=make_context(datetime.fromisoformat('2026-03-29T10:00:00Z'));self.assertTrue(c['currentStamp'].endswith('+02:00'));self.assertTrue(c['capturedUTC'].endswith('+00:00'))
  self.assertEqual(datetime.fromisoformat(c['currentStamp']).astimezone(ZONE).date().isoformat(),c['businessDay'])
 def test_late_launch_blocks_before_measurements(self):
  with self.assertRaises(CohortError):make_context(datetime.fromisoformat('2026-12-12T21:30:00Z'))
 def test_naive_clock_rejected(self):
  with self.assertRaises(CohortError):make_context(datetime(2026,12,12))
 def test_context_tamper_rejected(self):
  c=copy.deepcopy(self.c);c['protocolTo']='2026-12-10'
  with self.assertRaises(CohortError):validate_context(c)
 def test_even_rehashed_inconsistent_context_rejected(self):
  c=copy.deepcopy(self.c);c['statisticsFrom']='2026-01-01';c.pop('contextSHA256');c['contextSHA256']=hashlib.sha256(canonical(c)).hexdigest()
  with self.assertRaises(CohortError):validate_context(c)
 def test_native_clock_elapsed_preserved(self):ClockGuard(self.c,self.now,100).check(self.now+timedelta(seconds=3600),3700)
 def test_wall_clock_jump_rejected(self):
  for delta in [60,-60]:
   with self.assertRaises(CohortError):ClockGuard(self.c,self.now,100).check(self.now+timedelta(seconds=delta),101)
 def test_monotonic_regression_rejected(self):
  with self.assertRaises(CohortError):ClockGuard(self.c,self.now,100).check(self.now,99)
 def test_midnight_rejected_even_with_continuous_native_timing(self):
  later=datetime.fromisoformat('2026-12-12T22:00:01Z')
  with self.assertRaises(CohortError):ClockGuard(self.c,self.now,100).check(later,100+(later-self.now).total_seconds())
 def test_load_points_and_deterministic_membership(self):
  for n,current in [(40,10),(5000,1250)]:
   e=expected(self.c,n);self.assertEqual(len(e['registry']),n);self.assertEqual(len(e['protocol']),n//2);self.assertEqual(len(e['current']),current);self.assertEqual(digest(e['registry']),digest(list(reversed(e['registry']))))
 def test_unknown_load_point_rejected(self):
  with self.assertRaises(CohortError):seed_rows(self.c,41)
 def test_duplicate_membership_rejected(self):
  with self.assertRaises(CohortError):digest(['same','same'])

class PairTests(unittest.TestCase):
 def setUp(self):
  c=make_context(datetime.fromisoformat('2026-12-12T10:00:00Z'));e=expected(c,40)
  self.proof=dict(contextSHA256=c['contextSHA256'],records=40,statistics=dict(total=40,**e['statuses']),progressTotal=20,sparseModuleScope=c['moduleScope'])
  for key in ['registry','history','protocol','current']:
   values=e['registry']if key=='history'else e[key];self.proof[key]=dict(total=len(values),idsSHA256=digest(values))
 def test_equal_pair_accepted(self):self.assertTrue(compare_cohorts(self.proof,copy.deepcopy(self.proof)))
 def test_changed_membership_same_count_rejected(self):
  p=copy.deepcopy(self.proof);p['current']['idsSHA256']=digest(['other']*1)
  with self.assertRaises(CohortError):compare_cohorts(self.proof,p)
 def test_zero_protocol_rejected(self):
  p=copy.deepcopy(self.proof);p['protocol']['total']=0
  with self.assertRaises(CohortError):compare_cohorts(self.proof,p)
 def test_status_distribution_change_rejected(self):
  p=copy.deepcopy(self.proof);p['statistics']['pending']+=1
  with self.assertRaises(CohortError):compare_cohorts(self.proof,p)
 def test_cross_context_rejected(self):
  p=copy.deepcopy(self.proof);p['contextSHA256']='other'
  with self.assertRaises(CohortError):compare_cohorts(self.proof,p)
 def test_load_mismatch_rejected(self):
  p=copy.deepcopy(self.proof);p['records']=5000
  with self.assertRaises(CohortError):compare_cohorts(self.proof,p)
 def test_sparse_scope_change_rejected(self):
  p=copy.deepcopy(self.proof);p['sparseModuleScope']['nazk']=1
  with self.assertRaises(CohortError):compare_cohorts(self.proof,p)
 def test_missing_evidence_fail_closed(self):
  p=copy.deepcopy(self.proof);p.pop('history')
  with self.assertRaises((CohortError,KeyError)):compare_cohorts(self.proof,p)
 def test_real_http_only_client_rejects_external_origin(self):
  with self.assertRaises(CohortError):API('https://example.invalid','synthetic')

class DriverContractTests(unittest.TestCase):
 def test_native_timing_and_network_transport_preserved(self):
  import resource_driver as driver
  script=driver.calendar_script();self.assertNotIn('window.Date=',script);self.assertNotIn('new Proxy',script);self.assertIn('performance.now()',script);self.assertIn("type:'longtask'",script)
  self.assertNotIn('route',','.join(driver.browser_flags(54321)));self.assertIn('--proxy-server=http://127.0.0.1:54321',driver.browser_flags(54321))
 def test_exact_backend_resource_limits_preserved(self):
  import resource_driver as driver
  args=driver.docker_command('IMAGE','NAME',Path('/ci'),Path('/evidence'),'light',5000)
  for option,value in [('--cpus','1'),('--memory','2g'),('--memory-swap','2g'),('--pids-limit','256'),('--cpuset-cpus','0')]:self.assertEqual(args[args.index(option)+1],value)
  self.assertIn('PQM_CI_RECORDS=5000',args);self.assertIn('PQM_COHORT_CONTEXT=/evidence/cohort-context.json',args)
 def test_criteria_and_accepted_fixture_pins_unchanged(self):
  here=Path(__file__).parent
  self.assertEqual(hashlib.sha256((here/'accepted_fixture_v1.py').read_bytes()).hexdigest(),'5b043803763397b2c4278f2583163281ac80365d29c68a9dca1c51a7d3c6c0bf')
  self.assertEqual(hashlib.sha256((here/'criteria-proposal.json').read_bytes()).hexdigest(),'dd1cb31ed41221893737d939d7618f453bb965a20e94299342ad6628a7781a0e')

class ApprovedProfileCTests(unittest.TestCase):
 def setUp(self):self.c=make_context(datetime.fromisoformat('2026-12-12T10:00:00Z'))
 def test_new_context_and_approval_identity(self):
  self.assertEqual(self.c['schema'],2);self.assertEqual(self.c['profile'],'approved-diverse-resource-c-v1');self.assertEqual(self.c['approvalMatrixSHA256'],'f7b3e56f7eec24531ef48182b30e5c79b7b2fe6b596e262a5b8977e88fe8430f')
 def test_all_64_cells_match_approved_independent_digests(self):
  total=0
  for n in [40,5000]:
   rows=seed_rows(self.c,n)
   for cell in approved_matrix(n)['matrix']:
    ids=[r['id']for r in rows if r['period']==cell['period']and r['framework_id']==cell['frameworkID']and r['group']==cell['group']and r['protocol_officer']==next(o['full_name']for o in SPEC['officers']if o['id']==cell['protocolOfficerID'])]
    self.assertEqual((len(ids),digest(ids)),(cell['count'],cell['IDsSHA256']));self.assertGreater(len(ids),0);total+=1
  self.assertEqual(total,64)
 def test_pending_local_admit_is_not_official_active(self):
  rows=seed_rows(self.c,40);g3=[r for r in rows if r['group']=='G3'];self.assertEqual(len(g3),10);self.assertTrue(all(r['status']=='pending'and r['local_decision']=='admit'for r in g3));self.assertEqual(len(expected(self.c,40)['current']),10)
 def test_category_is_a_function_of_framework(self):
  mapping={f['id']:f['category']for f in SPEC['frameworks']}
  self.assertTrue(all(r['category']==mapping[r['framework_id']]for r in seed_rows(self.c,5000)))
 def test_review_and_protocol_ownership_are_distinct(self):
  for r in seed_rows(self.c,40):
   if r['group']=='G2':self.assertEqual(r['review_officer'],'')
   else:self.assertNotEqual(r['protocol_officer'],r['review_officer'])
 def test_exact_unbalanced_officer_counts(self):
  from collections import Counter
  names=[o['full_name']for o in SPEC['officers']]
  for n,want in [(40,[24,16]),(5000,[2504,2496])]:
   got=Counter(r['protocol_officer']for r in seed_rows(self.c,n));self.assertEqual([got[x]for x in names],want)
 def test_canonical_task_and_source_counts(self):
  import re
  tasks=SPEC['operationalTasks'];self.assertEqual(len({t['id']for t in tasks}),4);self.assertTrue(all(re.fullmatch('[a-f0-9]{32}',t['id'])for t in tasks));self.assertEqual(sum(t['status']!='completed'for t in tasks),3);self.assertEqual(len(SPEC['workQueueSources']),2)
 def test_modified_approved_matrix_file_fails_closed(self):
  import tempfile
  import cohort_contract as module
  from unittest.mock import patch
  with tempfile.TemporaryDirectory()as folder:
   path=Path(folder)/'wrong.json';path.write_text('{}')
   with patch.object(module,'PROFILE_PATH',path):
    with self.assertRaises(CohortError):validate_context(self.c)
 def test_rich_api_disagreement_fails_pair_comparison(self):
  pair=PairTests();pair.setUp();left=pair.proof;right=copy.deepcopy(left);left['richProfile']={'referenceKeys':['a']};right['richProfile']={'referenceKeys':['b']}
  with self.assertRaises(CohortError):compare_cohorts(left,right)

if __name__=='__main__':unittest.main(verbosity=2)
