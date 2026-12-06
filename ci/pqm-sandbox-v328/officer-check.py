"""Addressed officer ownership, protocol formation and transition regressions."""
import unittest
from unittest.mock import patch

import os
from pathlib import Path
import tempfile

import sandbox_runtime

fixture_directory = tempfile.TemporaryDirectory(prefix="pqm-officer-check-")
fixture_root = Path(fixture_directory.name)
os.environ.update(sandbox_runtime.POLICY, PQM_SANDBOX_LOCAL_FIXTURE="1",
                  PQM_DATA_DIR=str(fixture_root),
                  PQM_DB_PATH=str(fixture_root / "pqm_sandbox.sqlite3"))

import application_officers as officers
import formed_protocols
import reference_directories
import server
from validation.local_release_20260911 import test_formed_protocols as fixtures


class ProtocolOfficerUnificationTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.FormedProtocolTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        reference_directories.init_reference_tables(server.DB_PATH)
        self.a, self.b, self.c = "Олена СИНТЕТИЧНА", "Ірина ПРИКЛАДНА", "Анна ТЕСТОВА"
        with server.db() as con:
            for name in (self.a, self.b, self.c):
                con.execute("INSERT INTO authorized_officers(full_name,created_at,updated_at) VALUES(?,'now','now')",
                            (name,))
            con.execute("""INSERT INTO framework_service_directory
                (pretty_id,framework_id,responsible_officer,source,synced_at)
                VALUES('UA-F-TEST','f',?,'PQM','now')""", (self.a,))
            con.execute("INSERT INTO framework_officers(framework_id,officer,synced_at) VALUES('f',?,'now')", (self.b,))
            con.execute("UPDATE application_fields SET protocol_officer='',review_officer='' WHERE submission_id IN ('s0','s1','s2','s3')")
            con.execute("UPDATE application_fields SET protocol_decision='' WHERE submission_id='s1'")
            con.execute("UPDATE qualifications SET status='active' WHERE id='qs2'")
            con.execute("UPDATE qualifications SET status='unsuccessful' WHERE id='qs4'")
            con.execute("UPDATE application_fields SET protocol_officer=?,review_officer=? WHERE submission_id='s4'",
                        (self.c,self.b))
            con.execute("UPDATE application_fields SET protocol_officer=? WHERE submission_id='s3'", (self.b.lower(),))
            self.key = officers.protocol_card_keys(con)(self.a)

    def registry(self, **filters):
        return server.list_applications({name: [value] for name, value in filters.items()})["items"]

    def test_directory_is_only_default_and_empty_labels_share_one_key(self):
        rows = {row["id"]: row for row in self.registry()}
        self.assertEqual(rows["s0"]["effective_protocol_officer"], self.a)
        self.assertEqual(rows["s0"]["protocol_officer"], "")
        self.assertEqual(rows["s0"]["protocol_officer_source"], "framework")
        self.assertEqual(rows["s3"]["effective_protocol_officer"], self.b)
        self.assertEqual(rows["s3"]["protocol_officer_source"], "stored")
        self.assertEqual(rows["s4"]["effective_protocol_officer"], self.c)
        self.assertEqual(rows["s2"]["effective_protocol_officer"], "Не визначено")
        with server.db() as con:
            con.execute("UPDATE framework_service_directory SET responsible_officer='' WHERE framework_id='f'")
        self.assertEqual({"s0","s1","s2"}, {row["id"] for row in self.registry(protocol_card_officer_key="unassigned")})
        with server.db() as con:
            con.execute("DELETE FROM framework_service_directory WHERE framework_id='f'")
        self.assertEqual({"s0","s1","s2"}, {row["id"] for row in self.registry(officer="__unassigned__")})

    def test_exact_selection_pending_progress_and_review_are_independent(self):
        self.assertEqual({"s0","s1"}, {row["id"] for row in self.registry(protocol_card_officer_key=self.key, officer=self.c)})
        query = {"protocol_card_officer_key": [self.key], "protocol_decision":["__empty__"]}
        self.assertEqual(["s1"], [row["id"] for row in server.application_selection(query)["items"]])
        with server.db() as con:
            counts = server.work_queue_application_statistics(con, {}, review_progress=True, group_by="protocol_officer")
            row = next(group for group in counts if group["protocol_card_officer_key"] == self.key)
            self.assertEqual((2,1,1), (row["total"],row["reviewed"],row["pending"]))
            review = server.work_queue_application_statistics(con, {}, review_progress=True, group_by="review_officer")
            self.assertEqual(7,sum(group["reviewed"] for group in review))
            self.assertEqual(0,sum(group["pending"] for group in review))
        self.assertEqual(["s4"], [row["id"] for row in self.registry(review_officer=self.b)])
        self.assertNotIn("s1", {row["id"] for row in self.registry(review_officer="__unassigned__")})

    def test_roster_ambiguity_and_unicode_are_safe(self):
        with server.db() as con:
            self.assertEqual(officers.protocol_card_keys(con)(self.a.lower()), self.key)
            self.assertEqual(server.resolve_protocol_officer_assignment(con, " "+self.a.lower()+"  "), self.a)
            con.execute("INSERT INTO authorized_officers(full_name,created_at,updated_at) VALUES(?,'now','now')",
                        (self.a.lower(),))
            key = officers.protocol_card_keys(con)
            self.assertNotEqual(key(self.a),key(self.a.lower()))
            self.assertIsNone(key(self.a,legacy_label=True))
            self.assertIsNone(server.resolve_protocol_officer_assignment(con,self.a))

    def test_generation_uses_live_owner_and_status_transition_preserves_snapshot(self):
        payload = {"protocol_number":"100", "submission_ids":["s0"]}
        self.assertTrue(server.protocol_readiness(payload)["ready"])
        with patch.object(server, "build_protocol_docx", side_effect=self._build):
            generated = server.generate_protocol(payload)
        with server.db() as con:
            snapshot = formed_protocols.detail(con,generated["protocol_id"])
            self.assertEqual(self.a,snapshot["officer"])
            self.assertEqual("",con.execute("SELECT protocol_officer FROM application_fields WHERE submission_id='s0'").fetchone()[0])
            con.execute("UPDATE framework_service_directory SET responsible_officer=? WHERE framework_id='f'", (self.b,))
            # A status resync of a historical final row must not infer an owner.
            server.freeze_protocol_officer(con,"s2","qs2")
            server.freeze_protocol_officer(con,"s0","qs0")
            con.execute("UPDATE qualifications SET status='active' WHERE id='qs0'")
            self.assertEqual(snapshot,formed_protocols.detail(con,generated["protocol_id"]))
        rows = {row["id"]:row for row in self.registry()}
        self.assertEqual(self.a,rows["s0"]["effective_protocol_officer"])
        self.assertEqual(self.b,rows["s1"]["effective_protocol_officer"])
        self.assertEqual("Не визначено",rows["s2"]["effective_protocol_officer"])

    def test_concurrent_directory_change_blocks_generation(self):
        readiness = server.protocol_readiness

        def change_after_readiness(payload):
            prepared = readiness(payload)
            with server.db() as con:
                con.execute("UPDATE framework_service_directory SET responsible_officer=? WHERE framework_id='f'", (self.b,))
            return prepared

        with patch.object(server,"protocol_readiness",side_effect=change_after_readiness):
            with self.assertRaisesRegex(ValueError,"УО протоколу змінилася"):
                server.generate_protocol({"protocol_number":"100","submission_ids":["s0"]})

    def test_sync_freezes_only_an_existing_pending_application(self):
        batches = {
            "submissions": [[
                {"id":"fresh-closed","qualificationID":"fresh-closed-q","datePublished":"2026-09-05"},
                {"id":"fresh-pending","qualificationID":"fresh-pending-q","datePublished":"2026-09-05"},
            ]],
            "qualifications": [[
                {"id":"qs1","submissionID":"s1","status":"active"},
                {"id":"fresh-closed-q","submissionID":"fresh-closed","status":"active"},
                {"id":"fresh-pending-q","submissionID":"fresh-pending","status":"pending"},
            ]],
        }
        with (patch.object(server, "save_framework", return_value=True),
              patch.object(server, "scoped_pages", side_effect=lambda _id, resource, _cursor: batches[resource]),
              patch.object(server, "enqueue_contract_experience_search")):
            server.sync_one_framework("f", {"prettyID":"UA-F-TEST"})
            server.sync_one_framework("f", {"prettyID":"UA-F-TEST"})
        with server.db() as con:
            stored = dict(con.execute("""SELECT submission_id,protocol_officer FROM application_fields
                WHERE submission_id IN ('s1','fresh-closed','fresh-pending')"""))
            self.assertEqual(stored, {"s1":self.a,"fresh-closed":"","fresh-pending":""})
            con.execute("UPDATE framework_service_directory SET responsible_officer=? WHERE framework_id='f'",(self.b,))
            self.assertEqual(officers.effective_officer(con,"s1"),self.a)
            self.assertEqual(officers.effective_officer(con,"fresh-pending"),self.b)
            self.assertEqual(officers.effective_officer(con,"fresh-closed"),"Не визначено")

    @staticmethod
    def _build(payload, path):
        path.parent.mkdir(parents=True)
        path.write_bytes(payload["officer"].encode())


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        fixture_directory.cleanup()
