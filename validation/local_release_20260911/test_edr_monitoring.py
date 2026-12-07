import unittest
import csv
import io
import os
import json
from pathlib import Path
from unittest.mock import patch

import server
import edr_sync_v2


class EdrMonitoringTests(unittest.TestCase):
    def test_active_qualification_does_not_establish_edr_status(self):
        self.assertEqual(edr_sync_v2.active_edr_status('2026-08-31', []), 'Немає інформації')
        self.assertEqual(edr_sync_v2.active_edr_status('', []), 'Немає інформації')
        self.assertEqual(edr_sync_v2.operational_edr_status(
            'Активний', '2026-08-31', [], 'Припинено'), 'Припинено')

    def test_sandbox_active_blank_metadata_regression_cases(self):
        # These are synthetic reproductions of the reported SANDBOX rows, not live DB assertions.
        for supplier_code, active_qualifications, last_application in (
            ('3467208370', 23, ''),
            ('46244393', 4, '2026-09-22'),
        ):
            with self.subTest(supplier_code=supplier_code):
                self.assertGreater(active_qualifications, 0)
                self.assertEqual(edr_sync_v2.active_edr_status('', []), 'Немає інформації')
                source = Path('server.py').read_text(encoding='utf-8')
                projection = source.split('def _edr_monitoring_rows()', 1)[1].split('def _edr_monitoring_dk_map()', 1)[0]
                self.assertIn('"verification_date": checked', projection)
                self.assertNotIn('verification_date": latest_application_date', projection)

    def test_later_authoritative_edr_overrides_admission(self):
        event = {'event_type': 'manual_edr', 'occurred_at': '2026-09-02',
            'officer': 'EDR Officer', 'snapshot_json': '{"edr_status":"Припинено"}'}
        self.assertEqual(edr_sync_v2.active_edr_status('2026-08-31', [event]), 'Припинено')
        self.assertEqual(edr_sync_v2.active_edr_status('2026-09-03', [event]), 'Припинено')

    def test_admission_only_establishes_registered_when_officer_checked_edr(self):
        self.assertEqual(edr_sync_v2.active_edr_status(
            '', [], admission_date='2026-09-03', admission_officer='Authorized UO'), 'Зареєстровано')
        self.assertEqual(edr_sync_v2.active_edr_status(
            '', [], 'Припинено', '2026-08-01', '2026-09-04', ''), 'Припинено')

    def test_legacy_factual_evidence_requires_configured_spreadsheet_and_provenance(self):
        digest = 'a' * 64
        for configured in ('sandbox-registry', 'prod-registry'):
            with self.subTest(configured=configured):
                snapshot = {
                    'source': 'legacy_google_registry', 'verification_date': '2026-09-02',
                    'verification_officer': 'Actual Officer', 'source_tab': 'ФОП',
                    'source_row': 12, 'source_digest': digest,
                    'factual_edr_status': 'Припинено',
                    'factual_spreadsheet_id': configured,
                    'factual_source_tab': 'ФОП', 'factual_source_row': 12,
                    'factual_source_digest': digest, 'factual_provenance_version': 1,
                }
                event = {'id': 1, 'event_type': 'legacy_google_registry',
                         'source': 'legacy_google_registry', 'occurred_at': '2026-09-02',
                         'officer': 'Actual Officer', 'source_sheet': 'ФОП',
                         'source_row': 12, 'snapshot_json': json.dumps(snapshot)}
                def projected():
                    return edr_sync_v2.active_edr_status('2026-09-01', [event])
                with patch.dict(os.environ, {'PQM_GOOGLE_REGISTRY_SPREADSHEET_ID': configured}):
                    for status in edr_sync_v2.LEGACY_GOOGLE_FACTUAL_STATUSES:
                        snapshot['factual_edr_status'] = status
                        event['snapshot_json'] = json.dumps(snapshot)
                        self.assertEqual(projected(), status)
                    snapshot['factual_edr_status'] = 'Зареєстровано'
                    event['snapshot_json'] = json.dumps(snapshot)
                    self.assertEqual(projected(), 'Немає інформації')
                    snapshot['factual_edr_status'] = 'Неактуально'
                    event['snapshot_json'] = json.dumps(snapshot)
                    self.assertEqual(projected(), 'Немає інформації')
                    snapshot['factual_edr_status'] = 'Припинено'
                    snapshot['factual_source_digest'] = ''
                    event['snapshot_json'] = json.dumps(snapshot)
                    self.assertEqual(projected(), 'Немає інформації')
                    snapshot['factual_source_digest'] = digest
                    event['snapshot_json'] = json.dumps(snapshot)
                    event['event_type'] = 'manual_edr'
                    self.assertEqual(projected(), 'Немає інформації')
                    event['event_type'] = 'legacy_google_registry'
                    snapshot.pop('factual_edr_status')
                    event['snapshot_json'] = json.dumps(snapshot)
                    self.assertEqual(projected(), 'Немає інформації')
                    snapshot['factual_edr_status'] = 'Припинено'
                    event['snapshot_json'] = json.dumps(snapshot)
                with patch.dict(os.environ, {'PQM_GOOGLE_REGISTRY_SPREADSHEET_ID': 'wrong-registry'}):
                    self.assertEqual(projected(), 'Немає інформації')
                with patch.dict(os.environ, {'PQM_GOOGLE_REGISTRY_SPREADSHEET_ID': ''}):
                    self.assertEqual(projected(), 'Немає інформації')

    def test_current_operational_edr_status_preserves_historical_evidence(self):
        later = {'event_type': 'manual_edr', 'occurred_at': '2026-09-03',
                 'snapshot_json': '{"edr_status":"Припинено"}'}
        self.assertEqual(edr_sync_v2.operational_edr_status(
            'Активний','2026-09-02',[],'Припинено'),'Припинено')
        self.assertEqual(edr_sync_v2.operational_edr_status(
            'Активний','2026-09-02',[later],'Зареєстровано'),'Припинено')
        for status in ('Неактивний','Ще не в реєстрі'):
            with self.subTest(status=status):
                self.assertEqual(edr_sync_v2.operational_edr_status(
                    status,'2026-09-02',[later],'Припинено'),'Неактуально')
                self.assertEqual(edr_sync_v2.freshness_state(status,'')['marker'],'🟣 Неактуально')

    def test_google_note_search_sort_and_filtered_export_population(self):
        rows = [dict(self.rows()[0], google_note='Zulu unique note'),
                dict(self.rows()[1], google_note='Alpha unique note')]
        with patch.object(server, '_edr_monitoring_rows', return_value=rows):
            matched = server.list_edr_monitoring({'search': ['ZULU UNIQUE'], 'page': ['1']})
            codes = server.edr_monitoring_filtered_codes({'search': ['ZULU UNIQUE']})
            ascending = server.list_edr_monitoring({'sort': ['google_note'], 'direction': ['asc']})
            descending = server.list_edr_monitoring({'sort': ['google_note'], 'direction': ['desc']})
        self.assertEqual(matched['total'], 1)
        self.assertEqual(matched['kpis'], {'gt90': 1})
        self.assertEqual(codes, ['001'])
        self.assertEqual([r['supplier_code'] for r in ascending['items']], ['002', '001'])
        self.assertEqual([r['supplier_code'] for r in descending['items']], ['001', '002'])
        where, args = server._edr_monitoring_filters({'search': ['UNIQUE']})
        self.assertIn("COALESCE(google_note,'')", where)
        self.assertEqual(args, ['unique'] * 4)

    def test_google_notes_are_separate_read_only_snapshot_projection(self):
        source = Path('server.py').read_text(encoding='utf-8')
        projection = source.split('def _edr_monitoring_rows()', 1)[1].split('def _edr_monitoring_dk_map()', 1)[0]
        self.assertIn('"google_note": str(profile.get("edr_notes") or "").strip()', projection)
        self.assertNotIn('FROM supplier_notes', projection)
        import edr_sync_v2
        self.assertEqual(edr_sync_v2.source_item({'Примітки': ' source note '})['edr_notes'], 'source note')
        app = Path('app.js').read_text(encoding='utf-8')
        html = Path('index.html').read_text(encoding='utf-8')
        renderer = app.split('async function loadEdrMonitoring()', 1)[1].split('\n', 1)[0]
        self.assertIn('note=item.google_note?', renderer)
        self.assertIn('openGoogleNote(item)', renderer)
        self.assertIn('data-edr-column="google_note"', renderer)
        self.assertIn('data-edr-column="google_note" data-edr-sort="google_note">Примітка з Google', html)
        self.assertNotIn('openSupplierNote(', renderer)
        dialog = html.split('id="googleNoteDialog"', 1)[1].split('</dialog>', 1)[0]
        self.assertNotIn('textarea', dialog)
        self.assertNotIn('Зберегти', dialog)
        self.assertIn('Примітка з Google', app)

    def rows(self):
        return [
            {"supplier_code": "001", "supplier_name": "Active supplier", "manager_name": "Manager A",
             "edr_full_name": "Active supplier LLC", "edr_short_name": "AS LLC",
             "edr_status": "Зареєстровано", "prozorro_status": "Активний", "freshness": "gt90",
             "verification_date": "2026-01-01", "verification_officer": "УО 1",
             "last_admission_date": "2025-01-01", "latest_application_date": "2026-09-10", "termination_details": "",
             "termination_record_date": "", "termination_record_number": "",
             "verification_event_type": "google_clarity", "verification_source": "Google"},
            {"supplier_code": "002", "supplier_name": "Inactive supplier", "manager_name": "Manager B",
             "edr_full_name": "Inactive supplier LLC", "edr_short_name": "",
             "edr_status": "Припинено", "prozorro_status": "Неактивний", "freshness": "not_current",
             "verification_date": "2026-09-01", "verification_officer": "УО 2",
             "last_admission_date": "2026-09-12", "latest_application_date": "2025-01-01", "termination_details": "record",
             "termination_record_date": "2026-08-01", "termination_record_number": "7",
             "verification_event_type": "google_clarity", "verification_source": "Google"},
        ]

    def test_lightweight_projection_filters_and_kpi_without_dossier_counts(self):
        with patch.object(server, "_edr_monitoring_rows", return_value=self.rows()):
            result = server.list_edr_monitoring({"freshness": ["gt90"], "page": ["1"], "size": ["100"]})
        self.assertEqual([row["supplier_code"] for row in result["items"]], ["001"])
        self.assertEqual(result["kpis"], {"gt90": 1, "not_current": 1})
        self.assertNotIn("applications_count", result["items"][0])
        self.assertNotIn("qualifications_count", result["items"][0])

    def test_kpi_facets_follow_context_but_ignore_selected_freshness(self):
        with patch.object(server, "_edr_monitoring_rows", return_value=self.rows()):
            result = server.list_edr_monitoring({"edr_status": ["Припинено"], "freshness": ["gt90"], "page": ["1"]})
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["kpis"], {"not_current": 1})

    def test_status_multiselect_is_or_within_dimension_and_and_across_dimensions(self):
        with patch.object(server, "_edr_monitoring_rows", return_value=self.rows()):
            both = server.list_edr_monitoring({"edr_status": ["Зареєстровано,Припинено"], "page": ["1"]})
            narrowed = server.list_edr_monitoring({"edr_status": ["Зареєстровано,Припинено"],
                                                   "prozorro_status": ["Активний"], "page": ["1"]})
        self.assertEqual(both["total"], 2)
        self.assertEqual(both["kpis"], {"gt90": 1, "not_current": 1})
        self.assertEqual([row["supplier_code"] for row in narrowed["items"]], ["001"])

    def test_sql_filter_builder_accepts_repeated_and_comma_separated_statuses(self):
        where, args = server._edr_monitoring_filters({"edr_status": ["Припинено", "В стані припинення"],
                                                       "prozorro_status": ["Активний,Призупинений"]})
        self.assertIn("edr_status IN (?,?)", where)
        self.assertIn("prozorro_status IN (?,?)", where)
        self.assertEqual(args, ["Активний", "Призупинений", "Припинено", "В стані припинення"])

    def test_latest_application_range_and_selected_codes_are_server_side(self):
        with patch.object(server, "_edr_monitoring_rows", return_value=self.rows()):
            result = server.list_edr_monitoring({"application_from": ["2026-09-01"], "page": ["1"]})
            codes = server.edr_monitoring_filtered_codes({"prozorro_status": ["Неактивний"]})
        self.assertEqual(result["total"], 1)
        self.assertEqual(codes, ["002"])

    def test_sorting_is_server_side_and_name_completeness_uses_edr_fields(self):
        with patch.object(server, "_edr_monitoring_rows", return_value=self.rows()):
            descending = server.list_edr_monitoring({"sort": ["supplier_code"], "direction": ["desc"], "page": ["1"]})
            incomplete = server.list_edr_monitoring({"edr_names": ["missing_any"], "page": ["1"]})
        self.assertEqual([row["supplier_code"] for row in descending["items"]], ["002", "001"])
        self.assertEqual([row["supplier_code"] for row in incomplete["items"]], ["002"])

    def test_independent_name_filters_compose_with_quick_filter_and_export(self):
        rows=[dict(self.rows()[0],supplier_code='46130719',edr_full_name='',edr_short_name=''),
              dict(self.rows()[0],supplier_code='002',edr_full_name='Повна',edr_short_name=''),
              dict(self.rows()[0],supplier_code='003',edr_full_name='',edr_short_name='Коротка')]
        with patch.object(server,'_edr_monitoring_rows',return_value=rows):
            params={'edr_full_name':['missing'],'edr_short_name':['missing'],'edr_names':['missing_any']}
            self.assertEqual(server.list_edr_monitoring(params)['total'],1)
            self.assertEqual(server.edr_monitoring_filtered_codes(params),['46130719'])

    def test_missing_names_filter_combines_with_existing_filters_and_exact_export_codes(self):
        # The historical CSV runner reads the public type; the current
        # projection uses the internal effective type. Both represent the
        # same classification in this fixture, including the nonmatching FOP.
        template = self.rows()[0]
        rows = [
            dict(template, supplier_code=code, entity_type=kind, _entity_type=kind,
                 edr_full_name=full, edr_short_name=short, prozorro_status=status)
            for code, kind, full, short, status in (
                ("46130719", "legal_entity", " — ", "null", "Активний"),
                ("33333333", "legal_entity", "Назва", " ", "Неактивний"),
                ("44444444", "legal_entity", "Назва", "Коротка", "Активний"),
                ("55555555", "individual_entrepreneur", "", "", "Активний"),
            )
        ]
        params = {"edr_names": ["missing_any"], "prozorro_status": ["Активний"],
                  "application_from": ["2026-09-01"], "entity_type": ["legal_entity"]}
        with patch.object(server, "_edr_monitoring_rows", return_value=rows):
            listing = server.list_edr_monitoring(params)
            codes = server.edr_monitoring_filtered_codes(params)
            exported = list(csv.reader(io.StringIO(
                server.edr_monitoring_export_csv(codes).decode("utf-8-sig"))))
        self.assertEqual(listing["total"], 1)
        self.assertEqual(codes, ["46130719"])
        self.assertEqual([row[0] for row in exported[1:]], codes)
        self.assertEqual(server._edr_monitoring_name("  null  "), "")
        self.assertEqual(server._edr_monitoring_name(" — "), "")
        self.assertEqual(server._edr_monitoring_name("  "), "")

    def test_registered_status_has_one_option_and_matches_legacy_and_canonical_rows(self):
        rows = [dict(self.rows()[0], supplier_code="001", edr_status="Зареєстровано"),
                dict(self.rows()[0], supplier_code="002", edr_status="✅ Зареєстровано"),
                dict(self.rows()[0], supplier_code="004", edr_status="✅Зареєстровано"),
                dict(self.rows()[0], supplier_code="003", edr_status="Припинено")]
        with patch.object(server, "_edr_monitoring_rows", return_value=rows):
            listing = server.list_edr_monitoring({"edr_status": ["Зареєстровано"]})
            legacy_selection = server.edr_monitoring_filtered_codes({"edr_status": ["✅ Зареєстровано"]})
            terminated = server.edr_monitoring_filtered_codes({"edr_status": ["Припинено"]})
        self.assertEqual(listing["edr_statuses"].count("Зареєстровано"), 1)
        self.assertNotIn("✅ Зареєстровано", listing["edr_statuses"])
        self.assertEqual({row["supplier_code"] for row in listing["items"]}, {"001", "002", "004"})
        self.assertEqual(legacy_selection, ["001", "002", "004"])
        self.assertEqual(terminated, ["003"])
        self.assertEqual(server._edr_monitoring_status("✅ Зареєстровано"), "Зареєстровано")
        self.assertEqual(server._edr_monitoring_status("⚪️ Неактуально"), "Неактуально")
        self.assertEqual(server._edr_monitoring_status("⚪️ Немає інформації"), "Немає інформації")
        self.assertEqual(server._edr_monitoring_status("Порушено справу про банкрутство"),
                         "Порушено справу про банкрутство")

    def test_freshness_business_sort_order(self):
        expected = ["not_checked", "gt90", "gt60", "gt30", "lt30", "not_current"]
        rows = []
        for index, bucket in enumerate(reversed(expected)):
            row = dict(self.rows()[0], supplier_code=str(index), freshness=bucket)
            rows.append(row)
        with patch.object(server, "_edr_monitoring_rows", return_value=rows):
            result = server.list_edr_monitoring({"sort": ["freshness"], "direction": ["asc"], "page": ["1"]})
        self.assertEqual([row["freshness"] for row in result["items"]], expected)

    def test_ui_has_separate_operational_register_and_single_export(self):
        html = Path("index.html").read_text(encoding="utf-8")
        app = Path("app.js").read_text(encoding="utf-8")
        styles = Path("styles.css").read_text(encoding="utf-8")
        final_styles = Path("ui_final.css").read_text(encoding="utf-8")
        self.assertIn('id="edrMonitoringView"', html)
        self.assertIn('id="edrMonitoringView" class="module-view data-module-shell"', html)
        self.assertIn('edr-monitoring-table-card data-module-table', html)
        self.assertIn('id="edrMonitoringExport"', html)
        self.assertIn('Дата останньої заявки', html)
        self.assertIn('id="edrMonitoringApplicationFrom"', html)
        self.assertNotIn('id="edrMonitoringAdmissionFrom"', html)
        self.assertIn("edrMonitoringSelected=new Set()", app)
        self.assertIn("view:'edr_monitoring'", app)
        self.assertIn("'Зареєстровано':'✅ Зареєстровано'", app)
        self.assertIn('data-edr-sort="supplier_name"', html)
        self.assertIn('id="edrMonitoringNames"', html)
        self.assertIn('id="edrMonitoringFullName"', html)
        self.assertIn('id="edrMonitoringShortName"', html)
        self.assertNotIn('id="edrMonitoringMissingNames"', html)
        self.assertIn('<option value="missing_any">Потребують заповнення</option>', html)
        panel = html.split('<aside id="edrMonitoringFilterPanel"', 1)[1].split('</aside>', 1)[0]
        header = panel.split('<header class="edr-monitoring-filter-header', 1)[1].split('</header>', 1)[0]
        names_section = panel.split('data-edr-filter-section="edr_names"', 1)[1].split('</section>', 1)[0]
        self.assertIn('id="edrMonitoringReset"', header,
                      'reset stays in the fixed drawer header, independent of the scrolling filters')
        self.assertIn('id="edrMonitoringNames"', names_section,
                      'the EDR names control remains in its matching filter section')
        self.assertIn('grid-template-rows:auto minmax(0,1fr)', final_styles)
        self.assertIn('.edr-monitoring-filter-fields{', final_styles)
        self.assertIn('overflow:auto', final_styles.split('.edr-monitoring-filter-fields{', 1)[1].split('}', 1)[0],
                      'only the drawer fields scroll; the header remains outside the scroll region')
        reset_handler = next(line for line in app.splitlines()
                             if line.startswith("$('#edrMonitoringReset').onclick="))
        for control_id in ('edrMonitoringSearch', 'edrMonitoringDk',
                           'edrMonitoringNames', 'edrMonitoringFreshness',
                           'edrMonitoringVerifiedFrom', 'edrMonitoringVerifiedTo',
                           'edrMonitoringApplicationFrom', 'edrMonitoringApplicationTo'):
            self.assertIn(f"$('#{control_id}').value", reset_handler,
                          f'reset clears {control_id}')
        self.assertIn("setAppliedFilterValue('edrMonitoringType','')", reset_handler,
                      'reset clears both displayed and applied entity type')
        self.assertIn('Object.values(edrMonitoringStatusSelections).forEach(selection=>selection.clear())',
                      reset_handler, 'reset also clears both status multi-selects')
        self.assertIn('updateEdrMonitoringFilters();loadEdrMonitoring()', reset_handler,
                      'reset clears filters and refreshes the register')
        self.assertIn("$('#edrMonitoringReset').onclick=()=>{", app)
        self.assertIn('resetEdrMonitoringBase()', app)
        names_params = next(line for line in app.splitlines()
                            if line.startswith('function edrMonitoringParams()'))
        self.assertIn("edr_names:$('#edrMonitoringNames').value", names_params)
        names_binding = next(line for line in app.splitlines()
                             if "'edrMonitoringNames'" in line and '.forEach(id=>' in line
                             and '.onchange=function(){applyEdrMonitoringMonoFilter(this)}' in line)
        self.assertIn("'edrMonitoringNames'", names_binding,
                      'the names control is bound with the other mono filters')
        names_handler = next(line for line in app.splitlines()
                             if line.startswith('function applyEdrMonitoringMonoFilter('))
        self.assertIn('saveEdrMonitoringFilters();updateEdrMonitoringFilters();loadEdrMonitoring()', names_handler)
        query_loader = next(line for line in app.splitlines()
                            if line.startswith('async function edrMonitoringLatestResponse()'))
        self.assertIn('new URLSearchParams(edrMonitoringParams()).toString()', query_loader)
        self.assertIn('`${API}/edr-monitoring?${query}`', query_loader,
                      'the selected names filter is included in the registry request')
        self.assertLess(html.index('data-edr-column="supplier_name" data-edr-sort="supplier_name"'),
                        html.index('data-edr-column="edr_full_name" data-edr-sort="edr_full_name"'))
        self.assertLess(html.index('data-edr-column="edr_short_name" data-edr-sort="edr_short_name"'),
                        html.index('data-edr-column="manager_name" data-edr-sort="manager_name"'))
        self.assertNotIn("$('#edrMonitoringMissingNames').onclick", app)
        self.assertIn("['edr_full_name',item.edr_full_name]", app)
        self.assertIn("['edr_short_name',item.edr_short_name]", app)
        export_route = Path('server.py').read_text(encoding='utf-8').split(
            'if parsed.path == "/api/supplier-edr-export":', 1)[1]
        self.assertIn('"edr_names", "edr_full_name", "edr_short_name", "freshness"', export_route)
        self.assertIn("restoreEdrMonitoringFilters();", app)
        self.assertIn("saveEdrMonitoringFilters();const sequence", app)
        self.assertIn("localStorage.removeItem(edrMonitoringStorageKey)", app)
        self.assertNotIn("edrMonitoringSelected:[...", app)
        self.assertIn('id="edrMonitoringChips"', html)
        self.assertIn("syncSharedFilterPresentation($('#edrMonitoringView'))", app)
        self.assertIn("#queueFilterChips button,.edr-monitoring-chips button", styles)
        self.assertIn(".data-module-table>:is(.supplier-table-scroll,.table-scroll)", styles)

    def test_monitoring_export_uses_exact_filtered_population_and_existing_contract(self):
        with patch.object(server, "_edr_monitoring_rows", return_value=self.rows()):
            raw = server.edr_monitoring_export_csv(["001"])
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        self.assertEqual(rows[0], server.EDR_EXPORT_HEADERS)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "001")


if __name__ == "__main__":
    unittest.main()
