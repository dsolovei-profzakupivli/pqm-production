import datetime as dt
import json
import os
from pathlib import Path
import socket
import sys
import tempfile

root = Path.cwd()
sys.path.insert(0, str(root))
if sys.platform == "win32":
    from validation.run_local_release import install_windows_sqlite_uri_compatibility
    install_windows_sqlite_uri_compatibility()
import sandbox_runtime as runtime
if os.environ.get("PQM_V32_TEMP_ROOT"):
    tempfile.tempdir = str(Path(os.environ["PQM_V32_TEMP_ROOT"]).resolve())
with tempfile.TemporaryDirectory(prefix="pqm-v32-fixture-", ignore_cleanup_errors=True) as data:
    os.environ.update(runtime.POLICY, PQM_SANDBOX_LOCAL_FIXTURE="1", PQM_DATA_DIR=data,
                      PQM_DB_PATH=str(Path(data) / "pqm_sandbox.sqlite3"), PQM_LOG_DIR=str(Path(data) / "logs"))
    socket.getfqdn = lambda name="": name or "localhost"
    original = socket.socket.connect
    def connect(sock, address):
        if isinstance(address, tuple) and address[0] not in {"127.0.0.1", "::1"}:
            raise RuntimeError("Fixture allows only loopback")
        return original(sock, address)
    socket.socket.connect = connect
    import server
    from migrations.additive import migrate
    import secrets
    secret = secrets.token_urlsafe(24)
    server.init_db()
    server.init_reference_tables(server.DB_PATH)
    migrate(server.DB_PATH, json.loads((root/'migrations/target_schema.json').read_text()), Path(data)/'backups')
    with server.db() as con:
        con.execute("CREATE TABLE sandbox_deployment_identity (environment TEXT NOT NULL, service_id TEXT NOT NULL, created_at TEXT NOT NULL)")
        con.execute("INSERT INTO sandbox_deployment_identity VALUES ('sandbox','local-synthetic-fixture','fixture')")
        con.execute("INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by) VALUES ('sandbox.admin',?,'admin',1,'fixture','fixture','fixture')",(server.hash_password(secret),))
        con.execute("INSERT INTO frameworks(id,pretty_id,dk_code,raw_json,synced_at) VALUES ('sandbox-framework','SANDBOX-TEST-ONLY','00000000-0','{}','fixture')")
        con.execute("INSERT INTO framework_officers(framework_id,officer,synced_at) VALUES ('sandbox-framework','Тестова УО','fixture')")
    today = dt.date(2026, 12, 6)
    from validation.local_release_20260911.test_v326_selected_supplier_csv import seed_suppliers
    with server.db() as con:
        seed_suppliers(con, 'sandbox-framework')
    import base64
    import io
    from http.client import HTTPResponse

    class FixtureConnection:
        def __init__(self, request):
            self.input = io.BytesIO(request)
            self.output = io.BytesIO()

        def makefile(self, mode, *args):
            return self.input

        def sendall(self, data):
            self.output.write(data)

    class Handler(server.Handler):
        def log_message(self, format, *args):
            pass

    if os.environ.get('PQM_CSV_TCP') == '1':
        from threading import Thread

        with server.ThreadingHTTPServer(('127.0.0.1', 0), Handler) as http:
            def shutdown_on_eof():
                sys.stdin.read()
                http.shutdown()

            Thread(target=shutdown_on_eof, daemon=True).start()
            print(json.dumps({'url': f'http://127.0.0.1:{http.server_port}', 'password': secret}), flush=True)
            http.serve_forever()
        raise SystemExit(0)

    print(json.dumps({"url": "https://127.0.0.1", "password": secret}), flush=True)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            body = base64.b64decode(request["body"])
            headers = {name: value for name, value in request["headers"].items()
                       if name.lower() not in {"connection","content-length","host"}}
            headers.update({"Host":"127.0.0.1","Connection":"close","Content-Length":str(len(body))})
            source = request["method"]+" "+request["path"]+" HTTP/1.1\r\n"
            source += "".join(f"{k}: {v}\r\n" for k,v in headers.items())+"\r\n"
            conn = FixtureConnection(source.encode("latin1")+body)
            Handler(conn, ("127.0.0.1",0), None)
            conn.input = io.BytesIO(conn.output.getvalue())
            response = HTTPResponse(conn)
            response.begin()
            print(json.dumps({"status":response.status, "headers":dict(response.getheaders()),
                              "body":base64.b64encode(response.read()).decode()}),flush=True)
        except Exception as error:
            print(json.dumps({"error":repr(error)}),flush=True)
