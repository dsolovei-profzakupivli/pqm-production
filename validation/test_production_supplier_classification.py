"""Synthetic regression fixtures for the standalone Production classification package."""

import base64
from contextlib import closing, redirect_stdout
from http.client import HTTPResponse
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / 'migrations' / 'supplier_classification_v1.json'
PASSWORD = 'synthetic-classification-only'
LEGAL = '01234567'
FOP = '0123456789'
PASSPORT = 'КР935355'


class MemoryConnection:
    def __init__(self, source):
        self.input = io.BytesIO(source)
        self.output = io.BytesIO()

    def makefile(self, mode, *args):
        return self.input

    def sendall(self, data):
        self.output.write(data)


def request(server, method, path, *, payload=None, username='fixture-officer', headers=None, body=None):
    if body is None:
        body = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else b''
    headers = {key: value for key, value in (headers or {}).items()
               if key.lower() not in {'host', 'content-length', 'connection'}}
    if username:
        headers['Authorization'] = 'Basic ' + base64.b64encode(f'{username}:{PASSWORD}'.encode()).decode()
    headers.update({'Host': 'localhost', 'Connection': 'close', 'Content-Length': str(len(body))})
    head = '\r\n'.join([f'{method} {path} HTTP/1.1', *(f'{key}: {value}' for key, value in headers.items()), '', ''])
    connection = MemoryConnection(head.encode('latin1') + body)
    server.Handler(connection, ('127.0.0.1', 0), None)
    connection.input = io.BytesIO(connection.output.getvalue())
    response = HTTPResponse(connection)
    response.begin()
    return response.status, dict(response.getheaders()), response.read()


def prepare_database(server):
    server.init_db()
    server.init_reference_tables(server.DB_PATH)
    with server.db() as con:
        for fid, dk, category in [('f', '12345678-9', 'Категорія А'), ('g', None, '')]:
            con.execute('INSERT INTO frameworks(id,pretty_id,dk_code,raw_json,synced_at) VALUES (?,?,?,?,?)',
                        (fid, fid.upper(), dk, '{}', 'fixture'))
            con.execute('INSERT INTO framework_officers(framework_id,officer,category,synced_at) VALUES (?,?,?,?)',
                        (fid, 'УО Production', category, 'fixture'))
        con.execute("""INSERT INTO framework_service_directory(pretty_id,framework_id,responsible_officer,synced_at,source)
                    VALUES('F','f','УО V32','fixture','PQM')""")
        for officer, active in [('УО тестування', 1), ('УО неактивна', 0), ('УО заборонена', 1)]:
            con.execute('INSERT INTO authorized_officers(full_name,active,created_at,updated_at) VALUES (?,?,?,?)',
                        (officer, active, 'fixture', 'fixture'))
        officers = dict(con.execute('SELECT full_name,id FROM authorized_officers'))
        for user, role, officer in [('fixture-officer','officer','УО тестування'),
                                    ('fixture-inactive','officer','УО неактивна'),
                                    ('fixture-denied','officer','УО заборонена'),
                                    ('fixture-admin','admin',None), ('fixture-viewer','viewer',None)]:
            con.execute('INSERT INTO auth_users(username,password_hash,role,officer_id,created_at,updated_at,created_by) VALUES(?,?,?,?,?,?,?)',
                        (user, PASSWORD, role, officers.get(officer), 'fixture', 'fixture', 'fixture'))
        con.execute("INSERT INTO auth_roles VALUES('fixture_deny','Test','officer',1,0,'fixture','fixture')")
        con.execute("INSERT INTO auth_user_roles VALUES('fixture-denied','fixture_deny','fixture','fixture')")
        con.execute("INSERT INTO auth_role_permissions VALUES('fixture_deny','suppliers.classification',0,'fixture','fixture')")
        for sid, fid, code, nature, date, status, protocol, review in [
            ('legal', 'f', LEGAL, 'legal_entity', '2026-12-06', 'active', 'УО окремо', 'УО розгляду'),
            ('fop', 'f', FOP, 'individual_entrepreneur', '2026-12-06', None, '', 'УО розгляду'),
            ('unknown', 'g', PASSPORT, '', '2026-12-07', 'unsuccessful', '', ''),
            ('old-status', 'g', '00000009', 'legal_entity', '2026-12-08', 'withdrawn', '', ''),
        ]:
            raw = {'tenderers': [{'identifier': {'id': code}, 'legalForm': nature, 'address': {'countryCode': 'UA'}}]}
            con.execute('INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at) VALUES (?,?,?,?,?,?,?,?)',
                        (sid, fid, f'Заявка {sid}', code, date + 'T10:00:00Z', sid if status else None, json.dumps(raw), date))
            if status:
                con.execute('INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES(?,?,?,?,?,?)',
                            (sid, fid, sid, status, '{}', date))
            con.execute('''INSERT INTO application_fields(submission_id,protocol_officer,review_officer,
                protocol_number,protocol_decision) VALUES(?,?,?,?,?)''',
                        (sid, protocol, review, '100' if sid == 'legal' else '',
                         {'legal':'admit','unknown':'reject'}.get(sid,'')))


def configure(temp):
    os.environ.update(PQM_ENV='local', PQM_SANDBOX='0', PQM_DATA_DIR=temp,
                      PQM_DB_PATH=str(Path(temp) / 'fixture.sqlite3'), PQM_AUTH_ENABLED='1',
                      PQM_ENABLE_SCHEDULER='0', PQM_ENABLE_GOOGLE='0', PQM_RELEASE_SCHEMA_ONLY='1')
    sys.path.insert(0, str(ROOT))
    import server
    server.AUTH_SESSIONS.clear()
    server.DB_PATH = Path(temp) / 'fixture.sqlite3'
    prepare_database(server)
    return server


def migrate(server, temp):
    from migrations.additive import migrate as apply
    return apply(server.DB_PATH, json.loads(MIGRATION.read_text(encoding='utf-8')), Path(temp) / 'backups')


def mapping(**values):
    return {key: [value] for key, value in values.items()}


class ProductionSupplierClassification(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory(prefix='pqm-prod-classification-'))
        self.temp = Path(temp)
        self.enterContext(patch.dict(os.environ))
        self.enterContext(patch.object(socket, 'getfqdn', side_effect=lambda name='': name or 'localhost'))
        self.enterContext(patch.object(socket.socket, 'connect', side_effect=AssertionError('Test forbids network')))
        self.enterContext(patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('Test forbids network')))
        self.server = configure(temp)

    def call(self, method, path, expected, *, user='fixture-officer', **kwargs):
        status, headers, raw = request(self.server, method, path, username=user, **kwargs)
        self.assertEqual(status, expected, raw[:500])
        self.assertIn('application/json', headers['Content-Type'])
        return json.loads(raw)

    def parity(self, expected, **filters):
        params = mapping(**filters)
        listing = self.server.list_applications(params)
        selection = self.server.application_selection(params)
        stats = self.server.application_stats(params)
        self.assertEqual({row['id'] for row in listing['items']}, expected)
        self.assertEqual({row['id'] for row in selection['items']}, expected)
        self.assertEqual((listing['total'], selection['total'], stats['applications']), (len(expected),) * 3)

    def distribution(self, expected_ids, kind):
        filters = {'entity_type':kind, 'date_from':'2026-12-06', 'date_to':'2026-12-07'}
        self.parity(expected_ids, **filters)
        summary = self.call('GET','/api/uo-work-queue?'+urlencode({'summary':'application-statistics',**filters}),200)
        self.assertEqual(summary['totals']['total'], len(expected_ids))
        self.assertEqual(sum(row['submitted'] for row in summary['trend']), len(expected_ids))
        self.assertEqual(sum(row['total'] for row in summary['items']), len(expected_ids))
        self.assertTrue(all(row['entity_type'] == kind for row in summary['items']))

    def test_migrate_backup_fingerprints_partial_schema_and_rollback(self):
        from migrations import additive
        with self.server.db() as con:
            before = additive.fingerprints(con)[1]
        first = migrate(self.server, self.temp)
        self.assertEqual(len(first['applied_statements']), 3)
        self.assertEqual(first['before'], first['after'])
        self.assertTrue(first['existing_data_identical'])
        self.assertEqual(first['foreign_key_violations'], 0)
        self.assertEqual(migrate(self.server, self.temp)['applied_statements'], [])
        backup = Path(first['backup_path'])
        self.assertEqual(first['backup_sha256'], additive.sha(backup))
        restored = self.temp / 'rollback.sqlite3'
        with closing(sqlite3.connect(backup)) as source, closing(sqlite3.connect(restored)) as destination:
            source.backup(destination)
            self.assertEqual(additive.fingerprints(destination)[1], before)
            self.assertEqual(additive.verify(destination)['integrity'], 'ok')
        target = json.loads(MIGRATION.read_text(encoding='utf-8'))
        with self.server.db() as con:
            con.execute('DROP INDEX ix_supplier_manual_classification_events_code')
        self.assertEqual(len(migrate(self.server, self.temp)['applied_statements']), 1)
        with self.server.db() as con:
            con.execute('DROP TABLE supplier_manual_classification_events')
            con.execute('DROP TABLE supplier_manual_classifications')
            con.execute('CREATE TABLE supplier_manual_classifications(supplier_code TEXT PRIMARY KEY)')
            before_invalid = additive.fingerprints(con)[1]
        with self.assertRaisesRegex(RuntimeError, 'Incompatible table'):
            migrate(self.server, self.temp)
        with self.server.db() as con:
            self.assertEqual(additive.fingerprints(con)[1], before_invalid)
            con.execute('DROP TABLE supplier_manual_classifications')
        original = additive.verify
        with closing(sqlite3.connect(restored)) as check:
            verified = original(check)
        with patch.object(additive, 'verify', side_effect=[verified] * 2 + [RuntimeError('forced after DDL')]):
            with self.assertRaisesRegex(RuntimeError, 'forced after DDL'):
                additive.migrate(self.server.DB_PATH, target, self.temp / 'rollback-backups')
        with self.server.db() as con:
            self.assertEqual(additive.fingerprints(con)[1], before)

    def test_routes_permissions_and_atomic_bulk(self):
        from urllib.parse import quote
        path = f'/api/suppliers/{LEGAL}/classification'
        details = f'/api/supplier-classifications/{LEGAL}'
        payload = {'operation':'set','expected_revision':0,'subject_type':'individual_entrepreneur','residency':'UA'}
        self.call('GET', details, 503)
        migrate(self.server, self.temp)
        self.call('GET', details, 401, user=None)
        self.call('GET', '/api/supplier-classifications/absent', 404)
        self.assertEqual(self.call('GET', details, 200, user='fixture-viewer')['effective']['subject_type'], 'legal_entity')
        for user in ['fixture-viewer', 'fixture-denied', 'fixture-inactive', 'fixture-admin']:
            self.call('POST', path, 403, payload=payload, user=user)
        self.call('POST', path, 413, body=b'x' * 1_000_001)
        self.call('POST', path, 400, payload={**payload,'unknown':True})
        self.distribution({'legal'}, 'legal_entity')
        self.call('POST', path, 200, payload=payload)
        self.call('POST', path, 409, payload=payload)
        self.call('POST', path, 409, payload={**payload,'expected_revision':1})
        self.distribution({'fop', 'legal'}, 'individual_entrepreneur')
        self.call('POST', path, 200, payload={**payload,'expected_revision':1,'subject_type':'legal_entity','residency':'nonresident','confirm_replace':True})
        self.distribution({'legal'}, 'foreign_legal_entity')
        self.parity({'legal'}, entity_type='foreign_legal_entity',status='active')
        self.call('POST', path, 200, payload={'operation':'cancel','expected_revision':2})
        self.distribution({'legal'}, 'legal_entity')
        self.parity({'legal'}, entity_type='legal_entity',status='active',protocol_number='100')
        self.assertEqual([x['action'] for x in self.call('GET', details, 200)['history']], ['cancel','change','set'])
        unknown = self.call('GET', '/api/supplier-classifications/'+quote(PASSPORT), 200)
        self.assertEqual(unknown['effective']['subject_type'], 'unknown')
        bulk = '/api/supplier-classifications/bulk/'
        proposal = {'subject_type':'legal_entity','residency':'UA'}
        rows = self.call('POST', bulk+'preview', 200, payload={'supplier_codes':[FOP,PASSPORT],**proposal})['items']
        self.assertEqual([x['supplier_code'] for x in rows], [FOP,PASSPORT])
        good = [{'supplier_code':row['supplier_code'],'expected_revision':row['expected_revision'],**proposal} for row in rows]
        self.call('POST', bulk+'apply', 409, payload={'decisions':[good[0],{**good[1],'expected_revision':5}]})
        self.parity({'fop'}, entity_type='individual_entrepreneur')
        self.assertEqual(self.call('POST', bulk+'apply', 200, payload={'decisions':good})['changed_count'], 2)
        cancelled = self.call('POST', bulk+'preview', 200, payload={'supplier_codes':[FOP,PASSPORT],'operation':'cancel'})['items']
        revisions = [{key:row[key] for key in ['supplier_code','expected_revision']} for row in cancelled]
        self.call('POST', bulk+'apply', 400, payload={'operation':'cancel','decisions':revisions})
        self.call('POST', bulk+'apply', 200, payload={'operation':'cancel','decisions':revisions,'confirm_replace':True})
        self.parity({'unknown'}, entity_type='unknown',dk_code='__missing__',category='__missing__')
        self.distribution({'unknown'}, 'unknown')

    def test_statistics_projection_and_drilldowns_match_exact_ids(self):
        migrate(self.server, self.temp)
        self.parity({'legal','fop','unknown','old-status'})
        self.parity({'legal','fop','unknown'}, actual_status='1')
        self.parity({'fop'}, protocol_officer='УО V32',status='pending')
        self.parity({'fop'}, officer='уо v32',status='Очікує рішення')
        self.parity(set(), officer='УО Production',status='Очікує рішення')
        self.parity({'legal'}, protocol_card_officer='уо окремо',status='active',actual_status='1')
        self.parity({'legal'}, review_officer='УО розгляду',category='Категорія А',dk_code='12345678-9')
        self.parity({'unknown'}, review_officer='__unassigned__',status='unsuccessful')
        for params, expected in [
            ({'entity_type':'legal_entity','status':'active'}, {'legal'}),
            ({'entity_type':'individual_entrepreneur','protocol_officer':'УО V32'}, {'fop'}),
            ({'entity_type':'unknown','category':'__missing__','dk_code':'__missing__'}, {'unknown'}),
        ]:
            stat_params = {k:v for k,v in params.items() if k != 'status'}
            stat_params.setdefault('date_to','2026-12-07')
            stats = self.call('GET','/api/uo-work-queue?'+urlencode({'summary':'application-statistics',**stat_params}),200)
            self.assertEqual(stats['totals']['total'],len(expected))
            self.assertEqual(sum(item['submitted'] for item in stats['trend']),len(expected))
            self.assertEqual(sum(item['total'] for item in stats['items']),len(expected))
            self.assertEqual(len({group['review_officer'] for group in stats['items']}), 1)
            query = urlencode({**stat_params,**params,'actual_status':'1'})
            list_response = self.call('GET','/api/applications?'+query,200)
            selection = self.call('GET','/api/applications/selection?'+query,200)
            kpi = self.call('GET','/api/stats?'+query,200)
            self.assertEqual({item['id'] for item in list_response['items']},expected)
            self.assertEqual({item['id'] for item in selection['items']},expected)
            self.assertEqual(kpi['applications'],len(expected))
        for path in ['/api/applications','/api/applications/selection','/api/stats','/api/uo-work-queue']:
            self.call('GET',path+'?entity_type=invalid&summary=application-statistics',400)

    def test_protocol_cards_keep_exact_members_through_formatting_and_roster_collisions(self):
        migrate(self.server, self.temp)

        def update(sid, name):
            with self.server.db() as con:
                con.execute('UPDATE application_fields SET protocol_officer=? WHERE submission_id=?', (name, sid))

        def progress():
            return self.call('GET', '/api/uo-work-queue?summary=review-progress&group_by=protocol_officer', 200)['items']

        for stored in ('Олена Тест', 'Олена  Тест', ' Олена Тест', 'Олена Тест ', ' оЛЕНА тЕСт ', 'Олена\tТест'):
            with self.subTest(stored=stored):
                update('legal', stored)
                card = next(row for row in progress() if row['protocol_officer'].casefold() == 'олена тест')
                self.assertEqual(card['total'], 1)
                self.assertEqual(card['protocol_card_officer_key'], 'name:олена тест')
                self.parity({'legal'}, protocol_card_officer=card['protocol_officer'], actual_status='1')
                self.parity({'legal'}, protocol_card_officer_key=card['protocol_card_officer_key'])
                with self.server.db() as con:
                    self.assertEqual(con.execute("SELECT protocol_officer FROM application_fields WHERE submission_id='legal'").fetchone()[0], stored)

        def officer(name, active):
            with self.server.db() as con:
                return con.execute('INSERT INTO authorized_officers(full_name,active,created_at,updated_at) VALUES (?,?,?,?)',
                                   (name, active, 'fixture', 'fixture')).lastrowid

        first = officer('Олена Тест', 1)
        update('legal', ' Олена  ТЕСТ ')
        self.parity({'legal'}, protocol_card_officer_key=f'id:{first}')
        self.parity({'legal'}, protocol_card_officer='Олена ТЕСТ')
        former = officer('Олена  Тест', 0)
        update('legal', ' Олена Тест ')
        update('fop', 'Олена  Тест')
        update('unknown', 'олена тест')
        expected = {f'id:{first}': {'legal'}, f'id:{former}': {'fop'}, 'ambiguous:олена тест': {'unknown'}}
        matching = {row['protocol_card_officer_key']: row['total'] for row in progress()
                    if row['protocol_officer'].casefold() == 'олена тест'}
        self.assertEqual(matching, dict.fromkeys(expected, 1))
        for key, ids in expected.items():
            self.parity(ids, protocol_card_officer_key=key, actual_status='1')
        self.parity(set(), protocol_card_officer='Олена ТЕСТ', actual_status='1')
        readiness = self.server.protocol_readiness({
            'date_from': '2026-12-06', 'date_to': '2026-12-06',
            'filters': {'protocol_card_officer_key': f'id:{first}', 'entity_type': 'legal_entity'},
        })
        self.assertEqual({item['id'] for item in readiness['items']}, {'legal'})

    def test_actual_status_reuses_registry_scope_in_statistics(self):
        migrate(self.server, self.temp)
        cases = (
            ({}, {'legal', 'fop', 'unknown', 'old-status'}, {'active', 'pending', 'unsuccessful', 'withdrawn'}),
            ({'actual_status': '1'}, {'legal', 'fop', 'unknown'}, {'active', 'pending', 'unsuccessful'}),
            ({'actual_status': '0'}, {'legal', 'fop', 'unknown', 'old-status'}, {'active', 'pending', 'unsuccessful', 'withdrawn'}),
            ({'entity_type': 'legal_entity'}, {'legal', 'old-status'}, {'active', 'withdrawn'}),
            ({'entity_type': 'legal_entity', 'actual_status': '1'}, {'legal'}, {'active'}),
            ({'entity_type': 'legal_entity', 'actual_status': '1', 'status': 'pending'}, set(), set()),
            ({'entity_type': 'individual_entrepreneur', 'actual_status': '1', 'status': 'pending'}, {'fop'}, {'pending'}),
            ({'entity_type': 'unknown', 'actual_status': '1', 'status': 'unsuccessful'}, {'unknown'}, {'unsuccessful'}),
            ({'date_from': '2026-12-08', 'actual_status': '1'}, set(), set()),
        )
        for filters, ids, statuses in cases:
            with self.subTest(filters=filters):
                self.parity(ids, **filters)
                result = self.call('GET', '/api/uo-work-queue?' + urlencode({'summary': 'application-statistics', **filters}), 200)
                self.assertEqual({row['status'] for row in result['items']}, statuses)
                self.assertEqual(result['totals']['total'], len(ids))
                self.assertEqual(sum(row['submitted'] for row in result['trend']), len(ids))
                self.assertEqual(result['diagnostics']['unknown_status'], int('old-status' in ids))


def serve_browser():
    with (tempfile.TemporaryDirectory(prefix='pqm-classification-browser-') as temp,
          patch.object(socket, 'getfqdn', side_effect=lambda name='': name or 'localhost'),
          patch.object(socket.socket, 'connect', side_effect=AssertionError('Fixture forbids network')),
          patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('Fixture forbids network'))):
        server = configure(temp)
        with server.db() as con:
            con.executemany('INSERT INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at) VALUES(?,?,?)',
                            [(LEGAL, 'Синтетична ЮО', 'fixture'), (FOP, 'Синтетичний ФОП', 'fixture')])
        migrate(server, temp)
        print(json.dumps({'origin': 'https://127.0.0.1', 'password': PASSWORD}), flush=True)
        for line in sys.stdin:
            try:
                message = json.loads(line)
                with redirect_stdout(sys.stderr):
                    status, headers, raw = request(server, message['method'], message['path'],
                                                  username=None, headers=message['headers'],
                                                  body=base64.b64decode(message['body']))
                print(json.dumps({'status': status, 'headers': headers, 'body': base64.b64encode(raw).decode()}), flush=True)
            except Exception as error:
                print(json.dumps({'error': repr(error)}), flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['--browser-fixture']:
        serve_browser()
    else:
        unittest.main(verbosity=2)
