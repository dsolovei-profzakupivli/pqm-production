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
                      PQM_DB_PATH=str(Path(data) / "pqm_sandbox.sqlite3"))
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
    with server.db() as con:
        con.execute("UPDATE frameworks SET status='active' WHERE id='sandbox-framework'")
        con.execute("UPDATE framework_officers SET category='Тестова категорія' WHERE framework_id='sandbox-framework'")
        names = ["Олена ЄРЬОМІНА", "Ірина КОВАЛЬ", "Марія ШЕВЧЕНКО", "Андрій ПЕТРЕНКО",
                 "Олександр КОВАЛЕНКО", "Катерина СВІТЛИЧНА", "Олександра МАКСИМЕНКО", "Іван МЕЛЬНИК"]
        for days, count in [(0, 2), (1, 6), (2, 8), (3, 1)]:
            date = (today-dt.timedelta(days=days)).isoformat()+"T10:00:00Z"
            for index in range(count):
                sid = f"fixture-{days}-{index}"
                con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at) VALUES (?,'sandbox-framework','Тестовий постачальник','00000000',?,?,'{}',?)", (sid,date,sid,date))
                con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES (?,'sandbox-framework',?,?, '{}',?)", (sid,sid,["pending","active","unsuccessful"][index%3],date))
                con.execute("INSERT INTO application_fields(submission_id,protocol_officer,protocol_decision) VALUES (?,?,?)", (sid,names[index],["","admit","reject"][index%3]))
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

    print(json.dumps({"url":"https://127.0.0.1","password":secret,"today":str(today)}), flush=True)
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
