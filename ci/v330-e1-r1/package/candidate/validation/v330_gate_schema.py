"""Real initialized schema, current marker DDL and existing-row preservation."""
import hashlib,json,sqlite3,unittest
import v330_fixture as f
import nazk_v33 as v
class Schema(unittest.TestCase):
    def test_repeated_schema_preserves_existing_rows_and_foreign_keys(self):
        con=f.memory()
        try:
            f.seed(con);con.commit()
            def digest():
                tables=[r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
                return {n:hashlib.sha256(json.dumps([list(r) for r in con.execute('SELECT * FROM "'+n+'"')],default=str).encode()).hexdigest() for n in tables}
            before=digest();v.schema(con);con.commit();v.schema(con);con.commit()
            self.assertEqual(before,digest());self.assertEqual(list(con.execute('PRAGMA foreign_key_check')),[])
        finally:con.close()
    def test_schema_aware_manual_fixture_uses_real_marker_definition(self):
        import types
        from validation.v330_gate_fixtures import manual_schema_setup
        case=types.SimpleNamespace(con=sqlite3.connect(':memory:'))
        try:
            manual_schema_setup(lambda self:None)(case)
            v.mark_reader_manager_change(case.con,'00123456');self.assertEqual(v.notice(case.con)['suppliers'],1)
            snap=v.notice_snapshot(case.con);v.acknowledge_notice(case.con,snap);self.assertFalse(v.notice(case.con)['required'])
        finally:case.con.close()
