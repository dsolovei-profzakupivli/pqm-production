"""Residual B3 read projection: opaque history stays private and unchanged."""
import copy,json,sqlite3,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import operational_tasks as tasks


class HistoricalSourceProjection(unittest.TestCase):
    def test_arbitrary_source_values_are_replaced_whole_not_number_matched(self):
        for value in ("arbitrary private prose", "synthetic 2345678903", 42, True,
                      {"source":"3456789012","nested":["private"]},
                      ["4567890123",{"reason":"private"}], [], {}):
            with self.subTest(kind=type(value).__name__):
                original={"rnokpp_source":value,"nazk_check_id":123,
                          "nested":[{"RNOKPP_SOURCE":value,"safe":"keep"}]}
                before=copy.deepcopy(original)
                projected=tasks._public_source_context(original)
                self.assertEqual("Захищене джерело РНОКПП",projected["rnokpp_source"])
                self.assertEqual(projected["rnokpp_source"],projected["nested"][0]["RNOKPP_SOURCE"])
                self.assertEqual(before,original)

    def test_business_values_preserved_and_projection_idempotent(self):
        business={"source_type":"nazk","supplier_code":"10000001","person_name":"SYNTHETIC",
                  "nazk_check_id":123,"nazk_record_ids":["2345678903"],
                  "selected_nazk_record":"3456789012","selected_nazk_record_fingerprint":"fingerprint",
                  "rnokpp_unknown":True,"identity_review_required":False,
                  "active_application_ids":["4567890123"],"active_application_count":1,
                  "nested":{"values":[1,True,None,"business"]}}
        original={**business,"rnokpp_source":"operational_manual","_protected":{"reason":"private"}}
        projected=tasks._public_source_context(original)
        self.assertEqual(business,{key:projected[key] for key in business})
        self.assertNotIn("_protected",projected)
        self.assertEqual("Ручне уточнення УО",projected["rnokpp_source"])
        self.assertEqual(projected,tasks._public_source_context(projected))
        projected["nested"]["values"].append("changed")
        self.assertNotIn("changed",original["nested"]["values"])

    def test_nested_protected_keys_and_deep_values_fail_closed(self):
        tree={"items":[{"_PROTECTED":{"raw":"private"},"safe":2}]}
        self.assertEqual({"items":[{"safe":2}]},tasks._public_source_context(tree))
        for _ in range(40):tree={"next":tree}
        projected=tasks._public_source_context(tree)
        self.assertNotIn("private",json.dumps(projected))
        self.assertIn("null",json.dumps(projected))

    def test_private_reader_and_protected_audit_do_not_rewrite_history(self):
        con=sqlite3.connect(":memory:");self.addCleanup(con.close);con.row_factory=sqlite3.Row
        con.execute("CREATE TABLE operational_tasks(id TEXT,task_type TEXT,source_context TEXT)")
        raw=' {"rnokpp_source": {"private": "synthetic 2345678903"}, "nazk_check_id": 9} '
        con.execute("INSERT INTO operational_tasks VALUES ('nazk','nazk_check',?)",(raw,))
        con.execute("INSERT INTO operational_tasks VALUES ('other','warning_block',?)",(raw,))
        writes=con.total_changes
        original=tasks._raw_source_context(con,"nazk")
        self.assertEqual(json.loads(raw),original)
        self.assertEqual(original,tasks.identity_audit_source_context(con,"nazk"))
        self.assertEqual({},tasks.identity_audit_source_context(con,"other"))
        self.assertNotEqual(original,tasks._public_source_context(original))
        self.assertEqual(raw,con.execute("SELECT source_context FROM operational_tasks WHERE id='nazk'").fetchone()[0])
        self.assertEqual(writes,con.total_changes)
        with self.assertRaises(KeyError):tasks._raw_source_context(con,"missing")
        con.execute("UPDATE operational_tasks SET source_context='[]' WHERE id='nazk'")
        with self.assertRaises(ValueError):tasks._raw_source_context(con,"nazk")

    def test_fixed_source_labels_never_echo_free_text(self):
        self.assertEqual("",tasks._public_rnokpp_source(None))
        self.assertEqual("",tasks._public_rnokpp_source(""))
        self.assertEqual("Невідомо",tasks._public_rnokpp_source("operational_unknown"))
        for text in ("Ручне уточнення УО private", "operational_manual 2345678903", "source without digits"):
            self.assertEqual("Захищене джерело РНОКПП",tasks._public_rnokpp_source(text))


if __name__=="__main__":unittest.main(verbosity=2)
