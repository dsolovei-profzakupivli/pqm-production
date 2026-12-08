"""Sandbox-only synthetic database and real HTTP origin."""
import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
from threading import Lock, Thread
import time
from urllib.parse import parse_qs, urlsplit


def seed(server, secret, theme):
    stamp = "2026-12-07T10:00:00+02:00"
    with server.db() as con:
        server.require_supplier_classification_schema(con)
        con.execute("CREATE TABLE sandbox_deployment_identity (environment TEXT NOT NULL, service_id TEXT NOT NULL, created_at TEXT NOT NULL)")
        con.execute("INSERT INTO sandbox_deployment_identity VALUES ('sandbox','addressed-startup-fixture',?)", (stamp,))
        con.execute("""INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by)
                       VALUES ('sandbox.admin',?,'admin',1,?,?,'fixture')""", (server.hash_password(secret), stamp, stamp))
        con.execute("INSERT INTO user_preferences(username,color_scheme,updated_at) VALUES ('sandbox.admin',?,?)", (theme, stamp))
        con.execute("""INSERT INTO frameworks(id,pretty_id,dk_code,title,status,raw_json,synced_at)
                       VALUES ('fixture-framework','FIXTURE-ONLY','22222222-2','Synthetic framework','active','{}',?)""", (stamp,))
        con.execute("INSERT INTO framework_officers(framework_id,officer,category,synced_at) VALUES ('fixture-framework','Fixture Officer','Fixture Category',?)", (stamp,))
        for number in range(40):
            submission = f"startup-{number:03d}"
            status = "active" if number % 3 == 0 else "pending"
            con.execute("""INSERT INTO submissions(id,framework_id,supplier_code,supplier_name,date_published,qualification_id,raw_json,synced_at)
                           VALUES (?,'fixture-framework',?,?,?,?,'{}',?)""",
                        (submission, str(70000000 + number), f"Synthetic Supplier {number:02d}", stamp, submission, stamp))
            con.execute("""INSERT INTO qualifications(id,framework_id,submission_id,status,raw_json,synced_at)
                           VALUES (?,'fixture-framework',?,?,'{}',?)""", (submission, submission, status, stamp))
            con.execute("INSERT INTO application_fields(submission_id,protocol_officer,review_officer) VALUES (?,'Fixture Officer','Fixture Officer')", (submission,))
        task_status = sorted(server.operational_tasks.STATUS_GROUPS["needs_action"])[0]
        con.execute("""INSERT INTO operational_tasks(id,task_key,task_type,supplier_code,status,created_at,updated_at)
                       VALUES ('fixture-task','fixture-task','fixture','70000000',?,?,?)""", (task_status, stamp, stamp))
        con.execute("""INSERT INTO violation_reports(id,status,authority_code,defendant_period_end,raw_json,synced_at)
                       VALUES ('fixture-appeal','pending','40996564','2020-01-01T00:00:00+02:00','{}',?)""", (stamp,))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("theme", choices=("light", "dark"))
    parser.add_argument("delay", choices=("none", "registry", "statistics"))
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    evidence = args.evidence.resolve(strict=True)
    if any(evidence.glob("origin.jsonl")):
        raise RuntimeError("Fixture evidence must be new")
    os.chdir(source)
    sys.path.insert(0, str(source))
    if os.name == "nt":
        import ast
        import sqlite3
        support = ast.parse((source / "validation/run_local_release.py").read_text(encoding="utf-8"))
        names = {"normalize_windows_sqlite_uri", "install_windows_sqlite_uri_compatibility"}
        support.body = [node for node in support.body if isinstance(node, ast.FunctionDef) and node.name in names]
        helpers = {"Path": Path, "os": os, "sqlite3": sqlite3}
        exec(compile(support, "<PQM SQLite URI compatibility>", "exec"), helpers)
        helpers["install_windows_sqlite_uri_compatibility"]()
    for name in tuple(os.environ):
        if name.startswith("PQM_"):
            del os.environ[name]
    import sandbox_runtime
    from migrations.additive import migrate

    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def local_connection(original):
        def connect(sock, address):
            if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] not in {"127.0.0.1", "::1"}:
                raise PermissionError("Fixture TCP is loopback-only")
            return original(sock, address)
        return connect

    socket.socket.connect = local_connection(original_connect)
    socket.socket.connect_ex = local_connection(original_connect_ex)
    portal_lock = Lock()
    delayed_key = {"registry": "/api/applications", "statistics": "/api/uo-work-queue:application-statistics"}.get(args.delay)
    log_path = evidence / "origin.jsonl"

    def log(**record):
        with portal_lock, log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"at": time.time_ns() / 1e6, **record}) + "\n")

    with tempfile.TemporaryDirectory(prefix="pqm-startup-fixture-") as temp:
        data = Path(temp)
        db = data / "pqm_sandbox.sqlite3"
        os.environ.update(sandbox_runtime.POLICY, PQM_SANDBOX_LOCAL_FIXTURE="1", PQM_DATA_DIR=temp,
                          PQM_DB_PATH=str(db), PQM_LOG_DIR=str(data / "logs"),
                          PQM_CACHE_DIR=str(data / "cache"), PQM_PROTOCOLS_DIR=str(data / "protocols"))
        import server
        if Path(server.DB_PATH).resolve() != db.resolve():
            raise RuntimeError("Sandbox fixture storage mismatch")
        secret = secrets.token_urlsafe(24)
        server.init_db()
        server.init_reference_tables(server.DB_PATH)
        migrate(db, json.loads((source / "migrations/target_schema.json").read_text(encoding="utf-8")), Path(temp) / "backups")
        seed(server, secret, args.theme)
        (evidence / "fixture.json").write_text(json.dumps({
            "data": "synthetic SQLite", "records": 40, "theme": args.theme, "delay": args.delay,
            "fixtureSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "schemaSha256": hashlib.sha256((source / "migrations/target_schema.json").read_bytes()).hexdigest(),
            "fixtureTimestamp": "2026-12-07T10:00:00+02:00",
        }, indent=2), encoding="utf-8")

        class DiagnosticHandler(server.Handler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                target = urlsplit(self.path)
                key = target.path
                if key == "/api/uo-work-queue":
                    key += ":" + parse_qs(target.query).get("summary", ["operational"])[0]
                # The probe switches phase only through an owned control file.
                phase = (evidence / "phase.txt").read_text(encoding="utf-8").strip()
                query = target.query if target.query.startswith("sha256=") else ""
                delay = 6 if phase == "held" and key == delayed_key else 0
                row = dict(key=key, path=target.path, query=query, phase=phase, delay=delay,
                           peer=self.client_address[0], id=secrets.token_hex(8))
                self.response_code = None
                self.cache_control = None
                log(event="start", **row)
                try:
                    if delay:
                        time.sleep(delay)
                    super().do_GET()
                finally:
                    log(event="finish", status=self.response_code, cacheControl=self.cache_control, **row)

            def send_response(self, code, message=None):
                self.response_code = code
                super().send_response(code, message)

            def send_header(self, keyword, value):
                if keyword.lower() == "cache-control":
                    self.cache_control = value
                super().send_header(keyword, value)

        with server.ExclusiveThreadingHTTPServer(("127.0.0.1", 0), DiagnosticHandler) as http:
            thread = Thread(target=http.serve_forever)
            thread.start()
            try:
                print(json.dumps({"origin": f"http://127.0.0.1:{http.server_port}", "password": secret}), flush=True)
                for command in sys.stdin:
                    if command.strip() == "cpu":
                        print(json.dumps({"cpu": time.process_time_ns() / 1e9}), flush=True)
            finally:
                http.shutdown()
                thread.join()
                logging.shutdown()


if __name__ == "__main__":
    main()
