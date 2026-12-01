"""Focused synthetic regressions for Sandbox V31.2; no external services."""
import json
import os
import copy
import csv
from io import StringIO
import time
import tracemalloc
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import urllib.error
import urllib.request
import unittest
from unittest.mock import patch
from io import BytesIO
from http.server import ThreadingHTTPServer
import auth_access

ROOT = Path(__file__).resolve().parents[2]
V311 = ROOT / "validation" / "v31_1"
sys.path.insert(0, str(V311))
from fixtures import server, sync, reset, supplier, row, snapshot, DATA
import sandbox_edr_review


class V312SyncTests(unittest.TestCase):
    def setUp(self):
        self.con = reset()
        self.addCleanup(self.con.close)
        self.enterContext(patch.object(server, "SANDBOX_MODE", True))

    def plan(self, source):
        return sync.build_preview(self.con, source, sandbox_mode=True)

    def test_current_admission_filter_and_manager_fallback_use_linked_qualification(self):
        code = "30067771"
        supplier(self.con, code, active=True, checked="2026-09-03T10:00:00+03:00", manager="")
        self.con.execute("UPDATE submissions SET date_published='2026-09-05' WHERE id=?", ("s-" + code,))
        self.con.execute("UPDATE qualifications SET decision_date='2026-09-06T10:00:00+03:00' WHERE id=?", ("q-" + code,))
        self.con.execute("UPDATE application_fields SET protocol_decision='admit',protocol_date='2026-09-06',manager_name=? WHERE submission_id=?",
                         ("КЕРІВНИК ІЗ ЗАЯВКИ", "s-" + code))
        self.con.execute("INSERT INTO supplier_registry_summary(supplier_code,supplier_name,active_count,qualifications_count,refreshed_at) VALUES(?,?,1,1,'fixture')", (code, "ПРИКЛАД"))
        self.con.commit()
        with patch.object(server, "db", return_value=nullcontext(self.con)):
            self.assertEqual(server.list_qualified_suppliers({
                "admission_from": ["2026-09-01"], "admission_to": ["2026-09-10"]})["total"], 1)
            self.assertEqual(server.list_qualified_suppliers({"admission_from": ["2026-09-07"]})["total"], 0)
            rows = server.build_supplier_edr_export_rows("ЮО", today=__import__("datetime").date(2026, 9, 15),
                filters={"supplier_codes": {code}, "selected_mode": True})
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["Старий ПІБ Керівника"], "КЕРІВНИК ІЗ ЗАЯВКИ")
            self.con.execute("DELETE FROM qualifications WHERE id=?", ("q-" + code,))
            self.con.commit()
            self.assertEqual(server.list_qualified_suppliers({
                "admission_from": ["2026-09-01"], "admission_to": ["2026-09-10"]})["total"], 0)

    def apply(self, source):
        self.con.commit()
        return sync.apply(self.con, source, source["source_fingerprint"], confirmed=True,
            actor="synthetic-v312", synced_at="2026-11-30T12:00:00+02:00", sandbox_mode=True)

    def test_same_day_precision_gate_and_calendar_date_priority(self):
        gate = sync.incoming_verification_gate
        self.assertEqual(gate("2026-12-01", "2026-11-30T23:59:59.999999+02:00",
                              require_time=True, incoming_precision="day", current_precision="instant"),
                         {"accepted": True, "reason": "newer"})
        self.assertEqual(gate("2026-11-30T23:59:59.999999+02:00", "2026-12-01",
                              require_time=True, incoming_precision="instant", current_precision="day"),
                         {"accepted": False, "reason": "older"})
        self.assertEqual(gate("2026-11-30", "2026-11-30", require_time=True,
                              incoming_precision="day", current_precision="day"),
                         {"accepted": False, "reason": "equal"})
        self.assertEqual(gate("2026-11-30T15:27:22+02:00", "2026-11-30",
                              require_time=True, incoming_precision="instant", current_precision="day"),
                         {"accepted": False, "reason": "same_day_precision_mismatch"})
        self.assertEqual(gate("2026-11-30T15:27:23.000001+02:00",
                              "2026-11-30T15:27:22.999999+02:00", require_time=True,
                              incoming_precision="instant", current_precision="instant"),
                         {"accepted": True, "reason": "newer"})
        serial = 46307 + (17*3600 + 3*60 + 19.123456) / 86400
        self.assertEqual(sync.google_verification_timestamp(serial),
                         "2026-10-12T17:03:19.123456+03:00")

    def test_kudryavtseva_newer_google_status_and_check_update_together(self):
        supplier(self.con, "3205012609", active=True, status="Неактуально",
                 checked="2026-11-26T17:38:03+02:00", decision="admit")
        self.con.commit()
        source = snapshot(row("3205012609", status="Зареєстровано",
                              checked="2026-11-30T08:51:48+02:00"))
        preview = self.plan(source)
        item = preview["items"][0]
        self.assertEqual(item["current_profile"]["edr_status"], "Неактуально")
        self.assertEqual(item["incoming"]["edr_status"], "Зареєстровано")
        self.assertIn("edr_status", item["write_fields"])
        self.assertIn("edr_checked_at", item["write_fields"])
        self.assertNotIn("same_timestamp_verification_conflict", item["conflicts"])
        applied = self.apply(source)
        stored = self.con.execute("SELECT edr_status,edr_checked_at FROM supplier_edr_profiles WHERE supplier_code=?",
                                  ("3205012609",)).fetchone()
        self.assertEqual(tuple(stored), ("Зареєстровано", "2026-11-30T08:51:48+02:00"))
        event = self.con.execute("SELECT snapshot_json FROM supplier_edr_verification_events WHERE event_type='google_clarity'").fetchone()
        self.assertEqual(json.loads(event[0])["edr_status"], "Зареєстровано")
        self.assertEqual(applied["updated_profiles"], 1)
        self.assertEqual(self.plan(source)["summary"]["available_changes"], 0)

    def test_equal_timestamp_different_factual_status_conflicts(self):
        supplier(self.con, "3205012609", active=True, status="Неактуально",
                 checked="2026-11-16T08:50:30+02:00", decision="admit")
        self.con.execute("""INSERT INTO supplier_edr_verification_events
          (supplier_code,event_type,occurred_at,officer,source,source_submission_id,source_sheet,source_row,
           changed_fields,snapshot_hash,snapshot_json,created_at)
          VALUES('3205012609','google_clarity','2026-11-16T08:50:30+02:00','УО','fixture','','ЮО',2,
           '[\"edr_status\"]','status-proof','{\"edr_status\":\"Зареєстровано\"}','fixture')""")
        self.con.commit()
        preview = self.plan(snapshot(row("3205012609", status="Зареєстровано",
                                         checked="2026-11-16T08:50:30+02:00")))
        item = preview["items"][0]
        self.assertIn("same_timestamp_verification_conflict", item["conflicts"])
        self.assertNotIn("edr_status", item["write_fields"])

    def test_same_day_precision_mismatch_conflicts_without_comparing_clock(self):
        supplier(self.con, "41988862", active=True, status="Неактуально",
                 checked="2026-11-30", officer="Дмитро САВВА")
        self.con.commit()
        item = self.plan(snapshot(row("41988862", status="Зареєстровано",
            checked="2026-11-30T15:27:22+02:00", officer="Тетяна ФЕДЧЕНКО")))['items'][0]
        self.assertEqual(item["datetime_gate"]["reason"], "same_day_precision_mismatch")
        self.assertIn("same_day_verification_precision_conflict", item["conflicts"])
        self.assertNotIn("edr_status", item["write_fields"])
        self.assertNotIn("edr_checked_at", item["write_fields"])

    def test_same_day_date_only_same_result_is_noop(self):
        supplier(self.con, "41988863", active=True, status="Зареєстровано",
                 checked="2026-11-30", officer="Дмитро САВВА")
        self.con.commit()
        item = self.plan(snapshot(row("41988863", status="Зареєстровано",
            checked="2026-11-30", officer="Дмитро САВВА")))['items'][0]
        self.assertEqual(item["datetime_gate"]["reason"], "equal")
        self.assertNotIn("same_timestamp_verification_conflict", item["conflicts"])
        self.assertNotIn("edr_status", item["write_fields"])
        self.assertNotIn("edr_checked_at", item["write_fields"])
        changed = self.plan(snapshot(row("41988863", status="Припинено",
            checked="2026-11-30", officer="Дмитро САВВА")))['items'][0]
        self.assertEqual(changed["datetime_gate"]["reason"], "equal")
        self.assertIn("same_timestamp_verification_conflict", changed["conflicts"])
        self.assertNotIn("edr_status", changed["write_fields"])

    def test_inactive_supplier_projection_preserves_expected_not_current_logic(self):
        cases = (("3251306651", "Припинено"), ("3147105173", "Зареєстровано"))
        for code, factual in cases:
            with self.subTest(code=code):
                supplier(self.con, code, active=False, status=factual,
                         checked="2026-11-16T08:50:30+02:00")
                preview = self.plan(snapshot(row(code, status=factual,
                    checked="2026-11-16T08:50:30+02:00")))
                item = preview["items"][0]
                self.assertEqual(item["current_table_values"]["edr_status"], "Неактуально")
                self.assertIn("same_timestamp_verification_conflict", item["conflicts"])
                self.assertNotIn("edr_status", item["write_fields"])

    def test_newer_manual_status_and_check_remain_protected(self):
        supplier(self.con, "3205012609", active=True, status="Неактуально",
                 checked="2026-11-16T08:50:30+02:00")
        self.con.execute("""INSERT INTO supplier_edr_verification_events
          (supplier_code,event_type,occurred_at,officer,source,source_submission_id,source_sheet,source_row,
           changed_fields,snapshot_hash,snapshot_json,created_at)
          VALUES('3205012609','manual_edr','2026-11-28T10:00:00+02:00','УО','manual','','',0,
           '[\"edr_status\"]','manual-proof','{\"edr_status\":\"Зареєстровано\"}','fixture')""")
        self.con.commit()
        item = self.plan(snapshot(row("3205012609", status="Припинено",
                                      checked="2026-11-27T10:00:00+02:00")))["items"][0]
        self.assertEqual(item["datetime_gate"]["reason"], "older")
        self.assertNotIn("edr_status", item["write_fields"])
        self.assertNotIn("edr_checked_at", item["write_fields"])

    def test_stale_pending_qualification_pointer_resolves_confirmed_active_same_submission(self):
        import edr_monitoring_projection
        import supplier_classification
        code = "41988870"
        submission, active_q = "s-" + code, "q-" + code
        supplier(self.con, code, active=True, decision="admit")
        self.con.execute("UPDATE application_fields SET protocol_date=?,protocol_officer=? WHERE submission_id=?",
            ("2026-11-30T15:27:22.923740+02:00", "Підтверджена УО", submission))
        self.con.execute("UPDATE qualifications SET decision_date=? WHERE id=?",
            ("2026-11-30T15:27:22.923740+02:00", active_q))
        pending_q = "q-stale-pending-pointer"
        framework = "f-" + code
        self.con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) "
            "VALUES(?,?,'','pending','2026-12-01T12:00:00+02:00','{}','fixture')",
            (pending_q, framework))
        self.con.execute("UPDATE submissions SET qualification_id=? WHERE id=?", (pending_q, submission))
        self.con.commit()

        self.assertIn(code, sync._eligible_codes(self.con))
        self.assertEqual(sync._latest_application_names(self.con)[code], "ПРИКЛАД")
        classification = supplier_classification.build_index(
            self.con, qualification_statuses=("active", "unsuccessful"))[code]
        self.assertEqual(classification["classification_status"], "resolved")
        verification = sync.current_verification_projections(self.con, {code})[code]
        self.assertEqual(verification["verification_date"], "2026-11-30T15:27:22.92374+02:00")
        self.assertEqual(verification["verification_officer"], "Підтверджена УО")
        self.assertEqual(verification["verification_event_type"], "admission")
        row = {item["supplier_code"]: item for item in edr_monitoring_projection.build(self.con)["rows"]}[code]
        self.assertEqual(row["latest_application_date"], "2026-10-22")
        self.assertEqual(row["verification_date"], verification["verification_date"])
        self.assertEqual(row["verification_officer"], "Підтверджена УО")
        old_cache = dict(server.EDR_MONITORING_CACHE)
        try:
            server.EDR_MONITORING_CACHE.update(fingerprint=None, rows=[])
            with patch.object(server, "db", side_effect=lambda: nullcontext(self.con)), \
                 patch.object(server, "_edr_monitoring_revision", return_value="stale-qualification-pointer"):
                page_result = server.list_edr_monitoring({"page":["1"],"size":["100"],
                    "sort":["supplier_code"],"direction":["asc"]})
        finally:
            server.EDR_MONITORING_CACHE.update(old_cache)
        page = {item["supplier_code"]: item for item in page_result["items"]}[code]
        self.assertEqual((page["latest_application_date"],page["verification_date"],page["verification_officer"]),
                         (row["latest_application_date"],row["verification_date"],row["verification_officer"]))
        with patch.object(server, "db", side_effect=lambda: nullcontext(self.con)), \
             patch.object(server, "_edr_monitoring_rows", return_value=[row]):
            exported = list(csv.DictReader(StringIO(server.edr_monitoring_export_csv({code}).decode("utf-8-sig"))))
        self.assertEqual(len(exported), 1)
        self.assertEqual(exported[0]["Дата останньої заявки"], page["latest_application_date"])
        self.assertEqual(exported[0]["Фактична дата перевірки ЄДР"], "2026-11-30 15:27:22.92374+02:00")

        # A direct pointer to a qualification owned by another submission is
        # not allowed to supply this row's status or identity.
        other_code = "41988871"
        other_submission, other_q = "s-" + other_code, "q-" + other_code
        supplier(self.con, other_code, active=True)
        target_code = "41988872"
        target_framework = "f-" + target_code
        self.con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) "
            "VALUES(?,?,?,'44530000-4','active','{}','fixture')",
            (target_framework, target_framework, "Cross-submission pointer"))
        self.con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) "
            "VALUES(?,?,?,'MUST NOT LEAK','2026-11-30',?,'{}','fixture')",
            ("s-" + target_code, target_framework, target_code, other_q))
        self.con.commit()
        eligible = sync._eligible_codes(self.con)
        names = sync._latest_application_names(self.con)
        self.assertIn(code, eligible)  # The native linked active_q still wins.
        self.assertNotIn(target_code, eligible)
        self.assertNotIn(target_code, names)

        # A legacy orphan pointer shared by two submissions is ambiguous and
        # must not establish either supplier's decided-only source.
        ambiguous_q = "q-ambiguous-legacy"
        self.con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) "
            "VALUES(?,?,'','active','2026-12-01T00:00:00+02:00','{}','fixture')",
            (ambiguous_q, target_framework))
        ambiguous_codes = ("41988873", "41988874")
        for ambiguous_code in ambiguous_codes:
            fw = "f-" + ambiguous_code
            self.con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) "
                "VALUES(?,?,?,'44530000-4','active','{}','fixture')", (fw, fw, "Ambiguous pointer"))
            self.con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) "
                "VALUES(?,?,?,'AMBIGUOUS','2026-11-30',?,'{}','fixture')",
                ("s-" + ambiguous_code, fw, ambiguous_code, ambiguous_q))
        self.con.commit()
        eligible = sync._eligible_codes(self.con)
        names = sync._latest_application_names(self.con)
        for ambiguous_code in ambiguous_codes:
            self.assertNotIn(ambiguous_code, eligible)
            self.assertNotIn(ambiguous_code, names)

    def test_direct_qualification_suppresses_stale_legacy_status_pointers(self):
        import qualification_resolution

        cases = (
            ("41988875", "active", "pending", "admit", True),
            ("41988876", "pending", "active", "admit", False),
            ("41988877", "unsuccessful", "active", "reject", True),
        )
        for code, direct_status, legacy_status, decision, eligible in cases:
            with self.subTest(code=code):
                supplier(self.con, code, active=True, decision=decision,
                         status="Зареєстровано", checked="2026-11-20T09:00:00+02:00",
                         officer="Профільна УО")
                submission, framework = "s-" + code, "f-" + code
                self.con.execute("UPDATE qualifications SET status=? WHERE id=?",
                                 (direct_status, "q-" + code))
                legacy_id = "q-legacy-" + code
                self.con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) "
                    "VALUES(?,?,'',?,'2026-12-01T15:00:00+02:00','{}','fixture')",
                    (legacy_id, framework, legacy_status))
                self.con.execute("UPDATE submissions SET qualification_id=? WHERE id=?",
                                 (legacy_id, submission))
                self.con.commit()
                qid_sql = qualification_resolution.qualification_id_expression(con=self.con)
                resolved = self.con.execute(
                    f"SELECT q.id,q.status FROM submissions s JOIN qualifications q ON q.id={qid_sql} WHERE s.id=?",
                    (submission,)).fetchone()
                self.assertEqual(tuple(resolved), ("q-" + code, direct_status))
                self.assertEqual(code in sync._eligible_codes(self.con), eligible)

    def test_valid_legacy_pointer_is_fallback_when_no_direct_link_exists(self):
        import qualification_resolution

        code = "41988878"
        supplier(self.con, code, active=True, decision="admit")
        submission, legacy_id = "s-" + code, "q-legacy-" + code
        self.con.execute("UPDATE qualifications SET id=?,submission_id='',status='active' WHERE id=?",
                         (legacy_id, "q-" + code))
        self.con.execute("UPDATE submissions SET qualification_id=? WHERE id=?", (legacy_id, submission))
        self.con.commit()
        qid_sql = qualification_resolution.qualification_id_expression(con=self.con)
        resolved = self.con.execute(
            f"SELECT q.id,q.status FROM submissions s JOIN qualifications q ON q.id={qid_sql} WHERE s.id=?",
            (submission,)).fetchone()
        self.assertEqual(tuple(resolved), (legacy_id, "active"))
        self.assertIn(code, sync._eligible_codes(self.con))

    def test_pending_internal_admit_with_stale_active_pointer_has_no_admission_verification(self):
        code = "41988879"
        supplier(self.con, code, active=True, decision="admit", status="Зареєстровано",
                 checked="2026-11-20T09:00:00+02:00", officer="Профільна УО")
        submission, framework = "s-" + code, "f-" + code
        self.con.execute("UPDATE qualifications SET status='pending' WHERE id=?", ("q-" + code,))
        self.con.execute("UPDATE application_fields SET protocol_date=?,protocol_officer=? WHERE submission_id=?",
            ("2026-12-01T15:00:00+02:00", "УО pending", submission))
        legacy_id = "q-legacy-" + code
        self.con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) "
            "VALUES(?,?,'','active','2026-12-01T15:00:00+02:00','{}','fixture')",
            (legacy_id, framework))
        self.con.execute("UPDATE submissions SET qualification_id=? WHERE id=?", (legacy_id, submission))
        self.con.commit()

        self.assertNotIn(code, sync._eligible_codes(self.con))
        projected = sync.current_verification_projections(self.con, {code})[code]
        self.assertEqual(projected["verification_date"], "2026-11-20T09:00:00.000+02:00")
        self.assertEqual(projected["verification_officer"], "Профільна УО")
        self.assertNotEqual(projected["verification_event_type"], "admission")

    def test_conflicting_edr_names_are_field_scoped_and_follow_date_precision(self):
        cases = (
            ("exact-equal", "2026-11-30T08:51:48+02:00", "2026-11-30T08:51:48+02:00", "blocked"),
            ("day-equal", "2026-11-30", "2026-11-30", "blocked"),
            ("mixed-day", "2026-11-30", "2026-11-30T08:51:48+02:00", "blocked"),
            ("google-newer-date", "2026-11-29T23:59:59+02:00", "2026-11-30", "available"),
            ("google-older-date", "2026-12-01", "2026-11-30T08:51:48+02:00", "skipped"),
        )
        for index, (label, current_date, incoming_date, expected) in enumerate(cases, 1):
            code = f"419889{index:02d}"
            supplier(self.con, code, active=True, status="Зареєстровано", checked=current_date,
                     name="Поточна повна назва")
            self.con.execute("UPDATE supplier_edr_profiles SET short_name='Поточна коротка назва' WHERE supplier_code=?", (code,))
            self.con.commit()
            preview = self.plan(snapshot(row(code, name="Нова повна назва", short="Нова коротка назва",
                                              checked=incoming_date, officer="Тестова Уо SANDBOX")))
            item = preview["items"][0]
            self.assertEqual(item["name_field_decisions"]["full_name"]["verdict"], expected, label)
            self.assertEqual(item["name_field_decisions"]["short_name"]["verdict"], expected, label)
            if expected == "blocked":
                self.assertEqual(set(item["field_conflicts"]), {"full_name", "short_name"}, label)
                details = sandbox_edr_review.details(preview)
                name_details = [d for d in details if d["field"] in {"full_name", "short_name"}]
                self.assertEqual({d["action"] for d in name_details}, {"blocked"}, label)
                self.assertEqual({d["current_pqm_value"] for d in name_details},
                                 {"Поточна повна назва", "Поточна коротка назва"}, label)
                self.assertEqual({d["google_value"] for d in name_details},
                                 {"Нова повна назва", "Нова коротка назва"}, label)
                self.assertEqual(preview["summary"]["conflicts_unique_suppliers"], 1)
                self.assertEqual(preview["summary"]["ready_to_apply"], 0, label)
                cards = server.supplier_edr_review_cards(preview, details)
                self.assertEqual(len(cards), 1, label)
                self.assertEqual(cards[0]["bucket"], "conflict", label)
                self.assertFalse(cards[0]["business_changed"], label)
                from openpyxl import load_workbook
                workbook = load_workbook(BytesIO(server.supplier_edr_conflict_xlsx(preview)), read_only=True)
                sheet = workbook["Конфлікти Preview"]
                exported = {(sheet.cell(row, 5).value, sheet.cell(row, 6).value,
                             sheet.cell(row, 7).value) for row in range(2, sheet.max_row + 1)}
                self.assertTrue({
                    ("Повна назва з ЄДР", "Поточна повна назва", "Нова повна назва"),
                    ("Скорочена назва з ЄДР", "Поточна коротка назва", "Нова коротка назва"),
                }.issubset(exported), (label, exported))
                workbook.close()
            elif expected == "available":
                self.assertIn("full_name", item["write_fields"], label)
                self.assertIn("short_name", item["write_fields"], label)
            else:
                self.assertNotIn("full_name", item["write_fields"], label)
                self.assertNotIn("short_name", item["write_fields"], label)

    def test_blank_edr_names_fill_without_check_date_or_new_verification_event(self):
        code = "41988920"
        supplier(self.con, code, active=True, status="Зареєстровано",
                 checked="2026-11-29T16:30:00+02:00", officer="Наявна УО", name="")
        self.con.execute("UPDATE supplier_edr_profiles SET full_name='',short_name='' WHERE supplier_code=?", (code,))
        self.con.commit()
        source = snapshot(row(code, name="Нова повна назва", short="Нова коротка назва", checked=""))
        preview = self.plan(source)
        plan = preview["items"][0]
        self.assertEqual(plan["datetime_gate"]["reason"], "incoming_blank")
        self.assertEqual(set(plan["name_fill_fields"]), {"full_name", "short_name"})
        self.assertTrue({"full_name", "short_name"}.issubset(plan["write_fields"]))
        self.assertFalse(plan["verification_event_change"])
        self.assertEqual(preview["summary"]["ready_to_apply"], 1)
        self.assertEqual(preview["summary"]["business_change_suppliers"], 1)
        self.assertEqual(preview["summary"]["planned_business_field_changes"], 2)
        cards = server.supplier_edr_review_cards(preview, sandbox_edr_review.details(preview))
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["bucket"], "business_changes")
        self.assertTrue(cards[0]["business_changed"])
        self.assertFalse(cards[0]["conflicts"])
        event_count = self.con.execute("SELECT COUNT(*) FROM supplier_edr_verification_events").fetchone()[0]
        self.apply(source)
        saved = self.con.execute("SELECT full_name,short_name,edr_checked_at,edr_officer FROM supplier_edr_profiles WHERE supplier_code=?",
                                 (code,)).fetchone()
        self.assertEqual(tuple(saved), ("Нова повна назва", "Нова коротка назва",
                                        "2026-11-29T16:30:00+02:00", "Наявна УО"))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM supplier_edr_verification_events").fetchone()[0], event_count)
        repeated = self.plan(source)
        self.assertEqual(repeated["summary"]["available_changes"], 0)

    def test_blank_name_can_fill_while_other_name_conflicts_and_only_conflict_field_is_preserved(self):
        code = "41988921"
        checked = "2026-11-30T08:51:48+02:00"
        supplier(self.con, code, active=True, status="Зареєстровано", checked=checked,
                 name="Поточна назва")
        self.con.execute("UPDATE supplier_edr_profiles SET full_name='',short_name='Поточна коротка' WHERE supplier_code=?",
                         (code,))
        self.con.commit()
        source = snapshot(row(code, name="Заповнена назва", short="Конфліктна назва", checked=checked))
        preview = self.plan(source)
        plan = preview["items"][0]
        self.assertEqual(plan["field_conflicts"], {"short_name":"same_timestamp_name_conflict"})
        self.assertIn("full_name", plan["write_fields"])
        self.assertNotIn("short_name", plan["write_fields"])
        self.assertTrue(sync._conflicts_are_name_scoped(preview))
        stats = preview["summary"]
        self.assertEqual(stats["conflicts_unique_suppliers"], 1)
        self.assertEqual(stats["ready_to_apply"], 1)
        self.assertEqual(stats["ready_with_changes"], 1)
        self.assertEqual(stats["business_change_suppliers"], 1)
        self.assertEqual(stats["planned_business_field_changes"], 1)
        details = sandbox_edr_review.details(preview)
        card = server.supplier_edr_review_cards(preview, details)[0]
        self.assertTrue(card["ready_to_apply"])
        self.assertTrue(card["business_changed"])
        self.assertEqual(card["field_conflicts"], {"short_name": "same_timestamp_name_conflict"})
        self.assertEqual({change["field"] for change in card["changes"] if change["action"] == "update"},
                         {"full_name"})
        self.apply(source)
        saved = self.con.execute("SELECT full_name,short_name FROM supplier_edr_profiles WHERE supplier_code=?", (code,)).fetchone()
        self.assertEqual(tuple(saved), ("Заповнена назва", "Поточна коротка"))
        self.assertEqual(self.plan(source)["summary"]["available_changes"], 0)

    def test_unique_supplier_stats_and_apply_results(self):
        supplier(self.con, "00000001", active=True, profile=False)
        supplier(self.con, "00000002", active=True, status="Зареєстровано")
        source = snapshot(row("00000001", name="НОВА ПОВНА НАЗВА"),
                          row("00000002", checked="2026-11-30T08:51:48+02:00"))
        preview = self.plan(source)
        stats = preview["summary"]
        self.assertEqual(stats["ready_to_apply"], stats["ready_with_changes"] + stats["ready_unchanged"])
        self.assertEqual(stats["first_google_suppliers"], 1)
        self.assertEqual(stats["verification_only_suppliers"], 1)
        self.assertEqual(stats["business_change_suppliers"], 1)
        self.assertEqual(stats["planned_business_field_changes"], 3)
        self.assertEqual(stats["technical_receipt_suppliers"], 2)
        result = self.apply(source)
        self.assertEqual(result["processed"], 2)
        self.assertEqual(len(result["supplier_results"]), 2)
        self.assertEqual({item["actual_result"] for item in result["supplier_results"]}, {"inserted", "updated"})

    def test_review_cards_keep_factual_and_projected_status_without_persisting_cards(self):
        supplier(self.con, "3205012609", active=True, status="Неактуально",
                 checked="2026-11-26T17:38:03+02:00", decision="admit")
        self.con.execute("UPDATE application_fields SET protocol_date='2026-11-27T10:00:00+02:00',protocol_officer='Тестова УО SANDBOX'")
        self.con.commit()
        preview = self.plan(snapshot(row("3205012609", status="Зареєстровано",
                                         checked="2026-11-30T08:51:48+02:00")))
        details = sandbox_edr_review.details(preview)
        cards = server.supplier_edr_review_cards(preview, details)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["pqm_status"], "Неактуально")
        self.assertEqual(cards[0]["pqm_factual_status"], "Неактуально")
        self.assertEqual(cards[0]["google_status"], "Зареєстровано")
        self.assertTrue(any(change["field"] == "edr_status" for change in cards[0]["changes"]))
        self.assertNotIn("suppliers", preview.get("details_json", {}))

    def test_duplicate_conflicts_are_one_supplier_card(self):
        supplier(self.con, "00000077", active=True)
        self.con.commit()
        source = snapshot(row("00000077", name="FIRST"), row("00000077", name="SECOND"))
        preview = self.plan(source)
        cards = server.supplier_edr_review_cards(preview, sandbox_edr_review.details(preview))
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0]["supplier_code"], "00000077")
        self.assertEqual(len(cards[0]["source_rows"]), 2)
        self.assertTrue(cards[0]["conflicts"])

    def test_worker_persists_only_compact_counts_and_reports_actual_saved_categories(self):
        supplier(self.con, "00000001", active=True, profile=False)
        supplier(self.con, "00000002", active=True, status="Зареєстровано")
        self.con.commit()
        source = snapshot(row("00000001", name="НОВА ПОВНА НАЗВА"),
                          row("00000002", checked="2026-11-30T08:51:48+02:00"))
        prior_status = dict(server.SUPPLIER_EDR_SYNC_STATE)
        try:
            server.SUPPLIER_EDR_SYNC_STATE.update(running=False, _started_monotonic=0)
            with patch.object(server, "supplier_edr_source_snapshot", return_value=source):
                server.supplier_edr_sync_worker(source["source_fingerprint"], "synthetic-v312",
                    sync.preview_state_digest(self.plan(source)), expected_total=2)
            state = server.SUPPLIER_EDR_SYNC_STATE
            summary = state["last_result_summary"]
            self.assertEqual(state["last_result"], "completed", state.get("error"))
            self.assertEqual(summary["comparison"][0]["planned"], 1)
            self.assertEqual(summary["comparison"][0]["actual"], 1)
            self.assertEqual(summary["actual"]["verification_only_suppliers"], 1)
            self.assertEqual(len(state["last_supplier_results"]), 2)
            log = self.con.execute("SELECT details_json FROM supplier_edr_sync_log ORDER BY id DESC LIMIT 1").fetchone()
            persisted = json.loads(log[0])
            self.assertNotIn("supplier_results", persisted)
            self.assertNotIn("last_supplier_results", persisted)
        finally:
            server.SUPPLIER_EDR_SYNC_STATE.clear()
            server.SUPPLIER_EDR_SYNC_STATE.update(prior_status)


class V312DuplicateReviewTests(unittest.TestCase):
    @staticmethod
    def fixture(code, count, start_row=2):
        items=[]; details=[]
        for index in range(count):
            sheet="ФОП" if index % 2 == 0 else "ЮО"
            source_row=start_row + index // 2
            items.append({"supplier_code":code,"matched":True,"incoming":{
                "full_name":f"Назва {index}","manager_name":f"Керівник {index}"},
                "current_profile":{"full_name":"Поточна назва","edr_status":"Зареєстровано"},
                "current_table_values":{"manager_name":"Поточний керівник","edr_status":"Зареєстровано"},
                "current_supplier_name":"Поточна назва","current_manager_name":"Поточний керівник",
                "source_sheet":sheet,"source_row":source_row,
                "row_state":"conflict" if count > 1 else "eligible",
                "preview_bucket":"conflict" if count > 1 else "business_changes",
                "manager_change_kind":"real_identity_change","conflicts":["duplicate_supplier_code"] if count > 1 else [],
                "write_fields":["full_name","edr_status","manager_name"],
                "business_change_expected":True,"verification_event_change":False,"apply_allowed":True})
            for field in ("full_name","edr_status","manager_name","edr_notes"):
                details.append({"supplier_code":code,"source_sheet":sheet,"source_row":source_row,
                    "field":field,"category":"conflicts" if count > 1 else "gjkm",
                    "current_pqm_value":f"Поточне {field}",
                    "google_value":f"Значення {field} рядка {index}",
                    "planned_pqm_value":f"План {field} рядка {index}",
                    "actual_value":"","action":"blocked" if count > 1 else "update",
                    "reason":["duplicate_supplier_code"] if count > 1 else "approved_field_plan"})
        return {"items":items},details

    def test_duplicate_supplier_detail_counts_and_xlsx_scale_linearly(self):
        from openpyxl import load_workbook
        metrics=[]
        for count in (1,2,6,55,100):
            with self.subTest(source_rows=count):
                preview,details=self.fixture("00000077",count)
                original=(copy.deepcopy(preview),copy.deepcopy(details))
                tracemalloc.start();started=time.perf_counter()
                cards=server.supplier_edr_review_cards(preview,details)
                workbook_bytes=server.supplier_edr_preview_xlsx({"mode":"filtered","suppliers":cards})
                elapsed=time.perf_counter()-started
                _,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
                workbook=load_workbook(BytesIO(workbook_bytes),read_only=True)
                suppliers=workbook["Постачальники"];change_sheet=workbook["Деталізація змін"]
                self.assertEqual(len(cards),1)
                self.assertEqual(len(cards[0]["source_rows"]),count)
                self.assertEqual(len(cards[0]["changes"]),count*4)
                self.assertEqual(suppliers.max_row,2)
                self.assertEqual(change_sheet.max_row,count*4+1)
                self.assertEqual(len(suppliers.cell(2,17).value.split("; ")),count)
                exported_sources={(change_sheet.cell(row,10).value,change_sheet.cell(row,11).value)
                                  for row in range(2,change_sheet.max_row+1)}
                self.assertEqual(len(exported_sources),count)
                status_values={change_sheet.cell(row,6).value for row in range(2,change_sheet.max_row+1)
                               if change_sheet.cell(row,3).value=="Статус ЄДР"}
                self.assertEqual(len(status_values),count)
                self.assertEqual((preview,details),original)
                metrics.append({"rows":count,"detail_rows":change_sheet.max_row-1,
                                "xlsx_bytes":len(workbook_bytes),"seconds":round(elapsed,4),
                                "peak_mib":round(peak/1024/1024,3)})
                workbook.close()
        print("V31.2 duplicate-card scaling:",json.dumps(metrics,ensure_ascii=False))

    def test_mixed_duplicate_suppliers_keep_one_card_each(self):
        first,first_details=self.fixture("00000071",6)
        second,second_details=self.fixture("00000072",3,start_row=10)
        preview={"items":first["items"]+second["items"]}
        details=first_details+second_details
        cards=server.supplier_edr_review_cards(preview,details)
        self.assertEqual([card["supplier_code"] for card in cards],["00000071","00000072"])
        self.assertEqual([len(card["changes"]) for card in cards],[24,12])
        self.assertEqual([len(card["source_rows"]) for card in cards],[6,3])
        self.assertEqual(len(details),36)


class V312ManagerApplyTests(unittest.TestCase):
    def setUp(self):
        self.con=reset()
        self.addCleanup(self.con.close)
        self.enterContext(patch.object(server,"SANDBOX_MODE",True))

    def add_manager_supplier(self, code, manager="Original Person"):
        supplier(self.con,code,active=True,status="Зареєстровано",
                 checked="2026-09-02T00:00:00+03:00",manager=manager)
        server.sync_current_supplier_manager(self.con,code,manager,"fixture",
            "2026-09-02T00:00:00+03:00")
        self.con.commit()

    def callbacks(self):
        import edr_sync_identity
        return edr_sync_identity.callbacks(self.con,{
            "sync_manager":server.sync_current_supplier_manager,
            "enrich_manager":server.enrich_current_supplier_manager,
            "establish_manager":server.establish_current_supplier_manager,
            "reestablish_manager":server.reestablish_current_supplier_manager,
            "refresh_manager_controls":server.refresh_current_submission_nazk_controls,
            "reconcile_manager_nazk":server.make_edr_apply_nazk_reconciler()})

    def apply_source(self, code, *, manager, checked="2026-11-30T08:51:48+02:00", name="ПРИКЛАД", with_callbacks=True):
        source=snapshot(row(code,manager=manager,checked=checked,name=name))
        preview=sync.build_preview(self.con,source,sandbox_mode=True)
        digest=sync.preview_state_digest(preview)
        self.con.execute("BEGIN IMMEDIATE")
        kwargs=self.callbacks() if with_callbacks else {}
        result=sync.apply(self.con,source,source["source_fingerprint"],confirmed=True,
            actor="synthetic-v312-manager",synced_at="2026-11-30T12:00:00+02:00",
            sandbox_mode=True,expected_state_digest=digest,**kwargs)
        self.con.commit()
        card=next(item for item in result["supplier_results"] if item["supplier_code"]==code)
        return source,result,card

    def test_manager_change_with_newer_check_is_reported_from_saved_database_value(self):
        from openpyxl import load_workbook
        code="00000901";self.add_manager_supplier(code)
        source,result,card=self.apply_source(code,manager="New Person")
        saved=self.con.execute("SELECT manager_name FROM supplier_managers WHERE supplier_code=? AND is_current=1",(code,)).fetchone()[0]
        self.assertEqual(saved,"New Person")
        self.assertEqual(result["manager_changes"],1)
        manager_change=next(change for change in card["changes"] if change["field"]=="manager_name")
        self.assertEqual((manager_change["current_pqm_value"],manager_change["google_value"],
                          manager_change["actual_value"],manager_change["action"]),
                         ("Original Person","New Person","New Person","applied"))
        check_change=next(change for change in card["changes"] if change["field"]=="edr_checked_at")
        self.assertEqual((check_change["actual_value"],check_change["action"]),
                         ("2026-11-30T08:51:48+02:00","applied"))
        self.assertEqual(card["actual_bucket"],"business_changes")
        workbook=load_workbook(BytesIO(server.supplier_edr_preview_xlsx({"mode":"actual","suppliers":[card]})),read_only=True)
        sheet=workbook["Деталізація змін"]
        manager_row=next(row for row in sheet.iter_rows(min_row=2,values_only=True) if row[2]=="Керівник")
        self.assertEqual(manager_row[4:8],("Original Person","New Person","New Person","Фактично збережено"))
        workbook.close()
        repeat_preview=sync.build_preview(self.con,source,sandbox_mode=True)
        self.assertEqual(repeat_preview["summary"]["available_changes"],0)
        repeat_result=sync.apply(self.con,source,source["source_fingerprint"],confirmed=True,
            actor="synthetic-v312-repeat",synced_at="2026-11-30T12:05:00+02:00",sandbox_mode=True,
            expected_state_digest=sync.preview_state_digest(repeat_preview),**self.callbacks())
        repeat_card=repeat_result["supplier_results"][0]
        self.assertEqual(repeat_result["manager_changes"],0)
        self.assertFalse(any(change["field"]=="manager_name" for change in repeat_card["changes"]))
        self.assertEqual(repeat_card["actual_bucket"],"no_business_changes")

    def test_manager_is_the_only_business_change_and_check_update_is_technical(self):
        code="00000906";self.add_manager_supplier(code)
        _,result,card=self.apply_source(code,manager="New Person")
        saved=self.con.execute("SELECT manager_name FROM supplier_managers WHERE supplier_code=? AND is_current=1",(code,)).fetchone()[0]
        self.assertEqual(saved,"New Person")
        self.assertEqual(result["manager_changes"],1)
        manager_change=next(change for change in card["changes"] if change["field"]=="manager_name")
        self.assertEqual(manager_change["actual_value"],"New Person")
        business_fields={change["field"] for change in card["changes"]
                         if change["field"] not in {"edr_checked_at","edr_officer","verification_pair"}}
        self.assertEqual(business_fields,{"manager_name"})
        self.assertTrue(any(change["field"]=="edr_checked_at" for change in card["changes"]))
        self.assertEqual(card["actual_bucket"],"business_changes")

    def test_manager_plus_other_business_field_is_reported(self):
        code="00000902";self.add_manager_supplier(code)
        _,result,card=self.apply_source(code,manager="New Person",name="НОВА НАЗВА")
        saved=self.con.execute("SELECT manager_name FROM supplier_managers WHERE supplier_code=? AND is_current=1",(code,)).fetchone()[0]
        self.assertEqual(saved,"New Person")
        fields={change["field"] for change in card["changes"]}
        self.assertIn("manager_name",fields);self.assertIn("full_name",fields)
        self.assertEqual(card["actual_bucket"],"business_changes")
        self.assertEqual(result["manager_changes"],1)

    def test_unchanged_manager_is_verification_only(self):
        code="00000903";self.add_manager_supplier(code)
        _,result,card=self.apply_source(code,manager="Original Person")
        self.assertEqual(result["manager_changes"],0)
        self.assertFalse(any(change["field"]=="manager_name" for change in card["changes"]))
        self.assertEqual(card["actual_bucket"],"verification_only")

    def test_missing_callback_does_not_report_planned_manager_as_saved(self):
        code="00000904";self.add_manager_supplier(code)
        _,result,card=self.apply_source(code,manager="New Person",with_callbacks=False)
        current=self.con.execute("SELECT manager_name FROM supplier_managers WHERE supplier_code=? AND is_current=1",(code,)).fetchone()[0]
        self.assertEqual(current,"Original Person")
        self.assertEqual(result["manager_changes"],0)
        self.assertFalse(any(change["field"]=="manager_name" for change in card["changes"]))
        self.assertEqual(card["actual_bucket"],"verification_only")

    def test_worker_rollback_does_not_publish_manager_as_applied(self):
        code="00000905";self.add_manager_supplier(code)
        source=snapshot(row(code,manager="New Person",checked="2026-11-30T08:51:48+02:00"))
        prior=dict(server.SUPPLIER_EDR_SYNC_STATE)
        real_apply=sync.apply
        def apply_then_fail(*args,**kwargs):
            real_apply(*args,**kwargs)
            raise RuntimeError("synthetic failure after manager write")
        try:
            server.SUPPLIER_EDR_SYNC_STATE.update(running=False,_started_monotonic=0,last_supplier_results=[])
            with patch.object(server,"supplier_edr_source_snapshot",return_value=source), \
                 patch.object(sync,"apply",side_effect=apply_then_fail):
                server.supplier_edr_sync_worker(source["source_fingerprint"],"synthetic-v312-rollback",
                    sync.preview_state_digest(sync.build_preview(self.con,source,sandbox_mode=True)),expected_total=1)
            current=self.con.execute("SELECT manager_name FROM supplier_managers WHERE supplier_code=? AND is_current=1",(code,)).fetchone()[0]
            self.assertEqual(current,"Original Person")
            self.assertEqual(server.SUPPLIER_EDR_SYNC_STATE["last_result"],"failed")
            self.assertEqual(server.SUPPLIER_EDR_SYNC_STATE["last_supplier_results"],[])
        finally:
            server.SUPPLIER_EDR_SYNC_STATE.clear();server.SUPPLIER_EDR_SYNC_STATE.update(prior)


class V312GoogleParsingTests(unittest.TestCase):
    def test_date_reader_uses_effective_serial_not_display_format(self):
        # Excel/Sheets serial 46307.7106365741 is 2026-10-12 17:03:19 in Kyiv.
        serial = 46307.7106365741
        effective = {"numberValue": serial}
        outputs = []
        for display in ("23.10.2026 17:03:19", "12.10.2026", "12.10.2026 17:03:19"):
            headers = [{"effectiveValue":{"stringValue":name},"formattedValue":name}
                       for name in sync.HEADERS]
            cells = [{"effectiveValue":{"stringValue":""},"formattedValue":""}
                     for _ in sync.HEADERS]
            cells[1] = {"effectiveValue":{"stringValue":"00123456"},"formattedValue":"00123456"}
            cells[4] = {"effectiveValue":{"stringValue":"Зареєстровано"},"formattedValue":"Зареєстровано"}
            cells[8] = {"effectiveValue":effective,"formattedValue":display}
            cells[11] = {"effectiveValue":{"stringValue":"УО"},"formattedValue":"УО"}
            body = {"properties":{"timeZone":"Europe/Kyiv"},"sheets":[{"properties":{"title":"ФОП"},
                "data":[{"startRow":0,"startColumn":0,"rowData":[{"values":headers},{"values":cells}]}]}]}
            class FakeResponse:
                def __enter__(self): return self
                def __exit__(self, *_): return False
                def read(self): return json.dumps(body).encode()
            with patch.object(server,"SANDBOX_MODE",False), \
                 patch.object(server,"SUPPLIER_EDR_SHEET_ID","synthetic-sheet"), \
                 patch.object(server,"google_edr_effective_enabled",return_value=True), \
                 patch.object(server,"_google_access_token",return_value="synthetic-only"), \
                 patch("urllib.request.urlopen",return_value=FakeResponse()):
                values = server._google_edr_sheet_values("ФОП")
            outputs.append(values)
        self.assertEqual(outputs[0],outputs[1])
        self.assertEqual(outputs[1],outputs[2])
        self.assertEqual(len(outputs[0][1]),len(sync.HEADERS))
        self.assertEqual(outputs[0][1][8],serial)
        self.assertEqual(outputs[0][1][2],"")
        source = sync.source_snapshot({"ФОП":outputs[0],"ЮО":[list(sync.HEADERS)]},spreadsheet_id="fixture")
        self.assertEqual(sync.source_item(source["rows"][0])["edr_checked_at"],"2026-10-12T17:03:19.000002+03:00")

    def test_decided_applications_are_the_page_and_csv_source_for_all_eight_fields(self):
        con = reset()
        self.addCleanup(con.close)
        self.enterContext(patch.object(server,"SANDBOX_MODE",True))
        codes = (("3205012609","individual_entrepreneur","unsuccessful"),
                 ("00123456","legal_entity","active"))
        for code,entity,old_status in codes:
            supplier(con,code,active=False,status="Зареєстровано",checked="2026-11-20T09:10:11+02:00",
                     officer="Фактична УО",name="OLD PROFILE",manager="")
            old_raw = json.dumps({"tenderers":[{"identifier":{"id":code},"address":{"countryName":"Україна"},
                "legalForm":"ФОП" if entity=="individual_entrepreneur" else "ТОВ"}]},ensure_ascii=False)
            con.execute("UPDATE supplier_edr_profiles SET full_name='',manager_name='' WHERE supplier_code=?",(code,))
            con.execute("UPDATE submissions SET supplier_name='OLD DECIDED NAME',date_published='2026-11-25T12:00:00+02:00',raw_json=? WHERE id=?",
                        (old_raw,"s-"+code))
            con.execute("UPDATE qualifications SET status=? WHERE id=?",(old_status,"q-"+code))
            con.execute("UPDATE registry_contracts SET status='terminated' WHERE id=?",("rc-"+code,))
            pending_id="pending-"+code; pending_q="pending-q-"+code; framework="pending-f-"+code
            con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) VALUES(?,?,?,'44530000-4','active','{}','fixture')",
                        (framework,framework,"Pending synthetic"))
            pending_raw=json.dumps({"tenderers":[{"identifier":{"id":code},"address":{"countryName":"Україна"},
                # A pending row deliberately advertises a conflicting legal form.
                "legalForm":"ТОВ" if entity=="individual_entrepreneur" else "ФОП"}]},ensure_ascii=False)
            con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES(?,?,?,?,?,?,?,'fixture')",
                        (pending_id,framework,code,"PENDING NAME","2026-11-27T00:48:00+02:00",pending_q,pending_raw))
            con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) VALUES(?,?,?,'pending','','{}','fixture')",
                        (pending_q,framework,pending_id))
            con.execute("INSERT INTO application_fields(submission_id,protocol_decision,protocol_date,protocol_officer,manager_name) VALUES(?,'admit','2026-11-27T00:48:00+02:00','PENDING OFFICER',?)",
                        (pending_id,"PENDING MANAGER"))
        # A supplier with only an undecided application must not enter the page.
        code="99999999"; framework="only-pending-f"; submission="only-pending-s"; qualification="only-pending-q"
        con.execute("INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) VALUES(?,?,?,'44530000-4','active','{}','fixture')",
                    (framework,framework,"Only pending"))
        con.execute("INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at) VALUES(?,?,?,?,?,?,?,'fixture')",
                    (submission,framework,code,"ONLY PENDING","2026-11-27T00:48:00+02:00",qualification,
                     json.dumps({"tenderers":[{"identifier":{"id":code},"address":{"countryName":"Україна"},"legalForm":"ТОВ"}]})))
        con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) VALUES(?,?,?,'pending','','{}','fixture')",
                    (qualification,framework,submission))
        con.execute("INSERT INTO application_fields(submission_id,protocol_decision,manager_name) VALUES(?,'admit','PENDING ONLY MANAGER')",(submission,))
        con.commit()
        import edr_monitoring_projection
        projected={item["supplier_code"]:item for item in edr_monitoring_projection.build(con)["rows"]}
        self.assertNotIn("99999999",projected)
        self.assertTrue({c for c,_,_ in codes}.issubset(projected))
        prior_cache = dict(server.EDR_MONITORING_CACHE)
        try:
            server.EDR_MONITORING_CACHE.update(fingerprint=None, rows=[])
            with patch.object(server,"db",side_effect=lambda:nullcontext(con)), \
                 patch.object(server,"_edr_monitoring_revision",return_value="synthetic-page-projection"):
                page_result=server.list_edr_monitoring({"page":["1"],"size":["100"],
                    "sort":["supplier_code"],"direction":["asc"]})
            page_rows={item["supplier_code"]:item for item in page_result["items"]}
        finally:
            server.EDR_MONITORING_CACHE.update(prior_cache)
        self.assertNotIn("99999999",page_rows)
        self.assertTrue({c for c,_,_ in codes}.issubset(page_rows))
        pending_independent_fields=("supplier_name","manager_name","edr_status","prozorro_status",
            "latest_application_date","verification_date","verification_officer","freshness")
        con.execute("SAVEPOINT compare_without_pending")
        try:
            con.execute("DELETE FROM application_fields WHERE submission_id LIKE 'pending-%' OR submission_id='only-pending-s'")
            con.execute("DELETE FROM submissions WHERE id LIKE 'pending-%' OR id='only-pending-s'")
            con.execute("DELETE FROM qualifications WHERE id LIKE 'pending-q-%' OR id='only-pending-q'")
            con.execute("DELETE FROM frameworks WHERE id LIKE 'pending-f-%' OR id='only-pending-f'")
            without_pending={item["supplier_code"]:item for item in edr_monitoring_projection.build(con)["rows"]}
        finally:
            con.execute("ROLLBACK TO compare_without_pending")
            con.execute("RELEASE compare_without_pending")
        for code,entity,_old_status in codes:
            with self.subTest(code=code):
                page=projected[code]
                self.assertEqual({field:page_rows[code][field] for field in pending_independent_fields},
                                 {field:page[field] for field in pending_independent_fields})
                self.assertEqual((page["supplier_name"],page["manager_name"],page["latest_application_date"]),
                                 ("OLD DECIDED NAME","","2026-11-25"))
                self.assertEqual(page["entity_type"],entity)
                self.assertEqual((page["verification_date"],page["verification_officer"]),
                                 ("2026-11-20T09:10:11.000+02:00","Фактична УО"))
                self.assertEqual(tuple(page[field] for field in pending_independent_fields),
                                 tuple(without_pending[code][field] for field in pending_independent_fields))
        with patch.object(server,"db",side_effect=lambda:nullcontext(con)), \
             patch.object(server,"_edr_monitoring_rows",return_value=list(projected.values())):
            for code,_,_old_status in codes:
                exported=server.build_supplier_edr_export_rows("ALL",filters={
                    "supplier_codes":{code},"selected_mode":True,
                    "prozorro_statuses":{"Активний","Призупинений","Неактивний","Ще не в реєстрі"}})
                self.assertEqual(len(exported),1)
                row=exported[0]
                page=projected[code]
                self.assertEqual([row[key] for key in server.EDR_EXPORT_HEADERS],[
                    code,page["supplier_name"],page["edr_status"],page["manager_name"],
                    server._clarity_export_timestamp(page["verification_date"]),
                    server._clarity_prozorro_status(page["prozorro_status"]),
                    page["latest_application_date"],page["verification_officer"]])
                monitoring_rows=list(csv.DictReader(StringIO(
                    server.edr_monitoring_export_csv({code}).decode("utf-8-sig"))))
                self.assertEqual(len(monitoring_rows),1)
                self.assertEqual([monitoring_rows[0][key] for key in server.EDR_EXPORT_HEADERS],
                    [code,page["supplier_name"],page["edr_status"],page["manager_name"],
                     server._clarity_export_timestamp(page["verification_date"]),
                     server._clarity_prozorro_status(page["prozorro_status"]),
                     page["latest_application_date"],page["verification_officer"]])
        # Once Prozorro records a terminal qualification outcome, it becomes the latest eligible source.
        for code,_,_old_status in codes:
            con.execute("UPDATE qualifications SET status='active' WHERE id=?",("pending-q-"+code,))
        con.commit()
        projected={item["supplier_code"]:item for item in edr_monitoring_projection.build(con)["rows"]}
        for code,_,_old_status in codes:
            self.assertEqual((projected[code]["supplier_name"],projected[code]["manager_name"],
                              projected[code]["latest_application_date"]),
                             ("PENDING NAME","PENDING MANAGER","2026-11-27"))

    def test_pending_internal_admit_cannot_override_verified_profile_or_page_csv_projection(self):
        import edr_monitoring_projection

        self.con = reset()
        self.addCleanup(self.con.close)
        self.enterContext(patch.object(server, "SANDBOX_MODE", True))
        code = "41988858"
        supplier(self.con, code, active=True, status="Зареєстровано",
                 checked="2026-11-30", officer="Дмитро САВВА",
                 name="PROFILE PLACEHOLDER", manager="")
        self.con.execute("UPDATE supplier_edr_profiles SET full_name='',manager_name='' WHERE supplier_code=?",
                         (code,))

        def add_application(app_id, status, received, *, protocol_decision="",
                            protocol_date="", protocol_officer="", supplier_name="", manager_name="",
                            decision_date="", target_code=code):
            framework_id = "f-" + app_id
            qualification_id = "q-" + app_id
            self.con.execute(
                "INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) "
                "VALUES(?,?,?,'44530000-4','active','{}','fixture')",
                (framework_id, framework_id, "Pending admission source"))
            self.con.execute(
                "INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,"
                "qualification_id,raw_json,synced_at) VALUES(?,?,?,?,?,?,?,'fixture')",
                (app_id, framework_id, target_code, supplier_name, received, qualification_id, "{}"))
            self.con.execute(
                "INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) "
                "VALUES(?,?,?,?,?,'{}','fixture')",
                (qualification_id, framework_id, app_id, status, decision_date))
            self.con.execute(
                "INSERT INTO application_fields(submission_id,protocol_decision,protocol_date,"
                "protocol_officer,manager_name) VALUES(?,?,?,?,?)",
                (app_id, protocol_decision, protocol_date, protocol_officer, manager_name))

        # A confirmed admit, followed by a newer final rejection, is the newest
        # eligible application source for the page's application-owned fields.
        add_application("confirmed-admit", "active", "2026-11-27T09:00:00+02:00",
                        protocol_decision="admit", protocol_date="30.11.2026",
                        protocol_officer="Дмитро САВВА", supplier_name="CONFIRMED NAME",
                        manager_name="CONFIRMED MANAGER",
                        decision_date="2026-11-30T15:27:22.923740+02:00")
        add_application("newer-final-reject", "unsuccessful", "2026-11-27T10:00:00+02:00",
                        protocol_decision="admit", protocol_date="30.11.2026",
                        protocol_officer="Олена ЄРЬОМІНА", supplier_name="DECIDED NAME",
                        manager_name="DECIDED MANAGER",
                        decision_date="2026-11-30T10:30:00+02:00")

        false_check = "2026-11-30T11:38:23.397476+02:00"
        add_application("pending-internal-admit", "pending", false_check,
                        protocol_decision="admit", protocol_date=false_check,
                        protocol_officer="Тетяна ФЕДЧЕНКО", supplier_name="PENDING NAME",
                        manager_name="PENDING MANAGER", decision_date=false_check)
        add_application("newest-pending", "pending", "2026-11-30T12:00:00+02:00",
                        protocol_decision="", protocol_date="2026-11-30T12:00:00+02:00",
                        protocol_officer="Олена ЄРЬОМІНА", supplier_name="NEWEST PENDING NAME",
                        manager_name="NEWEST PENDING MANAGER",
                        decision_date="2026-11-30T12:00:00+02:00")
        self.con.commit()

        # Exercise the exact verification resolver that previously admitted an
        # internal UO decision despite the actual qualification still pending.
        verification = sync.current_verification_projections(self.con, {code})[code]
        exact_admission = "2026-11-30T15:27:22.92374+02:00"
        self.assertEqual(verification["verification_date"], exact_admission)
        self.assertEqual(verification["verification_officer"], "Дмитро САВВА")
        self.assertEqual(verification["verification_event_type"], "admission")
        self.assertEqual(verification["verification_datetime_precision"], "instant")
        self.assertEqual(verification["verification_source"], "PQM application")
        self.assertEqual(verification["last_admission_date"], "2026-11-30")
        self.assertEqual(verification["last_admission_officer"], "Дмитро САВВА")

        projected_rows = edr_monitoring_projection.build(self.con)["rows"]
        projected = {item["supplier_code"]: item for item in projected_rows}[code]
        self.assertEqual(projected["supplier_name"], "DECIDED NAME")
        self.assertEqual(projected["manager_name"], "DECIDED MANAGER")
        self.assertEqual(projected["latest_application_date"], "2026-11-27")
        self.assertEqual(projected["verification_date"], exact_admission)
        self.assertEqual(projected["verification_datetime_precision"], "instant")
        self.assertEqual(projected["verification_officer"], "Дмитро САВВА")
        self.assertEqual(projected["edr_status"], "Зареєстровано")
        self.assertEqual(projected["prozorro_status"], "Активний")
        self.assertNotEqual(projected["verification_date"], false_check)

        old_cache = dict(server.EDR_MONITORING_CACHE)
        try:
            server.EDR_MONITORING_CACHE.update(fingerprint=None, rows=[])
            with patch.object(server, "db", side_effect=lambda: nullcontext(self.con)), \
                 patch.object(server, "_edr_monitoring_revision", return_value="pending-admit-regression"):
                page_result = server.list_edr_monitoring({"page":["1"],"size":["100"],
                    "sort":["supplier_code"],"direction":["asc"]})
                page = {item["supplier_code"]:item for item in page_result["items"]}[code]
        finally:
            server.EDR_MONITORING_CACHE.update(old_cache)
        self.assertEqual(tuple(page[field] for field in (
            "supplier_name", "manager_name", "latest_application_date",
            "verification_date", "verification_officer")),
            tuple(projected[field] for field in (
                "supplier_name", "manager_name", "latest_application_date",
                "verification_date", "verification_officer")))

        with patch.object(server, "db", side_effect=lambda: nullcontext(self.con)), \
             patch.object(server, "_edr_monitoring_rows", return_value=projected_rows):
            csv_rows = list(csv.DictReader(StringIO(
                server.edr_monitoring_export_csv({code}).decode("utf-8-sig"))))
        self.assertEqual(len(csv_rows), 1)
        csv_row = csv_rows[0]
        self.assertEqual([csv_row[key] for key in server.EDR_EXPORT_HEADERS], [
            code, projected["supplier_name"], projected["edr_status"], projected["manager_name"],
            server._clarity_export_timestamp(projected["verification_date"]),
            server._clarity_prozorro_status(projected["prozorro_status"]),
            projected["latest_application_date"], projected["verification_officer"],
        ])
        self.assertEqual(csv_row["Фактична дата перевірки ЄДР"],
                         "2026-11-30 15:27:22.92374+02:00")

        # A submission arrival timestamp, even when copied into protocol_date
        # and decision_date, is not a check without an active qualification.
        no_check_code = "41988859"
        supplier(self.con, no_check_code, active=True, profile=False, name="NO CHECK PROFILE")
        pending_date = "2026-11-30T13:15:00.123456+02:00"
        framework_id, app_id, qualification_id = "f-pending-only", "pending-only", "q-pending-only"
        self.con.execute(
            "INSERT INTO frameworks(id,pretty_id,title,dk_code,status,raw_json,synced_at) "
            "VALUES(?,?,?,'44530000-4','active','{}','fixture')",
            (framework_id, framework_id, "Pending only"))
        self.con.execute(
            "INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,"
            "qualification_id,raw_json,synced_at) VALUES(?,?,?,?,?,?,?,'fixture')",
            (app_id, framework_id, no_check_code, "PENDING ONLY", pending_date, qualification_id, "{}"))
        self.con.execute(
            "INSERT INTO qualifications(id,framework_id,submission_id,status,decision_date,raw_json,synced_at) "
            "VALUES(?,?,?,'pending',?,'{}','fixture')",
            (qualification_id, framework_id, app_id, pending_date))
        self.con.execute(
            "INSERT INTO application_fields(submission_id,protocol_decision,protocol_date,protocol_officer) "
            "VALUES(?,'admit',?,?)", (app_id, pending_date, "Тетяна ФЕДЧЕНКО"))
        self.con.commit()
        missing_check = sync.current_verification_projections(self.con, {no_check_code})[no_check_code]
        self.assertEqual(missing_check["verification_date"], "")
        self.assertEqual(missing_check["verification_officer"], "")
        self.assertEqual(missing_check["verification_event_type"], "")

        # An orphaned internal admit without a linked qualification status is
        # not a verified admission either.
        orphan_code = "41988864"
        supplier(self.con, orphan_code, active=True, profile=False, name="ORPHAN ADMIT")
        self.con.execute("DELETE FROM qualifications WHERE id=?", ("q-" + orphan_code,))
        self.con.execute("""UPDATE application_fields SET protocol_decision='admit',
          protocol_date=?, protocol_officer=? WHERE submission_id=?""",
          ("2026-11-30T14:00:00+02:00", "Олена ЄРЬОМІНА", "s-" + orphan_code))
        self.con.commit()
        orphan_check = sync.current_verification_projections(self.con, {orphan_code})[orphan_code]
        self.assertEqual(orphan_check["verification_date"], "")
        self.assertEqual(orphan_check["verification_officer"], "")
        self.assertEqual(orphan_check["verification_event_type"], "")

        day_only_code = "41988860"
        supplier(self.con, day_only_code, active=True, profile=False, name="DAY ONLY ADMISSION")
        add_application("confirmed-day-only", "active", "2026-11-27T13:00:00+02:00",
                        protocol_decision="admit", protocol_date="30.11.2026",
                        protocol_officer="Дмитро САВВА", supplier_name="DAY ONLY ADMISSION",
                        decision_date="", target_code=day_only_code)
        self.con.commit()
        day_only = sync.current_verification_projections(self.con, {day_only_code})[day_only_code]
        self.assertEqual(day_only["verification_date"], "2026-11-30T00:00:00.000+02:00")
        self.assertEqual(day_only["verification_datetime_precision"], "day")
        self.assertEqual(server._clarity_export_timestamp(day_only["verification_date"]),
                         "2026-11-30 00:00:00.000+02:00")

        later_google_code = "41988861"
        supplier(self.con, later_google_code, active=True, status="Зареєстровано",
                 checked="2026-11-30", officer="Дмитро САВВА", name="GOOGLE LATER", manager="")
        add_application("google-later-admit", "active", "2026-11-27T14:00:00+02:00",
                        protocol_decision="admit", protocol_date="30.11.2026",
                        protocol_officer="Дмитро САВВА", supplier_name="GOOGLE LATER",
                        decision_date=exact_admission, target_code=later_google_code)
        later_google = "2026-11-30T16:15:23.123456+02:00"
        later_snapshot = {"edr_checked_at_source": later_google, "edr_status": "Зареєстровано"}
        self.con.execute("""INSERT INTO supplier_edr_verification_events
          (supplier_code,event_type,occurred_at,officer,source,source_submission_id,source_sheet,
           source_row,changed_fields,snapshot_hash,snapshot_json,created_at)
          VALUES(?, 'google_clarity', ?, ?, 'Google Sheets: ФОП', '', 'ФОП', 2,
            '[\"edr_checked_at\"]', ?, ?, 'fixture')""",
            (later_google_code, later_google, "Олена ЄРЬОМІНА", "f"*64,
             json.dumps(later_snapshot, ensure_ascii=False)))
        self.con.commit()
        later = sync.current_verification_projections(self.con, {later_google_code})[later_google_code]
        self.assertEqual(later["verification_date"], later_google)
        self.assertEqual(later["verification_officer"], "Олена ЄРЬОМІНА")
        self.assertEqual(later["verification_event_type"], "google_clarity")
    def test_xlsx_http_uses_submitted_preview_cards_without_rebuilding_preview(self):
        from openpyxl import load_workbook
        # Start from a clean synthetic database so this end-to-end handler
        # check is independent of earlier tests that may use the same code.
        con = reset()
        self.addCleanup(con.close)
        auth_access.migrate(con)
        cards = [{"supplier_code":"00000001", "supplier_name":"Тестова назва", "current_name":"Тестова назва",
            "incoming_name":"Нова назва", "pqm_status":"Зареєстровано", "pqm_factual_status":"Зареєстровано",
            "google_status":"Зареєстровано", "pqm_checked_at":"2026-11-29T08:00:00+02:00",
            "pqm_checked_precision":"datetime", "google_checked_at":"2026-11-30T08:51:48+02:00",
            "source_sheet":"ФОП", "source_row":2, "bucket":"business_changes", "actual_result":"",
            "conflicts":[], "changes":[{"field":"full_name", "current_pqm_value":"Тестова назва",
            "google_value":"Нова назва", "planned_pqm_value":"Нова назва", "action":"update",
            "reason":"approved_field_plan"}]}]
        http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{http.server_port}/api/supplier-edr-sync/conflicts.xlsx",
                data=json.dumps({"mode":"filtered", "suppliers":cards}).encode(),
                headers={"Content-Type":"application/json", "X-PQM-Local-Role":"admin"}, method="POST")
            with patch.object(server, "AUTH_ENABLED", False), patch.object(server, "IS_WEB_ENV", False), \
                 patch.object(server, "LOCAL_ROLE_IMPERSONATION", True), \
                 patch.object(server, "SANDBOX_MODE", True), patch.object(server, "SAFE_MODE", True), \
                 patch.object(server, "sandbox_runtime", SimpleNamespace(
                     attest_internal_target=lambda path, **_kwargs: path), create=True), \
                 patch.object(server, "google_edr_effective_enabled", return_value=True), \
                 patch.object(server, "supplier_edr_source_snapshot", side_effect=AssertionError("Google read is forbidden")), \
                 patch.object(sync, "build_preview", side_effect=AssertionError("Preview rebuild is forbidden")):
                try:
                    response = urllib.request.urlopen(request, timeout=15)
                except urllib.error.HTTPError as error:
                    response = error
                with response as opened:
                    status, body = opened.status, opened.read()
                legacy = urllib.request.Request(request.full_url,
                    data=json.dumps({"source_fingerprint":"a" * 64,"state_digest":"b" * 64}).encode(),
                    headers={"Content-Type":"application/json","X-PQM-Local-Role":"admin"},method="POST")
                with self.assertRaises(urllib.error.HTTPError) as rejected:
                    urllib.request.urlopen(legacy,timeout=15)
                self.assertEqual(rejected.exception.code,409)
                rejected.exception.close()
            self.assertEqual(status, 200)
            workbook = load_workbook(BytesIO(body))
            suppliers = workbook["Постачальники"]
            details = workbook["Деталізація змін"]
            self.assertEqual(suppliers.max_row, 2)
            self.assertEqual(suppliers.cell(2,1).value, "00000001")
            self.assertEqual(suppliers.cell(2,1).number_format, "@")
            self.assertEqual(suppliers.cell(2,4).value, 1)
            self.assertEqual(details.max_row, 2)
            self.assertEqual(details.cell(2,3).value, "Повна назва з ЄДР")

            # V31.2 XLSX consumes the submitted Preview cards. Keep the old
            # all-conflicts completeness assertion on that current contract.
            conflict_cards = [{"supplier_code":f"{index:010d}", "supplier_name":f"Постачальник {index}",
                "bucket":"conflict", "conflicts":["same_timestamp_verification_conflict"],
                "source_sheet":"ФОП", "source_row":index + 2, "changes":[]}
                for index in range(31)]
            conflict_request = urllib.request.Request(
                f"http://127.0.0.1:{http.server_port}/api/supplier-edr-sync/conflicts.xlsx",
                data=json.dumps({"mode":"conflicts", "suppliers":conflict_cards}).encode(),
                headers={"Content-Type":"application/json", "X-PQM-Local-Role":"admin"}, method="POST")
            with patch.object(server, "AUTH_ENABLED", False), patch.object(server, "IS_WEB_ENV", False), \
                 patch.object(server, "LOCAL_ROLE_IMPERSONATION", True), \
                 patch.object(server, "SANDBOX_MODE", True), patch.object(server, "SAFE_MODE", True), \
                 patch.object(server, "sandbox_runtime", SimpleNamespace(
                     attest_internal_target=lambda path, **_kwargs: path), create=True), \
                 patch.object(server, "google_edr_effective_enabled", return_value=True), \
                 patch.object(server, "supplier_edr_source_snapshot",
                              side_effect=AssertionError("XLSX must not fetch or rebuild Preview")), \
                 patch.object(sync, "build_preview",
                              side_effect=AssertionError("XLSX must not rebuild Preview")):
                try:
                    conflict_response = urllib.request.urlopen(conflict_request, timeout=15)
                except urllib.error.HTTPError as error:
                    conflict_response = error
                with conflict_response as opened:
                    conflict_status, conflict_body = opened.status, opened.read()
            self.assertEqual(conflict_status, 200)
            conflict_workbook = load_workbook(BytesIO(conflict_body))
            conflict_suppliers = conflict_workbook["Постачальники"]
            conflict_details = conflict_workbook["Деталізація змін"]
            self.assertEqual(conflict_suppliers.max_row, 32)
            self.assertEqual(conflict_details.max_row, 32)
            self.assertEqual({str(conflict_suppliers.cell(row_index, 1).value)
                              for row_index in range(2, conflict_suppliers.max_row + 1)},
                             {f"{index:010d}" for index in range(31)})
            self.assertTrue(all(conflict_suppliers.cell(row_index, 14).value
                                for row_index in range(2, conflict_suppliers.max_row + 1)))

            # Exercise the current real Preview -> supplier-card -> XLSX path
            # with the same code on two sheets. The card groups one supplier,
            # while preserving both sheet/row identities in the export.
            duplicate_code = "41988858"
            supplier(con, duplicate_code, active=True, name="Початкова назва",
                     checked="2026-11-29T08:00:00+02:00")
            fop_row = row(code=duplicate_code, checked="30.11.2026 08:51:48",
                          manager="КЕРІВНИК", status="Зареєстровано")
            legal_row = row(code=duplicate_code, checked="30.11.2026 08:51:48",
                            manager="КЕРІВНИК", status="Зареєстровано")
            duplicate_source = sync.source_snapshot({
                "ФОП": [list(sync.HEADERS), fop_row],
                "ЮО": [list(sync.HEADERS), legal_row],
            }, spreadsheet_id="synthetic-v312-xlsx-duplicate")
            con.commit()
            preview_request = urllib.request.Request(
                f"http://127.0.0.1:{http.server_port}/api/supplier-edr-sync/preview",
                data=b"{}", headers={"Content-Type": "application/json", "X-PQM-Local-Role": "admin"},
                method="POST")
            with patch.object(server, "AUTH_ENABLED", False), patch.object(server, "IS_WEB_ENV", False), \
                 patch.object(server, "LOCAL_ROLE_IMPERSONATION", True), \
                 patch.object(server, "SANDBOX_MODE", True), patch.object(server, "SAFE_MODE", True), \
                 patch.object(server, "sandbox_runtime", SimpleNamespace(
                     attest_internal_target=lambda path, **_kwargs: path), create=True), \
                 patch.object(server, "google_edr_effective_enabled", return_value=True), \
                 patch.object(server, "supplier_edr_source_snapshot", return_value=duplicate_source):
                try:
                    preview_response = urllib.request.urlopen(preview_request, timeout=15)
                except urllib.error.HTTPError as error:
                    preview_response = error
                with preview_response as opened:
                    preview_status = opened.status
                    preview_body = opened.read()
            preview = json.loads(preview_body)
            self.assertEqual(preview_status, 200, preview)
            duplicate_cards = [card for card in preview["suppliers"]
                               if card["supplier_code"] == duplicate_code]
            self.assertEqual(len(duplicate_cards), 1)
            self.assertTrue(duplicate_cards[0]["conflicts"])
            self.assertEqual({(item["sheet"], item["row"])
                              for item in duplicate_cards[0]["source_rows"]},
                             {("ФОП", 2), ("ЮО", 2)})
            export_request = urllib.request.Request(
                f"http://127.0.0.1:{http.server_port}/api/supplier-edr-sync/conflicts.xlsx",
                data=json.dumps({"mode": "conflicts", "suppliers": duplicate_cards}).encode(),
                headers={"Content-Type": "application/json", "X-PQM-Local-Role": "admin"}, method="POST")
            with patch.object(server, "AUTH_ENABLED", False), patch.object(server, "IS_WEB_ENV", False), \
                 patch.object(server, "LOCAL_ROLE_IMPERSONATION", True), \
                 patch.object(server, "SANDBOX_MODE", True), patch.object(server, "SAFE_MODE", True), \
                 patch.object(server, "sandbox_runtime", SimpleNamespace(
                     attest_internal_target=lambda path, **_kwargs: path), create=True), \
                 patch.object(server, "google_edr_effective_enabled", return_value=True), \
                 patch.object(server, "supplier_edr_source_snapshot",
                              side_effect=AssertionError("XLSX must use the submitted Preview cards")), \
                 patch.object(sync, "build_preview",
                              side_effect=AssertionError("XLSX must not rebuild Preview")):
                try:
                    export_response = urllib.request.urlopen(export_request, timeout=15)
                except urllib.error.HTTPError as error:
                    export_response = error
                with export_response as opened:
                    preview_xlsx_status = opened.status
                    preview_xlsx = opened.read()
            self.assertEqual(preview_xlsx_status, 200)
            workbook = load_workbook(BytesIO(preview_xlsx))
            exported_suppliers = workbook["Постачальники"]
            exported_details = workbook["Деталізація змін"]
            self.assertEqual(exported_suppliers.max_row, 2)
            self.assertEqual(exported_suppliers.cell(2, 1).value, duplicate_code)
            self.assertEqual(exported_suppliers.cell(2, 17).value, "ФОП!2; ЮО!2")
            self.assertEqual(exported_details.max_row, len(duplicate_cards[0]["changes"]) + 1)
            self.assertTrue(any("Ідентифікатор повторюється у джерелі" in
                                str(exported_details.cell(row_index, 9).value)
                                for row_index in range(2, exported_details.max_row + 1)))
        finally:
            http.shutdown();http.server_close();thread.join()

    def test_effective_date_serial_ignores_number_format(self):
        date_serial = (datetime(2026, 11, 30) - datetime(1899, 12, 30)).days
        def response(display, serial):
            headers = [{"effectiveValue":{"stringValue":name},"formattedValue":name}
                       for name in sync.HEADERS]
            cells = [{"effectiveValue":{"stringValue":""},"formattedValue":""}
                     for _ in sync.HEADERS]
            cells[1] = {"effectiveValue":{"stringValue":"00123456"},"formattedValue":"00123456"}
            cells[4] = {"effectiveValue":{"stringValue":"Зареєстровано"},"formattedValue":"Зареєстровано"}
            cells[8] = {"effectiveValue":{"numberValue":serial},"formattedValue":display}
            cells[11] = {"effectiveValue":{"stringValue":"Тестова УО"},"formattedValue":"Тестова УО"}
            return {"properties":{"timeZone":"Europe/Kyiv"},"sheets":[{"properties":{"title":"ФОП"},
                    "data":[{"startRow":0,"startColumn":0,"rowData":[{"values":headers},{"values":cells}]}]}]}
        class FakeResponse:
            def __init__(self, body): self.body = body
            def __enter__(self): return self
            def __exit__(self, *_): return False
            def read(self): return json.dumps(self.body).encode()
        serials = ((date_serial, ("30.11.2026", "30.11.2026 00:00:00"), "2026-11-30"),
                   (date_serial + (8*3600+51*60+48)/86400,
                    ("30.11.2026", "30.11.2026 08:51:48"), "2026-11-30T08:51:48+02:00"))
        for serial, displays, expected in serials:
            with self.subTest(serial=serial):
                parsed = []
                for display in displays:
                    with patch.object(server, "SANDBOX_MODE", False), \
                         patch.object(server, "SUPPLIER_EDR_SHEET_ID", "synthetic-sheet"), \
                         patch.object(server, "google_edr_effective_enabled", return_value=True), \
                         patch.object(server, "_google_access_token", return_value="synthetic-only"), \
                         patch("urllib.request.urlopen", return_value=FakeResponse(response(display, serial))):
                        parsed.append(server._google_edr_sheet_values("ФОП"))
                self.assertEqual(parsed[0], parsed[1])
                self.assertEqual(parsed[0][1][8], serial)
                first = sync.source_snapshot({"ФОП":parsed[0], "ЮО":[list(sync.HEADERS)]}, spreadsheet_id="fixture")
                second = sync.source_snapshot({"ФОП":parsed[1], "ЮО":[list(sync.HEADERS)]}, spreadsheet_id="fixture")
                self.assertEqual(first["source_fingerprint"], second["source_fingerprint"])
                self.assertEqual(sync.source_item(first["rows"][0])["edr_checked_at"], expected)


if __name__ == "__main__":
    unittest.main()
