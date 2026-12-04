"""Serve the real HTTP handler against a synthetic, restartable EDR fixture."""

from contextlib import redirect_stdout
import base64
import csv
from http.server import ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import socket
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
                      PQM_RELEASE_SCHEMA_ONLY='1')
    if sandbox and sys.platform == 'win32':
        from validation.run_local_release import install_windows_sqlite_uri_compatibility
        install_windows_sqlite_uri_compatibility()
    with (patch.object(socket, 'getfqdn', side_effect=lambda name='': name or 'localhost'),
          patch.object(socket.socket, 'connect', side_effect=AssertionError('Fixture forbids network')),
          patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('Fixture forbids network')),
          redirect_stdout(sys.stderr)):
        import server
        if mode == 'start':
            prepare_database(server, root, data, sandbox)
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
