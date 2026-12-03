import unittest
from validation.v31_4.fixtures import reset,f
from validation.v31_4 import diagnostics as d

class Telemetry(unittest.TestCase):
 def test_actual_roots_mappingproxy_and_bounded_scopes(self):
  c=reset()
  try:
   f.server._edr_monitoring_bundle();result=d.retained()
   self.assertEqual(result['ready_generations'],1);self.assertEqual(result['rows'],2);self.assertLessEqual(result['classification_scopes'],2)
   self.assertGreater(result['roots']['types']['mappingproxy'],2)
   self.assertGreater(result['roots']['bytes'],0);self.assertFalse(result['roots']['truncated'])
  finally:c.close()
 def test_build_hit_and_failure_not_conflated(self):
  c=reset();events=[]
  try:
   with d.observe(events.append,lambda:'synthetic-request'):
    f.server._edr_monitoring_bundle();f.server._edr_monitoring_bundle()
   ends=[x for x in events if x['kind']=='registry_call_end'];self.assertEqual([x['outcome'] for x in ends],['built','hit']);self.assertEqual([x['actual_builds'] for x in ends],[1,0])
   self.assertEqual(len([x for x in events if x['kind']=='registry_build_begin']),1)
   self.assertTrue(all(x['request_id']=='synthetic-request' for x in events))
  finally:c.close()
 def test_census_bound_and_observer_error_explicit(self):
  c=reset()
  try:
   f.server._edr_monitoring_bundle();self.assertTrue(d.retained(limit=2)['roots']['truncated'])
   def fail(_):raise ValueError('observer-only')
   with d.observe(fail) as status:self.assertEqual(len(f.server._edr_monitoring_bundle().rows),2)
   self.assertGreater(status['observer_errors'],0)
  finally:c.close()
if __name__=='__main__':unittest.main()
