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
    runtime.validate_environment()
    import server
    if sys.platform.startswith("linux"):
        import uo_work_queue
        class FixtureDate(dt.date):
            @classmethod
            def today(cls):
                return cls(2026, 12, 6)
        uo_work_queue.date = FixtureDate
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
            date = (today-dt.timedelta(days=2 if days==1 else days)).isoformat()+"T10:00:00Z"
            for index in range(count):
                sid = f"fixture-{days}-{index}"
                con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at) VALUES (?,'sandbox-framework','Тестовий постачальник','00000000',?,?,'{}',?)", (sid,date,sid,date))
                con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES (?,'sandbox-framework',?,?, '{}',?)", (sid,sid,["pending","active","unsuccessful"][index%3],date))
                con.execute("INSERT INTO application_fields(submission_id,protocol_officer,protocol_decision) VALUES (?,?,?)", (sid,names[index],["","admit","reject"][index%3]))
        from supplier_manual_classification import save_many

        roster = {}
        for name, active in (("Олена  Тест", 1), ("Олена Тест", 0)):
            roster[name] = con.execute(
                "INSERT INTO authorized_officers(full_name,active,created_at,updated_at) VALUES(?,?,'fixture','fixture')",
                (name, active),
            ).lastrowid
        for suffix, dk, category, status, end in (
            ("a", "12345678-9", "Паритет А", "active", "2099-01-01"),
            ("b", "98765432-1", "Паритет Б", "active", "2099-01-01"),
            ("expired", "12345678-9", "Паритет А", "active", "2000-01-01"),
            ("inactive", "12345678-9", "Паритет А", "complete", "2099-01-01"),
        ):
            fid = "parity-" + suffix
            con.execute("INSERT INTO frameworks(id,pretty_id,dk_code,raw_json,synced_at,status) VALUES(?,?,?,?,'fixture',?)",
                        (fid, fid, dk, json.dumps({"qualificationPeriod": {"endDate": end}}), status))
            con.execute("INSERT INTO framework_officers(framework_id,officer,category,synced_at) VALUES(?,?,?,'fixture')",
                        (fid, "УО за замовчуванням", category))
        for sid, framework, day, status, code, form, officer, reviewer, decision in (
            ("legal", "a", 25, None, "01234567", "legal_entity", " Олена  Тест ", "УО Розгляд", ""),
            ("manual", "a", 25, "active", "01234568", "legal_entity", "Олена  Тест", "УО Розгляд", "admit"),
            ("fop", "b", 26, "unsuccessful", "0123456789", "individual_entrepreneur", "Олена Тест", "УО Розгляд", "reject"),
            ("old-status", "a", 25, "withdrawn", "01234569", "legal_entity", "", "", ""),
            ("unknown", "b", 26, "pending", "КР935355", "", "оЛена тест", "", ""),
            ("foreign", "b", 26, "active", "01234560", "legal_entity", "Віра  Архів", "Інша УО", "admit"),
            ("current", "a", 27, "pending", "01234561", "legal_entity", "Олена  Тест", "УО Розгляд", ""),
            ("expired", "expired", 27, "pending", "01234562", "legal_entity", "Олена  Тест", "УО Розгляд", ""),
            ("inactive", "inactive", 27, "pending", "01234563", "legal_entity", "Олена  Тест", "УО Розгляд", ""),
        ):
            fid = "parity-" + framework
            received = f"2026-11-{day}T10:00:00Z"
            raw = {"tenderers": [{"identifier": {"id": code}, "legalForm": form, "address": {"countryCode": "UA"}}]}
            con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at) VALUES(?,?,?,?,?,?,?,'fixture')",
                        (sid, fid, "Синтетичний " + sid, code, received, sid if status else None, json.dumps(raw)))
            if status:
                con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES(?,?,?,?,'{}','fixture')",
                            (sid, fid, sid, status))
            con.execute("INSERT INTO application_fields(submission_id,protocol_officer,review_officer,protocol_decision) VALUES(?,?,?,?)",
                        (sid, officer, reviewer, decision))
        save_many(con, [
            {"supplier_code": "01234568", "expected_revision": 0, "subject_type": "individual_entrepreneur", "residency": "UA"},
            {"supplier_code": "01234560", "expected_revision": 0, "subject_type": "legal_entity", "residency": "nonresident"},
        ], actor="sandbox.admin", officer_id=roster["Олена  Тест"], officer_name="Олена  Тест")

    with server.db() as con:
        for username, role in (("sandbox.officer", "officer"), ("sandbox.viewer", "viewer")):
            con.execute("INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by) VALUES (?,?,?,1,'fixture','fixture','fixture')",
                        (username, server.hash_password(secret), role))
        for sid, code in (("passport", "РР000001"), ("second-passport", "АА000001"), ("same-digits", "000001")):
            con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,raw_json,synced_at) VALUES (?,'parity-b',?,?, '2026-11-02T10:00:00Z','{}','fixture')",
                        (sid, sid, code))

    if os.environ.get("PQM_V328_TARGETED_MODULES") == "1":
        with server.db() as con:
            for sid, subject, residency in (("passport", "legal_entity", "UA"),
                                            ("second-passport", "individual_entrepreneur", "UA"),
                                            ("same-digits", "legal_entity", "nonresident")):
                code = con.execute("SELECT supplier_code FROM submissions WHERE id=?", (sid,)).fetchone()[0]
                con.execute("UPDATE submissions SET qualification_id=? WHERE id=?", (sid, sid))
                con.execute("INSERT INTO supplier_edr_profiles(supplier_code,manager_name,edr_checked_at,synced_at) VALUES (?,?,?,'fixture')",
                            (code, "Manager "+sid, {"passport":"2026-11-10","second-passport":"2026-11-12","same-digits":"2026-11-14"}[sid]))
                con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES (?,'parity-b',?,'active','{}','fixture')",(sid,sid))
                save_many(con, [{"supplier_code":code,"expected_revision":0,"subject_type":subject,"residency":residency}],
                          actor="sandbox.admin",officer_id=next(iter(roster.values())),officer_name=next(iter(roster)))
            con.execute("INSERT INTO framework_service_directory(pretty_id,framework_id,responsible_officer,source,synced_at) VALUES ('GROUP-FIXTURE','sandbox-framework','Group 1','PQM','fixture')")
            for number in range(1,8):
                name = f"Group {number}"
                con.execute("INSERT INTO authorized_officers(full_name,active,created_at,updated_at) VALUES (?,1,'fixture','fixture')", (name,))
                for kind in ("pending", "final"):
                    sid = f"group-{number}-{kind}"
                    date = "2026-11-28T10:00:00Z"
                    con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,qualification_id,raw_json,synced_at) VALUES (?,'sandbox-framework',?,?,?,?, '{}',?)", (sid,sid,str(91234560+number),date,sid,date))
                    con.execute("INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at) VALUES (?,'sandbox-framework',?,?,'{}',?)",(sid,sid,"active" if kind=="final" else "pending",date))
                    con.execute("INSERT INTO application_fields(submission_id,protocol_officer,protocol_decision) VALUES (?,?,?)",(sid,name,"admit" if kind=="final" else ""))
            if os.environ.get("PQM_V328_TABLE_ROWS") == "1":
                for number in range(40):
                    sid=f"end-home-{number}"
                    con.execute("INSERT INTO submissions(id,framework_id,supplier_name,supplier_code,date_published,raw_json,synced_at) VALUES (?,'sandbox-framework',?,?, '2026-10-06T10:00:00Z','{}','fixture')",
                                (sid, "Synthetic supplier "+str(number), str(71234560+number)))
                    con.execute("INSERT INTO registry_contracts(id,framework_id,supplier_code,status,raw_json,synced_at) VALUES (?,'sandbox-framework',?,'active','{}','fixture')",
                                (sid, str(71234560+number)))
        server.refresh_supplier_registry_summary()
    from urllib.parse import urlsplit, parse_qs
    from threading import Lock, Thread
    from time import monotonic_ns
    control = Path(sys.argv[1]) / "fault"
    log_lock = Lock()

    def evidence_line(record):
        with log_lock:
            sys.stdout.write(json.dumps(record) + "\n")
            sys.stdout.flush()

    class Handler(server.Handler):
        def handle_one_request(self):
            self.started_ns = monotonic_ns()
            self.headers_ns = None
            self.request_status = None
            self.request_id = None
            finished = False
            try:
                result = super().handle_one_request()
                finished = True
                return result
            finally:
                if self.request_id is not None:
                    evidence_line({
                        "backlog_request": self.request_id,
                        "endpoint": self.endpoint,
                        "status": self.request_status,
                        "headers_handler_ms": self.headers_ns,
                        "completion_handler_ms": (monotonic_ns() - self.started_ns) / 1e6,
                        "handler_returned": finished,
                    })

        def end_headers(self):
            super().end_headers()
            if self.request_id is not None:
                self.headers_ns = (monotonic_ns() - self.started_ns) / 1e6

        def do_GET(self):
            url = urlsplit(self.path)
            audit_id = self.headers.get("X-PQM-Backlog-Evidence")
            if audit_id:
                self.request_id = audit_id
                self.endpoint = url.path
                if url.path == "/api/uo-work-queue":
                    self.endpoint = url.path + ":" + parse_qs(url.query).get("summary", ["operations"])[0]
            if url.path == "/api/uo-work-queue":
                kind = parse_qs(url.query).get("summary", ["operations"])[0]
                mode = control.read_text(encoding="ascii").strip()
                if mode.startswith("503:") and kind in mode[4:].split(","):
                    return self.send_json({"error":"CONTROLLED_TCP_503"},503)
            return super().do_GET()
        def log_message(self,*args):
            pass
        def log_request(self, code="-", size="-"):
            route = urlsplit(self.path).path
            if route.startswith("/api/") or route == "/":
                evidence_line({"request": route, "method": self.command, "status": code})
            self.request_status = int(code) if str(code).isdigit() else None
    with server.ExclusiveThreadingHTTPServer(("127.0.0.1",0),Handler) as http:
        thread=Thread(target=http.serve_forever,daemon=True)
        thread.start()
        ready = Path(sys.argv[1]) / "service.json"
        config = {"origin": f"http://127.0.0.1:{http.server_port}", "port": http.server_port,
                  "password": secret, "today": str(today), "roster": roster,
                  "database": str(server.DB_PATH), "request_queue_size": http.request_queue_size,
                  "somaxconn": int(Path("/proc/sys/net/core/somaxconn").read_text()) if sys.platform.startswith("linux") else None}
        if os.environ.get("PQM_TCP_BACKLOG"):
            assert config["request_queue_size"] == int(os.environ["PQM_TCP_BACKLOG"])
            if config["somaxconn"] is not None:
                assert config["somaxconn"] >= config["request_queue_size"]
        ready.with_suffix(".tmp").write_text(json.dumps(config), encoding="utf-8")
        ready.with_suffix(".tmp").replace(ready)
        sys.stdin.read()
        http.shutdown()
        thread.join()
