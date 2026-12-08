"""Production-code synthetic database and real HTTP origin."""
import argparse
from contextlib import contextmanager
import gc
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import sys
import tempfile
from threading import Lock, Thread
import time
from urllib.parse import parse_qs, urlsplit


def normalize_windows_sqlite_uri(database):
    if not isinstance(database,str) or not database.startswith('file:'):
        return database
    raw,separator,query=database[5:].partition('?')
    if len(raw)>=3 and raw[1]==':' and raw[2] in {'\\','/'}:
        return Path(raw).resolve().as_uri()+(('?'+query) if separator else '')
    return database

def install_windows_sqlite_uri_compatibility():
    """Normalize only absolute Windows file: URIs in the disposable test process.

    SQLite URI syntax requires a file URL (file:///C:/...) on Windows. Some
    application read-only paths intentionally build POSIX-style file URIs for
    Linux; this test-process adapter keeps those local tests portable without
    changing application code or database permissions.
    """
    original_connect=sqlite3.connect
    def connect(database,*args,**kwargs):
        if kwargs.get('uri'):
            database=normalize_windows_sqlite_uri(database)
        return original_connect(database,*args,**kwargs)
    sqlite3.connect=connect

def windows_rss(pids):
    """Read actual process working sets for Windows-only local smoke samples."""
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("PeakWorkingSetSize", "WorkingSetSize",
            "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
            "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    result = {}
    for pid in pids:
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            raise ValueError("Invalid process ID")
        handle = kernel.OpenProcess(0x0410, False, pid)
        value = None
        if handle:
            try:
                counters = Counters()
                counters.cb = ctypes.sizeof(counters)
                if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
                    value = counters.WorkingSetSize
            finally:
                if not kernel.CloseHandle(handle):
                    raise OSError(ctypes.get_last_error(), "CloseHandle failed")
        result[str(pid)] = value
    return result


def connection_audit():
    rows = []
    for obj in gc.get_objects():
        if not isinstance(obj, sqlite3.Connection):
            continue
        try:
            obj.execute("PRAGMA database_list").fetchall()
            state = "open"
        except sqlite3.ProgrammingError as error:
            state = "thread-owned" if "thread" in str(error).lower() else "closed"
        rows.append(dict(type=type(obj).__name__, state=state,
                         referrerTypes=sorted({type(ref).__name__ for ref in gc.get_referrers(obj)})))
    return rows


@contextmanager
def fixture_storage(evidence):
    storage = tempfile.TemporaryDirectory(prefix="pqm-startup-fixture-")
    try:
        yield storage.name
    finally:
        logging.shutdown()  # Also runs when setup/attestation fails before HTTP starts.
        before = connection_audit()
        # An exception traceback can retain a main-thread connection. Close it
        # explicitly; worker-owned unreachable statement cycles are collected
        # after the HTTP server context has joined all request threads.
        for obj in gc.get_objects():
            if isinstance(obj, sqlite3.Connection):
                try:
                    obj.close()
                except sqlite3.ProgrammingError as error:
                    if "thread" not in str(error).lower():
                        raise
        del obj
        collected = gc.collect()
        after = connection_audit()
        result = dict(status="PENDING", handlersJoined=True, gcCollected=collected,
                      connectionsBeforeGC=before, connectionsAfterGC=after)
        try:
            if any(row["state"] != "closed" for row in after):
                raise RuntimeError("Fixture still owns open SQLite connections")
            storage.cleanup()
            if Path(storage.name).exists():
                raise RuntimeError("Fixture temporary directory was not removed")
        except Exception as error:
            result.update(status="FAIL", reason=str(error), temporaryDirectoryRemoved=False)
            raise
        else:
            result.update(status="PASS", temporaryDirectoryRemoved=True)
        finally:
            (evidence / "fixture-teardown.json").write_text(json.dumps(result), encoding="utf-8")


def seed(server, secret, theme):
    stamp = "2026-12-07T10:00:00+02:00"
    with server.db() as con:
        server.require_supplier_classification_schema(con)
        con.execute("CREATE TABLE ci_fixture_identity (environment TEXT NOT NULL, service_id TEXT NOT NULL, created_at TEXT NOT NULL)")
        con.execute("INSERT INTO ci_fixture_identity VALUES ('production-test','local-synthetic-fixture',?)", (stamp,))
        con.execute("""INSERT INTO auth_users(username,password_hash,role,active,created_at,updated_at,created_by)
                       VALUES ('fixture.admin',?,'admin',1,?,?,'fixture')""", (server.hash_password(secret), stamp, stamp))
        con.execute("INSERT INTO user_preferences(username,color_scheme,updated_at) VALUES ('fixture.admin',?,?)", (theme, stamp))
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
        install_windows_sqlite_uri_compatibility()
    for name in tuple(os.environ):
        if name.startswith("PQM_"):
            del os.environ[name]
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

    with fixture_storage(evidence) as temp:
        data = Path(temp)
        db = data / "pqm_production_fixture.sqlite3"
        (data / "fixture-owner.json").write_text(json.dumps({"purpose":"PQM Production CI synthetic fixture", "nonce":secrets.token_hex(16)}))
        policy = {
            "PQM_SANDBOX":"0", "PQM_ENV":"test_web", "PQM_SAFE_MODE":"0",
            "PQM_AUTH_ENABLED":"1", "PQM_LOCAL_ROLE_IMPERSONATION":"0",
            "PQM_RELEASE_SCHEMA_ONLY":"1", "PQM_ENABLE_BROWSER":"0",
            "PQM_ENABLE_SCHEDULER":"0", "PQM_ENABLE_PROZORRO_SCHEDULER":"0",
            "PQM_ENABLE_VIOLATION_SCHEDULER":"0", "PQM_ENABLE_NAZK_SCHEDULER":"0",
            "PQM_ENABLE_NAZK_WORKFLOW":"0", "PQM_ENABLE_GOOGLE":"0",
            "PQM_ENABLE_BIDS_UPDATE":"0", "PQM_ENABLE_POWERBI":"0", "PQM_BIDS_MODE":"disabled",
        }
        os.environ.update(policy, PQM_DATA_DIR=temp,
                          PQM_DB_PATH=str(db), PQM_LOG_DIR=str(data / "logs"),
                          PQM_CACHE_DIR=str(data / "cache"), PQM_PROTOCOLS_DIR=str(data / "protocols"))
        import server
        if Path(server.DB_PATH).resolve() != db.resolve():
            raise RuntimeError("Production fixture storage mismatch")
        secret = secrets.token_urlsafe(24)
        server.init_db()
        server.init_reference_tables(server.DB_PATH)
        migrate(db, json.loads((source / "migrations/target_schema.json").read_text(encoding="utf-8")), Path(temp) / "backups")
        # Production requires its separately versioned classification schema.
        # Apply only to this owned disposable DB, using the product migrator.
        migrate(db, json.loads((source / "migrations/supplier_classification_v1.json").read_text(encoding="utf-8")), Path(temp) / "backups")
        seed(server, secret, args.theme)
        if server.SANDBOX_MODE or not server.AUTH_ENABLED or server.LOCAL_ROLE_IMPERSONATION:
            raise RuntimeError("Production fixture selected the wrong HTML/auth branch")
        if any((server.ENABLE_SCHEDULER, server.ENABLE_NAZK_SCHEDULER, server.ENABLE_BIDS_UPDATE)):
            raise RuntimeError("Production fixture scheduler/integration flags are not disabled")
        if db.resolve().parent != data.resolve() or not (data / "fixture-owner.json").is_file():
            raise RuntimeError("Production fixture storage ownership is missing")
        expected_html = server.pqm_startup.guard(server.pqm_static.version_html(server.pqm_static.read_public(source / "index.html")))
        if isinstance(expected_html, str): expected_html = expected_html.encode()
        html_sha256 = hashlib.sha256(expected_html).hexdigest()
        (evidence / "production-attestation.json").write_text(json.dumps(dict(
            status="PASS", sandboxMode=server.SANDBOX_MODE, authEnabled=server.AUTH_ENABLED,
            roleImpersonation=server.LOCAL_ROLE_IMPERSONATION, schedulerFlagsDisabled=True,
            loopbackOnly=True, syntheticDatabase=True, environment=server.PQM_ENV,
            expectedHtmlSha256=html_sha256, sourceIndexSha256=hashlib.sha256((source / "index.html").read_bytes()).hexdigest(),
        ), indent=2)+"\n")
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

        class FixtureHTTPServer(server.ExclusiveThreadingHTTPServer):
            daemon_threads = False
            block_on_close = True

        with FixtureHTTPServer(("127.0.0.1", 0), DiagnosticHandler) as http:
            thread = Thread(target=http.serve_forever)
            thread.start()
            try:
                print(json.dumps({"origin": f"http://127.0.0.1:{http.server_port}", "password": secret, "productionHtmlSha256":html_sha256}), flush=True)
                for command in sys.stdin:
                    if command.strip() == "cpu" or command.startswith("cpu "):
                        sample = {"cpu": time.process_time_ns() / 1e9}
                        if command.startswith("cpu "):
                            if os.name != "nt":
                                raise RuntimeError("Windows RSS control requested on another platform")
                            sample["rss"] = windows_rss(json.loads(command[4:]))
                        print(json.dumps(sample), flush=True)
            finally:
                http.shutdown()
                thread.join()
                logging.shutdown()



if __name__ == "__main__":
    main()
