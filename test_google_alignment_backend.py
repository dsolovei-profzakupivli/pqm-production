import unittest
import io
import json
from unittest.mock import patch
from types import SimpleNamespace
import edr_sync_v2 as sync
import edr_monitoring_projection as projection
from validation.local_release_20260911.test_edr_sync_v2 import database, eligible_supplier, row, snapshot

_PROJECTION_BUILD = projection.build


def legacy_fixture_projection(con, *args, **kwargs):
    """Adapt only the explicit in-memory legacy fixture to the current read projection."""
    if con.execute("SELECT 1 FROM sqlite_master WHERE name='supplier_registry_summary'").fetchone():
        return _PROJECTION_BUILD(con, *args, **kwargs)
    if any(row[2] for row in con.execute("PRAGMA database_list")):
        raise RuntimeError("Legacy projection adapter accepts only in-memory fixtures")
    views = []
    additions = {
        "submissions": {"qualification_id": "(SELECT id FROM main.qualifications q WHERE q.submission_id=t.id LIMIT 1)",
                        "framework_id": "''"},
        "qualifications": {"decision_date": "''"},
        "application_fields": {"manager_name": "''"},
        "registry_contracts": {"qualification_id": "NULL"},
    }
    try:
        con.execute("CREATE TEMP VIEW supplier_registry_summary AS SELECT '' supplier_code,'' supplier_name WHERE 0")
        views.append("supplier_registry_summary")
        for name, extra in additions.items():
            columns = {item[1] for item in con.execute("PRAGMA main.table_info(" + name + ")")}
            missing = {key: expression for key, expression in extra.items() if key not in columns}
            if missing:
                con.execute("CREATE TEMP VIEW " + name + " AS SELECT t.*," +
                            ",".join(expression + " AS " + key for key, expression in missing.items()) +
                            " FROM main." + name + " t")
                views.append(name)
        for name, keys in (
            ("frameworks", {"id": "'v311-unit-active'", "status": "'active'", "raw_json": "'{}'"}),
            ("registry_contracts", {"supplier_code": "p.supplier_code", "status": "'active'",
                                    "framework_id": "'v311-unit-active'"}),
        ):
            if name in views:
                con.execute("DROP VIEW temp." + name)
                views.remove(name)
            original_columns = {item[1] for item in con.execute("PRAGMA main.table_info(" + name + ")")}
            columns = [item[1] for item in con.execute("PRAGMA main.table_info(" + name + ")")]
            if name == "registry_contracts" and "qualification_id" not in columns:
                columns.append("qualification_id")
            base = ",".join("t." + column if column in original_columns else "NULL AS " + column
                            for column in columns)
            generated = ",".join(keys.get(column, "NULL") for column in columns)
            extra = (" FROM main.supplier_edr_profiles p WHERE NOT EXISTS "
                     "(SELECT 1 FROM main.registry_contracts rc WHERE rc.supplier_code=p.supplier_code)"
                     if name == "registry_contracts" else
                     " WHERE NOT EXISTS (SELECT 1 FROM main.frameworks WHERE id='v311-unit-active')")
            con.execute("CREATE TEMP VIEW " + name + " AS SELECT " + base + " FROM main." + name +
                        " t UNION ALL SELECT " + generated + extra)
            views.append(name)
        return _PROJECTION_BUILD(con, *args, **kwargs)
    finally:
        for name in reversed(views):
            con.execute("DROP VIEW temp." + name)


class GoogleAlignmentBackend(unittest.TestCase):
    def setUp(self):
        self.con = database()
        self.addCleanup(self.con.close)
        self.projection_patch = patch.object(projection, "build",
                                             side_effect=legacy_fixture_projection)
        self.projection_patch.start()
        self.addCleanup(self.projection_patch.stop)
        self.con.execute("INSERT INTO supplier_edr_profiles(supplier_code,full_name,short_name,manager_name,edr_status,edr_checked_at,edr_officer,synced_at) VALUES ('12345678','Verified name','Short','Manager','Зареєстровано','2026-10-12T17:03:00+03:00','Original UO','Prozorro technical time')")
        eligible_supplier(self.con, '12345678', name='Verified name')

    def apply(self, source):
        return sync.apply(self.con, source, source['source_fingerprint'], confirmed=True,
                          actor='manual-test', synced_at='2026-10-13T10:00:00+03:00')

    def test_equal_older_blank_and_invalid_do_not_update_any_business_fields(self):
        before = dict(self.con.execute('SELECT * FROM supplier_edr_profiles').fetchone())
        before.pop('last_google_received_at')
        for stamp in ['2026-10-12T14:03:00Z','12.10.2026 17:02:59','']:
            source = snapshot(row(checked=stamp, officer='Other UO', manager='Other manager', status='Припинено'))
            preview = sync.build_preview(self.con, source)
            self.assertTrue(preview['conflicts'])
            with self.assertRaises(ValueError):
                self.apply(source)
            actual=dict(self.con.execute('SELECT * FROM supplier_edr_profiles').fetchone());actual.pop('last_google_received_at')
            self.assertEqual(actual,before)
        with self.assertRaises(ValueError):
            self.apply(snapshot(row(checked='invalid')))
        actual=dict(self.con.execute('SELECT * FROM supplier_edr_profiles').fetchone());actual.pop('last_google_received_at')
        self.assertEqual(actual,before)

    def test_noop_receipt_advances_without_verification_events_and_missing_row_does_not(self):
        values = row(checked='2026-10-12T17:03:00+03:00',manager='Manager',officer='Original UO')
        values[13], values[14] = 'Verified name', 'Short'
        source=snapshot(values)
        self.assertEqual(self.apply(source)['verification_events'],0)
        first=self.con.execute('SELECT received_at FROM supplier_google_receipts').fetchone()[0]
        result=sync.apply(self.con,source,source['source_fingerprint'],confirmed=True,actor='manual-test',synced_at='2026-10-13T10:01:00+03:00')
        self.assertEqual(result['updated_profiles'],0);self.assertEqual(result['verification_events'],0)
        self.assertEqual(self.con.execute('SELECT received_at FROM supplier_google_receipts').fetchone()[0],'2026-10-13T10:01:00+03:00')
        self.assertNotEqual(first,'2026-10-13T10:01:00+03:00')
        missing=snapshot()
        self.assertEqual(self.apply(missing)['received_suppliers'],0)
        self.assertEqual(self.con.execute('SELECT received_at FROM supplier_google_receipts').fetchone()[0],'2026-10-13T10:01:00+03:00')

    def test_one_second_newer_updates_all_owned_fields_and_receipt_only_after_apply(self):
        source = snapshot(row(checked='12.10.2026 17:03:01', manager='Manager', officer='Checked UO'))
        before = self.con.total_changes
        plan = sync.build_preview(self.con, source)
        self.assertTrue(plan['items'][0]['datetime_gate']['accepted'])
        self.assertEqual(self.con.total_changes,before)
        self.assertEqual(self.con.execute('SELECT last_google_received_at FROM supplier_edr_profiles').fetchone()[0], '')
        self.apply(source)
        profile = self.con.execute('SELECT full_name,short_name,edr_checked_at,edr_officer,last_google_received_at FROM supplier_edr_profiles').fetchone()
        self.assertEqual(tuple(profile), ('ПОВНА НАЗВА','СКОРОЧЕНА НАЗВА','2026-10-12T17:03:01+03:00','Checked UO','2026-10-13T10:00:00+03:00'))
        self.assertEqual(self.apply(source)['verification_events'],0)

    def test_blank_names_preserve_prior_verified_names(self):
        values = row(checked='12.10.2026 17:03:01',manager='Manager');values[13]=values[14]=''
        self.apply(snapshot(values))
        self.assertEqual(tuple(self.con.execute('SELECT full_name,short_name FROM supplier_edr_profiles').fetchone()), ('Verified name','Short'))

    def test_pending_name_and_internal_uo_decision_are_not_population_evidence(self):
        self.con.execute("INSERT INTO submissions(id,supplier_code,supplier_name,date_published,qualification_id) VALUES ('old','00001234','Decided name','2025-10-13','q-old')")
        self.con.execute("INSERT INTO qualifications(id,status,submission_id) VALUES ('q-old','unsuccessful','old')")
        self.con.execute("INSERT INTO submissions(id,supplier_code,supplier_name,date_published,qualification_id) VALUES ('new','00001234','Pending name','2026-10-12','q-new')")
        self.con.execute("INSERT INTO qualifications(id,status,submission_id) VALUES ('q-new','pending','new')")
        self.con.execute("INSERT INTO application_fields(submission_id,protocol_decision,protocol_date,protocol_officer,review_officer) VALUES ('new','admit','2026-10-12','Internal UO','')")
        self.assertEqual(sync._latest_application_names(self.con)['00001234'],'Decided name')
        self.assertIn('00001234',sync._eligible_codes(self.con))
        self.con.execute("DELETE FROM qualifications WHERE id='q-old'")
        self.assertNotIn('00001234',sync._eligible_codes(self.con))

    def test_rejected_application_does_not_replace_verification(self):
        before = sync.current_verification_projections(self.con, ['12345678'])['12345678']
        self.con.execute("INSERT INTO submissions(id,supplier_code,supplier_name,date_published,qualification_id) VALUES ('rejected','12345678','New application','2026-10-13','q-rejected')")
        self.con.execute("INSERT INTO qualifications(id,status,submission_id) VALUES ('q-rejected','unsuccessful','rejected')")
        self.con.execute("INSERT INTO application_fields(submission_id,protocol_decision,protocol_date,protocol_officer,review_officer) VALUES ('rejected','reject','2026-10-13','Reject UO','')")
        after = sync.current_verification_projections(self.con, ['12345678'])['12345678']
        self.assertEqual(after['verification_date'],before['verification_date'])
        self.assertEqual(after['verification_officer'],before['verification_officer'])

    def test_technical_synced_at_is_not_google_receipt_and_migration_is_idempotent(self):
        before = tuple(self.con.execute('SELECT * FROM supplier_edr_profiles').fetchone())
        sync.migrate(self.con);sync.migrate(self.con)
        self.assertEqual(tuple(self.con.execute('SELECT * FROM supplier_edr_profiles').fetchone()),before)
        self.assertEqual(self.con.execute('SELECT last_google_received_at FROM supplier_edr_profiles').fetchone()[0],'')

    def test_numeric_sheet_datetime_survives_snapshot_and_fingerprint_is_type_aware(self):
        values = row(checked=46307 + (17 * 3600 + 3 * 60 + 19) / 86400,manager='Manager')
        raw = snapshot(values)
        self.assertIsInstance(raw['rows'][0]['Дата перевірки'],float)
        values[8] = str(values[8])
        self.assertNotEqual(raw['source_fingerprint'],snapshot(values)['source_fingerprint'])
        self.assertTrue(sync.source_item(raw['rows'][0])['edr_checked_at'].endswith('17:03:19+03:00'))

    def test_grid_reader_preserves_literal_code_and_hidden_verification_seconds(self):
        import server
        header = {'values':[{'formattedValue':h} for h in sync.HEADERS]}
        cells = [{'formattedValue':''} for _ in range(15)]
        cells[1] = {'formattedValue':'00001234', 'effectiveValue':{'numberValue':1234}}
        cells[8] = {'formattedValue':'12.10.2026 17:03:19', 'effectiveValue':{'numberValue':46307.71063657408}}
        payload = {'properties':{'timeZone':'Europe/Kyiv'},
                   'sheets':[{'properties':{'title':'ЮО'}, 'data':[{'rowData':[header,{'values':cells}]}]}]}
        with patch.object(server,'SANDBOX_MODE',False), patch.object(server,'google_edr_effective_enabled',return_value=True), \
             patch.object(server,'_google_access_token',return_value='TEST_ONLY'), \
             patch.object(server.urllib.request,'urlopen',return_value=io.BytesIO(json.dumps(payload).encode())) as opener:
            values = server._google_edr_sheet_values('ЮО')
        self.assertEqual(values[1][1],'00001234')
        self.assertEqual(values[1][8],'12.10.2026 17:03:19')
        self.assertEqual(opener.call_count,1)

    def test_grid_reader_rejects_wrong_sandbox_destination_before_network(self):
        import server
        runtime = SimpleNamespace(SANDBOX_EDR_SPREADSHEET_ID='EXPECTED_SANDBOX')
        with patch.object(server,'SANDBOX_MODE',True), patch.object(server,'SUPPLIER_EDR_SHEET_ID','PROD_OTHER'), \
             patch.object(server,'sandbox_runtime',runtime,create=True), \
             patch.object(server.urllib.request,'urlopen') as opener:
            with self.assertRaises(PermissionError): server._google_edr_sheet_values('ЮО')
            opener.assert_not_called()


if __name__ == '__main__':
    unittest.main()
