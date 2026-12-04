"""Exact supplier identity across the Sandbox EDR CSV HTTP routes."""

import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import sys
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

import server
from supplier_manual_classification import save_many


PASSPORT_MANUAL = 'РР000001'
PASSPORT_AUTO = 'АА000001'
LEADING_ZERO = '00000012'
FOP = '0012345678'
LEGAL = '12345678'
NUMERIC_SUFFIX = '000001'
SUPPLIERS = {
    PASSPORT_MANUAL: ('Passport, manual', 'legal_entity'),
    PASSPORT_AUTO: ('Passport, auto', 'individual_entrepreneur'),
    LEADING_ZERO: ('Leading-zero legal', 'legal_entity'),
    FOP: ('Regular FOP', 'individual_entrepreneur'),
    LEGAL: ('Regular legal', 'legal_entity'),
    NUMERIC_SUFFIX: ('Unclassified numeric suffix', ''),
}
HEADERS = ['Код ЄДРПОУ', 'Стара Назва', 'Старий Статус', 'Старий ПІБ Керівника',
           'Фактична дата перевірки ЄДР', 'Статус Prozorro', 'Дата останньої заявки', 'УО']
API = '/api/supplier-edr-export'
SELECTED = [(PASSPORT_MANUAL,), (PASSPORT_AUTO,), (PASSPORT_MANUAL, PASSPORT_AUTO),
            (LEADING_ZERO,), (FOP, LEGAL), (PASSPORT_MANUAL, PASSPORT_AUTO, LEADING_ZERO, FOP, LEGAL)]
FILTERED = {'legal_entity': [LEADING_ZERO, LEGAL],
            'individual_entrepreneur': sorted([FOP, PASSPORT_AUTO, PASSPORT_MANUAL])}


def seed_suppliers(con, framework):
    for index, (code, (name, entity_type)) in enumerate(SUPPLIERS.items()):
        sid, qid = f'exact-csv-{index}', f'exact-csv-q-{index}'
        subject = {'identifier': {'id': code}, 'address': {'countryCode': 'UA'}, 'legalForm': entity_type}
        received = '2026-11-28T10:00:00+02:00'
        con.execute("""INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,
            qualification_id,raw_json,synced_at) VALUES(?,?,?,?,?,?,?,?)""",
                    (sid, framework, code, name, received, qid, json.dumps({'tenderers': [subject]}), received))
        con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
            VALUES(?,?,?,'active','{}',?)""", (qid, framework, sid, received))
        con.execute("""INSERT INTO supplier_edr_profiles(supplier_code,full_name,edr_status,edr_checked_at,synced_at)
            VALUES(?,?,'Зареєстровано','2026-11-29T12:34:56+02:00',?)""", (code, name, received))
    officer_name = 'Synthetic CSV officer'
    officer_id = con.execute("""INSERT INTO authorized_officers(full_name,active,created_at,updated_at)
        VALUES(?,1,'fixture','fixture')""", (officer_name,)).lastrowid
    save_many(con, [{'supplier_code': PASSPORT_MANUAL, 'expected_revision': 0,
                     'subject_type': 'individual_entrepreneur', 'residency': 'UA'}],
              actor='fixture-admin', officer_id=officer_id, officer_name=officer_name)


class SelectedSupplierCsvTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(server.__file__).resolve().parent
        with patch.dict(os.environ), patch.object(socket, 'getfqdn', socket.getfqdn), patch.object(sys, 'path', list(sys.path)):
            spec = importlib.util.spec_from_file_location('_exact_csv_web_fixture', root / 'validation/web_smoke.py')
            cls.web = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.web)
        cls.addClassCleanup(cls.web.TEMP.cleanup)
        cls.enterClassContext(patch.object(server, 'DB_PATH', Path(cls.web.TEMP.name) / 'test.sqlite3'))
        cls.enterClassContext(patch.object(server, 'AUTH_ENABLED', True))
        with patch.dict(os.environ, {'PQM_RELEASE_SCHEMA_ONLY': '1'}):
            cls.web.fixture()
        with server.db() as con:
            seed_suppliers(con, 'framework')
        http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.addClassCleanup(http.server_close)
        cls.port = http.server_port
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(http.shutdown)

    def csv_response(self, url, codes, **kwargs):
        status, raw, headers = self.web.WebAcceptance.request(self, url, **kwargs)
        self.assertEqual(status, 200, raw)
        self.assertEqual(headers['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('attachment;', headers['Content-Disposition'])
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf'))
        self.assertTrue(raw.endswith(b'\r\n'))
        self.assertNotIn(b'\n', raw.replace(b'\r\n', b''))
        header, *rows = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
        self.assertEqual(header, HEADERS)
        self.assertTrue(all(len(row) == 8 for row in rows))
        self.assertEqual([(row[0], row[1]) for row in rows], [(code, SUPPLIERS[code][0]) for code in sorted(codes)])

    def test_post_selected_preserves_each_literal_identity(self):
        for codes in SELECTED:
            with self.subTest(codes=codes):
                self.csv_response(API, codes, method='POST', data={'supplier_codes': list(codes)})

    def test_get_selected_preserves_each_literal_identity(self):
        for codes in SELECTED:
            with self.subTest(codes=codes):
                query = urlencode({'view': 'edr_monitoring', 'mode': 'selected', 'codes': ','.join(codes)})
                self.csv_response(f'{API}?{query}', codes)

    def test_filtered_csv_and_list_share_the_effective_type(self):
        for entity_type, codes in FILTERED.items():
            with self.subTest(entity_type=entity_type):
                query = urlencode({'entity_type': entity_type})
                status, data, _ = self.web.WebAcceptance.request(self, f'/api/edr-monitoring?{query}')
                self.assertEqual(status, 200, data)
                self.assertEqual(sorted(row['supplier_code'] for row in data['items']), codes)
                self.csv_response(f'{API}?view=edr_monitoring&{query}', codes)
