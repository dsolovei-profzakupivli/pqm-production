"""Current Reader contract after explicit separation of NAZK from Apply.

Only the superseded inline-dependent assertion is replaced. All other immutable
Reader tests execute unchanged through inheritance.
"""
import unittest
from unittest.mock import patch
import test_v330_reader as historical
import v330_fixture as f
import nazk_v33 as v

class ReaderCurrent(historical.ReaderTests):
    def test_active_manager_dependents_share_supplier_savepoint(self):
        f.seed(self.con)
        f.CALLBACKS['establish'](self.con,'00123456','Іваненко Іван Іванович','Google Sheets: ЮО','2026-12-15')
        self.con.commit()
        def forbidden(*args):raise AssertionError('Reader must not run NAZK callbacks')
        src=f.source(f.cells(D='Петренко Петро Петрович',I='2026-12-16T12:00:00+02:00'))
        result=f.apply(self.con,src,callbacks={**f.CALLBACKS,'refresh':forbidden,'reconcile':forbidden})
        self.assertEqual(result['errors'],0,result);self.assertEqual(result['manager_updates'],1)
        self.assertEqual(v.notice(self.con)['suppliers'],1)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM supplier_managers').fetchone()[0],2)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM operational_tasks').fetchone()[0],0)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM submission_nazk_controls').fetchone()[0],0)

    def test_notice_marker_rolls_back_with_supplier(self):
        f.seed(self.con);self.con.commit();before=self.profile()
        original=v.mark_reader_manager_change
        def fail_after_marker(con,code):
            original(con,code)
            raise RuntimeError('synthetic failure after actual durable-marker write')
        with patch.object(v,'mark_reader_manager_change',fail_after_marker):
            result=f.apply(self.con,f.source(f.cells(D='Петренко Петро Петрович',I='2026-12-16T12:00:00+02:00')))
        self.assertEqual(result['manager_updates'],0);self.assertEqual(result['errors'],1)
        self.assertFalse(v.notice(self.con)['required']);self.assertEqual(self.profile(),before)

if __name__=='__main__':
    try:unittest.main(verbosity=2)
    finally:f.cleanup()
