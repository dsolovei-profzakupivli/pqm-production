"""Serve the real HTTP handler against a synthetic, restartable EDR fixture."""

from contextlib import closing, redirect_stdout
import base64
import csv
from http.server import ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
from threading import Thread
from unittest.mock import patch

from test_production_supplier_classification import PASSWORD, request


SUPPLIERS = (
    ('legal', '00000012', 'legal_entity'),
    ('passport', 'РР000001', 'legal_entity'),
    ('second-passport', 'АА000001', 'individual_entrepreneur'),
    ('fop', '0012345678', 'individual_entrepreneur'),
    ('unknown', 'КК000099', ''),
    ('same-digits', '000001', ''),
)
APPLICATION_DATE = '2026-11-28T10:00:00+02:00'


def prepare_database(server, root, data, sandbox):
    from migrations.additive import migrate

    server.init_db()
    server.init_reference_tables(server.DB_PATH)
    migration = 'target_schema.json' if sandbox else 'supplier_classification_v1.json'
    migrate(server.DB_PATH, json.loads((root / 'migrations' / migration).read_text(encoding='utf-8')),
            data / 'backups')
    with server.db() as con:
        if sandbox:
            con.execute('CREATE TABLE sandbox_deployment_identity (environment TEXT NOT NULL, service_id TEXT NOT NULL, created_at TEXT NOT NULL)')
            con.execute("INSERT INTO sandbox_deployment_identity VALUES ('sandbox','local-synthetic-fixture','fixture')")
        officer = con.execute("INSERT INTO authorized_officers(full_name,active,created_at,updated_at) VALUES('Тестова УО',1,'fixture','fixture')").lastrowid
        con.execute("""INSERT INTO auth_users(username,password_hash,role,officer_id,created_at,updated_at,created_by)
            VALUES('fixture-officer',?,'officer',?,'fixture','fixture','fixture')""", (server.hash_password(PASSWORD), officer))
        con.execute("""INSERT INTO auth_users(username,password_hash,role,created_at,updated_at,created_by)
            VALUES('fixture-admin',?,'admin','fixture','fixture','fixture')""", (server.hash_password(PASSWORD),))
        con.execute("INSERT INTO frameworks(id,pretty_id,dk_code,raw_json,synced_at,status) VALUES('f','EDR-TEST','12345678-9','{}','fixture','active')")
        for sid, code, form in SUPPLIERS:
            name = f'Тест, {sid}'
            status = 'unsuccessful' if sid in {'unknown', 'same-digits'} else 'active'
            raw = {'tenderers': [{'identifier': {'id': code}, 'legalForm': form, 'address': {'countryCode': 'UA'}}]}
            con.execute("""INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at)
                VALUES(?,'f',?,?,?,?,?,?)""", (sid, name, code, APPLICATION_DATE, sid, json.dumps(raw), APPLICATION_DATE))
            con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
                VALUES(?,'f',?,?,'{}',?)""", (sid, sid, status, APPLICATION_DATE))
            con.execute('INSERT INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at) VALUES(?,?,?)',
                        (code, name, APPLICATION_DATE))
        con.execute("""INSERT INTO supplier_edr_profiles(supplier_code,full_name,manager_name,edr_status,edr_checked_at,edr_officer,source_sheet,synced_at)
            VALUES('00000012','Тест, legal','Іван Тест','зареєстровано','2026-11-29T12:34:56+02:00','Тестова УО','ЮО',?)""", (APPLICATION_DATE,))



def prepare_work_queue(server):
    officers = (
        'Олександра Прикладова', 'Вікторія Тестувальна', 'Анна Випробувальна',
        'Катерина Контрольна', 'Тетяна Перевіряльна', 'Ірина Прикладна', '',
    )
    with server.db() as con:
        for number, officer in enumerate(officers):
            framework = f'queue-f{number}'
            con.execute("""INSERT INTO frameworks(id,pretty_id,dk_code,raw_json,synced_at,status)
                VALUES(?,?,?,'{}','fixture','active')""", (framework, f'QUEUE-{number}', f'{number+1:08d}-0'))
            con.execute("""INSERT INTO framework_officers(framework_id,officer,category,synced_at)
                VALUES(?,'',?,'fixture')""", (framework, f'Категорія {number+1}'))
            if officer:
                con.execute("""INSERT INTO authorized_officers(full_name,active,created_at,updated_at)
                    VALUES(?,1,'fixture','fixture')""", (officer,))
            for suffix, day, status, decision in [
                ('admit', 4, 'active', 'admit'), ('reject', 4, 'unsuccessful', 'reject'),
                ('pending', 4, 'pending', ''), ('current', 5, 'pending', ''),
            ]:
                submission = f'queue-{number}-{suffix}'
                raw = {'tenderers': [{'identifier': {'id': '00000012'}, 'legalForm': 'legal_entity',
                                     'address': {'countryCode': 'UA'}}]}
                con.execute("""INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at)
                    VALUES(?,?,'Черга','00000012',?,?,?,'fixture')""",
                    (submission, framework, f'2026-12-{day:02d}T10:00:00+02:00', submission, json.dumps(raw)))
                con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
                    VALUES(?,?,?,?,'{}','fixture')""", (submission, framework, submission, status))
                con.execute("""INSERT INTO application_fields(submission_id,protocol_officer,review_officer,protocol_decision)
                    VALUES(?,?,?,?)""", (submission, officer.upper() if suffix == 'admit' else officer, officer, decision))

def prepare_addressed_supplier_data(server, bids_path):
    with server.db() as con:
        for sid, code in [('passport', 'РР000001'), ('second-passport', 'АА000001'), ('same-digits', '000001')]:
            raw = json.loads(con.execute("SELECT raw_json FROM submissions WHERE id=?", (sid,)).fetchone()[0])
            raw['tenderers'][0]['contactPoint'] = {'name': sid, 'email': f'{sid}@example.invalid'}
            con.execute("UPDATE submissions SET raw_json=? WHERE id=?", (json.dumps(raw), sid))
            con.execute("""INSERT INTO supplier_edr_profiles(supplier_code,full_name,manager_name,source_sheet,synced_at)
                VALUES(?,?,?,?,?)""", (code, f'Тест, {sid}', f'Керівник {sid}', 'ФОП', APPLICATION_DATE))
    with closing(sqlite3.connect(bids_path)) as con, con:
        con.executescript("""
            CREATE TABLE tenders(tender_id TEXT,title TEXT,cpv_code TEXT,cpv_name TEXT,tender_start TEXT,date_created TEXT,
                                 status TEXT,buyer_name TEXT);
            CREATE TABLE bids(tender_id TEXT,supplier_id TEXT,bid_date TEXT,amount REAL,currency TEXT);
            CREATE TABLE awards(tender_id TEXT,supplier_id TEXT,status TEXT);
            INSERT INTO tenders VALUES('numeric-bid','Digital supplier','12345678-9','Fixture','2026-11-28','','complete','Fixture');
            INSERT INTO tenders VALUES('different-bid','Different supplier','12345678-9','Fixture','2026-11-28','','complete','Fixture');
            INSERT INTO bids VALUES('numeric-bid','000001','2026-11-28',100,'UAH');
            INSERT INTO bids VALUES('different-bid','1','2026-11-28',99,'UAH');
            INSERT INTO awards VALUES('numeric-bid','000001','active');
        """)



def prepare_navigation_supplier_data(server):
    code = 'PL000042'
    raw = {'tenderers': [{'identifier': {'id': code}, 'legalForm': 'legal_entity',
                          'address': {'countryCode': 'PL'}}]}
    with server.db() as con:
        con.execute("""INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,
            qualification_id,raw_json,synced_at) VALUES('foreign','f','Тест, foreign',?,?,'foreign',?,?)""",
                    (code, APPLICATION_DATE, json.dumps(raw), APPLICATION_DATE))
        con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
            VALUES('foreign','f','foreign','active','{}',?)""", (APPLICATION_DATE,))
        con.execute("""INSERT INTO supplier_registry_summary(supplier_code,supplier_name,refreshed_at)
            VALUES(?,'Тест, foreign',?)""", (code, APPLICATION_DATE))


def prepare_history_navigation_data(server):
    cohorts = (
        ('passport', 'alpha', '87654321-0', APPLICATION_DATE, 'active'),
        ('second-passport', 'beta', '11223344-5', '2026-11-29T10:00:00+02:00', 'unsuccessful'),
    )
    with server.db() as con:
        for original, label, dk_code, date, status in cohorts:
            framework = f'history-{label}'
            con.execute("""INSERT INTO frameworks(id,pretty_id,dk_code,title,raw_json,synced_at,status)
                VALUES(?,?,?,?,'{}','fixture','active')""",
                (framework, f'HISTORY-{label.upper()}', dk_code, label))
            con.execute("""UPDATE submissions SET framework_id=?,supplier_name=?,date_published=?
                WHERE id=?""", (framework, f'Supplier {label}', date, original))
            con.execute("UPDATE qualifications SET framework_id=?,status=? WHERE id=?", (framework, status, original))
            ids = [original]
            if label == 'alpha':
                ids.extend(f'history-alpha-{number:02}' for number in range(1,52))
                for sid in ids[1:]:
                    con.execute("""INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,
                        qualification_id,raw_json,synced_at)
                        SELECT ?,framework_id,supplier_name,supplier_code,date_published,?,raw_json,synced_at
                        FROM submissions WHERE id=?""", (sid, sid, original))
                    con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
                        VALUES(?,?,?,?,'{}','fixture')""", (sid, framework, sid, status))
            con.executemany("""INSERT INTO application_fields(submission_id,contract_details,manager_name,
                protocol_officer,review_officer,protocol_remarks) VALUES(?,?,?,?,?,?)""",
                [(sid,f'Contract {label}',f'Manager {label}',f'Protocol {label}',f'Review {label}',f'Remark {label}')
                 for sid in ids])


def serve(data, mode):
    root = Path.cwd()
    sys.path.insert(0, str(root))
    sandbox = not (root / 'migrations' / 'supplier_classification_v1.json').is_file()
    if sandbox:
        import sandbox_runtime
        os.environ.update(sandbox_runtime.POLICY, PQM_SANDBOX_LOCAL_FIXTURE='1')
    else:
        os.environ.update(PQM_ENV='local', PQM_SANDBOX='0')
    database = 'pqm_sandbox.sqlite3' if sandbox else 'fixture.sqlite3'
    os.environ.update(PQM_DATA_DIR=str(data), PQM_DB_PATH=str(data / database), PQM_LOG_DIR=str(data / 'logs'),
                      PQM_AUTH_ENABLED='1', PQM_ENABLE_GOOGLE='0', PQM_ENABLE_SCHEDULER='0',
                      PQM_RELEASE_SCHEMA_ONLY='1', PQM_BIDS_MODE='disabled')
    if mode == 'start-addressed':
        bids_path = data / 'bids.sqlite3'
        os.environ.update(PQM_BIDS_MODE='readonly', PQM_BIDS_DB=str(bids_path),
                          PQM_SUPPLIER_BIDS_READY='1', PQM_ENABLE_BIDS_UPDATE='0')
    if sandbox and sys.platform == 'win32':
        from validation.run_local_release import install_windows_sqlite_uri_compatibility
        install_windows_sqlite_uri_compatibility()
    with (patch.object(socket, 'getfqdn', side_effect=lambda name='': name or 'localhost'),
          patch.object(socket.socket, 'connect', side_effect=AssertionError('Fixture forbids network')),
          patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('Fixture forbids network')),
          redirect_stdout(sys.stderr)):
        import server
        if mode in {'start', 'start-work-queue', 'start-addressed', 'start-navigation', 'start-history-navigation'}:
            prepare_database(server, root, data, sandbox)
            if mode == 'start-work-queue':
                prepare_work_queue(server)
            if mode == 'start-addressed':
                prepare_addressed_supplier_data(server, bids_path)
            if mode == 'start-navigation':
                prepare_navigation_supplier_data(server)
            if mode == 'start-history-navigation':
                prepare_history_navigation_data(server)
        elif not server.DB_PATH.is_file():
            raise RuntimeError('The synthetic database is missing on restart')
        if os.environ.get('PQM_EDR_IN_MEMORY') == '1':
            print(json.dumps({'origin': 'https://127.0.0.1', 'password': PASSWORD, 'sandbox': sandbox}),
                  file=sys.__stdout__, flush=True)
            for line in sys.stdin:
                message = json.loads(line)
                status, headers, raw = request(server, message['method'], message['path'], username=None,
                                               headers=message['headers'], body=base64.b64decode(message['body']))
                print(json.dumps({'status': status, 'headers': headers, 'body': base64.b64encode(raw).decode()}),
                      file=sys.__stdout__, flush=True)
            return
        with ThreadingHTTPServer(('127.0.0.1', 0), server.Handler) as http:
            def stop_on_eof():
                sys.stdin.read()
                http.shutdown()

            Thread(target=stop_on_eof, daemon=True).start()
            print(json.dumps({'origin': f'http://127.0.0.1:{http.server_port}', 'password': PASSWORD, 'sandbox': sandbox}),
                  file=sys.__stdout__, flush=True)
            http.serve_forever()


if __name__ == '__main__':
    if sys.argv[1] == '--decode-csv':
        raw = Path(sys.argv[2]).read_bytes()
        if not raw.startswith(b'\xef\xbb\xbf') or not raw.endswith(b'\r\n') or b'\n' in raw.replace(b'\r\n', b''):
            raise ValueError('Expected UTF-8 BOM and CRLF in the CSV')
        print(json.dumps(list(csv.reader(io.StringIO(raw.decode('utf-8-sig')), strict=True))))
    else:
        serve(Path(sys.argv[1]), sys.argv[2])
