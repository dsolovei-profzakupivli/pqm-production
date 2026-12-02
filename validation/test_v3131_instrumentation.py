"""No test-induced payload retention; real callee retention remains observable."""
import gc
import threading
import unittest
import weakref
from unittest.mock import Mock

from validation.v3131_instrumentation import measured


class Payload(dict):
    pass


class InstrumentationTests(unittest.TestCase):
    def wrap(self, function):
        self.control = {'hold':False, 'fail_next':False, 'heavy_active':0, 'heavy_max':0}
        finish = threading.Event(); finish.set()
        return measured(function, self.control, finish, threading.Lock())

    def test_completed_inputs_and_outputs_are_not_retained(self):
        function = self.wrap(lambda payload: Payload(result=payload['value']))
        for _ in range(5):
            payload = Payload(value='synthetic'*1000); arg = weakref.ref(payload)
            result = function(payload); returned = weakref.ref(result)
            del result, payload
            gc.collect()
            self.assertIsNone(arg()); self.assertIsNone(returned())
        self.assertEqual(self.control['heavy_active'],0)
        self.assertEqual(self.control['heavy_max'],1)

    def test_real_callee_retention_is_not_hidden(self):
        live=[]
        function=self.wrap(lambda payload:live.append(payload))
        payload=Payload(value='synthetic');reference=weakref.ref(payload)
        function(payload);del payload;gc.collect()
        self.assertIsNotNone(reference())
        live.clear();gc.collect();self.assertIsNone(reference())

    def test_exception_and_injected_fault_preserve_accounting(self):
        def failed(payload):raise ValueError('real callee error')
        function=self.wrap(failed)
        payload=Payload(value='synthetic');reference=weakref.ref(payload)
        with self.assertRaisesRegex(ValueError,'real callee'):function(payload)
        del payload;gc.collect();self.assertIsNone(reference())
        self.assertEqual(self.control['heavy_active'],0)
        self.control['fail_next']=True
        with self.assertRaisesRegex(ValueError,'Синтетична'):function(None)
        self.assertFalse(self.control['fail_next'])
        self.assertEqual(self.control['heavy_active'],0)

    def test_prior_mock_instrumentation_really_would_retain_input(self):
        payload=Payload(value='synthetic');reference=weakref.ref(payload)
        old=Mock(side_effect=lambda data:None)
        old(payload);del payload;gc.collect();self.assertIsNotNone(reference())
        old.reset_mock();gc.collect();self.assertIsNone(reference())


if __name__=='__main__':unittest.main()
